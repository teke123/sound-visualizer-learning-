"""detection 用例：两步提交、幂等、短同步窗口 + 202 回落、30 秒硬截止、
进程内执行器管线（analyzing → scoring → finalizing）、结果快照（D-19）。

录音质量指标（音量/噪声/截幅/时长）与朗读检错照常计算，仅作为提示随
结果返回，不拦截评分与可视化（FR-1301 / D-05）。
"""
from __future__ import annotations

import asyncio
import base64
import datetime
import hashlib
import logging
from typing import TYPE_CHECKING

import numpy as np
from sqlalchemy.orm import Session

from app import config
from app.acoustics import analysis, f0_pipeline, vowel_stats
from app.acoustics.models import AudioRow
from app.acoustics.usecases import audio_path
from app.content.models import LevelRow, ReferenceSpeakerRow
from app.content_seed_data import GLOBAL_FOUR_STEP_FALLBACKS
from app.db import JSONText, get_session, now
from app.detection import pronunciation_advice
from app.detection.models import PronunciationAdviceRow, RecordingRow
from app.ids import new_id
from app.platform.envelope import ApiError
from app.scoring.models import PitchRangeRow
from app.scoring.provider import ProviderError
from app.scoring import rules as scoring_rules
from app.scoring import usecases as scoring_uc

if TYPE_CHECKING:
    from app.acoustics.pronunciation_figures import Analysis

logger = logging.getLogger("svs.detection")

STAGES = ["queued", "analyzing", "scoring", "finalizing"]


def _payload_hash(audio_id: str, level_id: str) -> str:
    return hashlib.sha256(f"{audio_id}|{level_id}".encode()).hexdigest()


def _stage_failed_code_status(code: str) -> int:
    return {
        "TIMEOUT": 504,
        "PROVIDER_DOWN": 503,
        "PROVIDER_ERROR": 502,
        "SERVER_BUSY": 503,
    }.get(code, 500)


def recording_view(rec: RecordingRow) -> dict:
    """录音对象（契约）：不返回 submissionId。"""
    return {
        "recordingId": rec.id,
        "audioId": rec.audio_id,
        "levelId": rec.level_id,
        "status": rec.status,
        "stage": rec.stage if rec.status == "processing" else None,
        "error": ({"code": rec.outcome, "retryable": bool(rec.retryable)}
                  if rec.status == "failed" else None),
        "createdAt": rec.created_at.isoformat() if rec.created_at else None,
    }


class SubmitOutcome:
    def __init__(self, status: int, recording: RecordingRow, result: dict | None):
        self.status = status
        self.recording = recording
        self.result = result


def submit_recording(db: Session, *, user, audio_id: str, level_id: str,
                     submission_id: str, request_id: str | None,
                     follow_up_of: str | None = None) -> SubmitOutcome:
    """受理（D-19）：校验 → 幂等 → 建记录/重试 → 投递执行器。

    音域标定可跳过（D-20）：未标定时用默认成人参考范围受理。
    followUpOf 为对照重录：上一条录音必须同用户同关、且大模型建议已就绪。
    """
    if not submission_id or len(submission_id) > 128:
        raise ApiError(422, "VALIDATION_ERROR", "submissionId 缺失或过长")

    if follow_up_of is not None:
        prev = db.get(RecordingRow, follow_up_of)
        if (prev is None or prev.deleted_at is not None
                or prev.user_id != user.id or prev.level_id != level_id):
            raise ApiError(422, "VALIDATION_ERROR",
                           "对照录音不存在、不可见或与当前关卡不一致")
        prev_advice = db.get(PronunciationAdviceRow, follow_up_of)
        if prev_advice is None or prev_advice.status != "ready":
            raise ApiError(422, "VALIDATION_ERROR", "对照录音的大模型建议尚未就绪")

    audio = db.get(AudioRow, audio_id)
    if (audio is None or audio.deleted_at is not None
            or audio.user_id != user.id or audio.purpose != "recording"):
        raise ApiError(404, "NOT_FOUND", "音频不存在或不属于当前账号")

    level = db.get(LevelRow, level_id)
    if level is None or not level.published:
        raise ApiError(404, "NOT_FOUND", "关卡不存在或未开放")
    if JSONText.load(level.content, {}).get("mode") == "listening":
        raise ApiError(422, "VALIDATION_ERROR", "听辨型关卡无需录音检测，请完成听辨题组")

    payload_hash = _payload_hash(audio_id, level_id)
    existing = db.query(RecordingRow).filter(
        RecordingRow.user_id == user.id,
        RecordingRow.submission_id == submission_id).one_or_none()
    if existing is not None:
        if existing.deleted_at is not None:
            raise ApiError(404, "NOT_FOUND", "录音不存在或已删除")
        if existing.submission_payload_hash != payload_hash:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT",
                           "同一 submissionId 只能绑定同一提交内容")
        if existing.status == "completed":
            return SubmitOutcome(200, existing,
                                 JSONText.load(existing.result_payload)
                                 if existing.result_payload else None)
        if existing.status == "processing":
            return SubmitOutcome(202, existing, None)

    # 新建或可重试失败复活：受理时固定音域快照（deadline 同步记录）
    effective = scoring_uc.get_personal_range(db, user_id=user.id)
    if effective is not None:
        snapshot = scoring_uc.create_range_row(
            db, user_id=user.id, kind="submission_snapshot",
            f_lo=effective["fLo"], f_hi=effective["fHi"],
            vowel_space=effective.get("vowelSpace"),
            created_from={"kind": "personal_calibration"},
        )
    else:
        f_lo, f_hi = config.DEFAULT_ADULT_F0_RANGE
        snapshot = scoring_uc.create_range_row(
            db, user_id=user.id, kind="submission_snapshot",
            f_lo=f_lo, f_hi=f_hi,
            vowel_space=None, created_from={"kind": "default_adult_range"},
        )
    if existing is not None and existing.retryable:   # failed(retryable) 同键重试
        existing.status = "processing"
        existing.stage = "queued"
        existing.attempt += 1
        existing.deadline_at = now() + datetime.timedelta(seconds=config.HARD_DEADLINE_SECONDS)
        existing.range_snapshot_id = snapshot.id
        existing.accepted_request_id = request_id
        rec = existing
    elif existing is not None:
        # 不可重试失败：幂等重放直接返回失败结论，不复活重跑
        code = existing.outcome or "INTERNAL_ERROR"
        raise ApiError(_stage_failed_code_status(code), code, _failure_message(code),
                       data={"recordingId": existing.id, "retryable": False})
    else:
        rec = RecordingRow(
            id=new_id("rc_"),
            user_id=user.id,
            audio_id=audio_id, level_id=level_id,
            submission_id=submission_id, submission_payload_hash=payload_hash,
            status="processing", stage="queued", attempt=1,
            deadline_at=now() + datetime.timedelta(seconds=config.HARD_DEADLINE_SECONDS),
            range_snapshot_id=snapshot.id,
            accepted_request_id=request_id, created_at=now(),
            follow_up_of=follow_up_of,
        )
        db.add(rec)
    db.commit()

    from app.platform.executor import executor
    future = executor.try_submit(run_pipeline, rec.id)
    if future is None:
        # 队列已满：不留下孤儿 processing 记录
        if existing is not None:   # 重试复活失败 → 回退为原失败态
            rec.status = "failed"
            rec.stage = None
            rec.attempt -= 1
            db.commit()
        else:                      # 新受理 → 撤销
            db.delete(rec)
            db.commit()
        raise ApiError(503, "SERVER_BUSY", "当前处理排队已满，请稍后重试",
                       headers={"Retry-After": "5"})
    rec._future = future  # type: ignore[attr-defined]  路由层等待用
    return SubmitOutcome(202, rec, None)


def _consume_future_result(f: asyncio.Future) -> None:
    """窗口外迟到完成时取走结果，避免 "exception was never retrieved" 告警。"""
    if not f.cancelled():
        f.exception()


async def wait_sync_window(outcome: SubmitOutcome) -> SubmitOutcome:
    """同步窗口（约 8 秒）内等待完成；未完成回落 202。

    超时只结束等待、绝不取消执行器任务。
    """
    future = getattr(outcome.recording, "_future", None)
    if future is None:
        return outcome
    wrapped = asyncio.wrap_future(future)
    wrapped.add_done_callback(_consume_future_result)
    await asyncio.wait({wrapped}, timeout=config.SYNC_WINDOW_SECONDS)
    db = get_session()
    try:
        rec = db.get(RecordingRow, outcome.recording.id)
        if rec is not None:
            outcome.recording = rec
            if rec.status == "completed":
                outcome.result = (JSONText.load(rec.result_payload)
                                  if rec.result_payload else None)
                outcome.status = 200
        return outcome
    finally:
        db.close()


# ---------------- 管线（执行器线程内运行） ----------------

def run_pipeline(recording_id: str) -> None:
    """analyzing（质量指标+声学）→ scoring → finalizing；每阶段短事务更新 stage；
    外部调用不持有数据库事务。"""
    db = get_session()
    try:
        rec = db.get(RecordingRow, recording_id)
        if rec is None or rec.status != "processing":
            return
        audio = db.get(AudioRow, rec.audio_id)
        if audio is None:
            _fail(db, rec, "INTERNAL_ERROR", retryable=False)
            return
        path = audio_path(audio)
        level = db.get(LevelRow, rec.level_id)
        content = JSONText.load(level.content, {}) if level else {}
        det = content.get("detection") or {}

        def set_stage(stage: str) -> None:
            rec.stage = stage
            db.commit()

        # 质量指标照常计算，仅作提示（FR-1301）
        set_stage("analyzing")
        signal = analysis.check_signal(path, purpose="recording")
        try:
            track = f0_pipeline.extract_track(path)
        except f0_pipeline.F0PipelineError:
            track = None
        f0res = analysis.f0_result_from_track(track) if track is not None else analysis.F0Result(
            [], [], 0.0, 0.0, False, "请延长录音以提取音高")

        set_stage("scoring")
        reading: dict | None = None
        cached = scoring_uc.read_score_cache(
            db, user_id=rec.user_id, audio=audio, level_id=rec.level_id)
        if cached is not None:
            prov = _provider_from_cache(cached["provider"])
            reading = cached["reading"]
        else:
            provider = scoring_uc.get_provider()
            try:
                prov = provider.evaluate(str(path), det.get("evaluationText", ""),
                                         pinyin=det.get("evaluationPinyin"))
            except ProviderError as e:
                code = "PROVIDER_DOWN" if e.kind == "down" else "PROVIDER_ERROR"
                _fail(db, rec, code, retryable=True)
                return
            except Exception:
                _fail(db, rec, "PROVIDER_ERROR", retryable=True)
                return
            reading = scoring_rules.reading_report(prov)

        snapshot_row = db.get(PitchRangeRow, rec.range_snapshot_id)
        if snapshot_row is None:
            # 受理时必然已写入快照（submit_recording）；缺失属数据完整性破坏，
            # 不用兜底音域静默换算，交外层异常处理标可重试失败（重试生成新快照）
            raise RuntimeError(
                f"range snapshot {rec.range_snapshot_id} missing for recording {rec.id}")
        # 未标定受理时先落默认成人范围；此处用本次录音有声段 P5–P95 原地升级为
        # 单次录音自适应（FR-1006 二选一），快照语义不变；不足时保持默认范围
        if JSONText.load(snapshot_row.created_from, {}).get("kind") == "default_adult_range":
            adaptive = analysis.adaptive_f0_range(f0res)
            if adaptive is not None:
                snapshot_row.f_lo, snapshot_row.f_hi = adaptive
                snapshot_row.created_from = JSONText.dump({"kind": "recording_adaptive"})
                db.commit()
        snapshot = scoring_uc.snapshot_dict(snapshot_row)
        from app.acoustics.pronunciation_figures import analyze, load_recording
        from app.acoustics.pronunciation_figures.inputs import alignment_from_provider
        measured = None
        evidence_error = None
        try:
            alignment = alignment_from_provider(prov, path, audio.duration_sec)
            recording = load_recording(
                path, alignment, f0_range=(snapshot["fLo"], snapshot["fHi"]),
                f0_range_source=JSONText.load(snapshot_row.created_from, {}).get("kind", "personal_calibration"),
                vowel_norm=snapshot.get("vowelSpace"),
                formant_ceiling_hz=(snapshot.get("vowelSpace") or {}).get("speaker_max_formant"),
                signal_quality=signal.to_dict())
            measured = analyze(recording, track=track)
        except (ValueError, f0_pipeline.F0PipelineError) as exc:
            evidence_error = str(exc)
        # 标准曲线来自关卡内容（seed 与后台保存时由 compute_standard_curve 预计算），
        # 与用户曲线同管线产出，逐音节按下标对齐
        curve = scoring_rules.analyze_user_curve(
            str(path), prov, snapshot, content.get("standardCurve"),
            measured=measured, track=track)
        curve_tags = scoring_rules.curve_phenomena(curve)
        if measured is not None and measured.f0_range_source in {
                "estimated_from_this_recording", "recording_adaptive", "default_adult_range"}:
            curve_tags = [tag for tag in curve_tags if tag["tag"] not in {
                "tone_start_high", "tone_start_low"}]
        formants_report, formant_dev = _formants_report(db, level, content, measured)

        dialect = user_dialect(db, rec.user_id)
        phenomena, four_steps, score = scoring_rules.build_phenomena_and_four_steps(
            provider=prov, curve_phenomena_items=curve_tags,
            formant_deviation=formant_dev, level_content=content,
            fallback_templates=GLOBAL_FOUR_STEP_FALLBACKS,
            dialect_background=dialect,
        )

        set_stage("finalizing")
        if measured is not None:
            from app.acoustics.pronunciation_figures import build_bundle, target_kinds
            # 图像按关卡目标声音类型挑选（P01 总览常驻 + 类别图），页面图库与模型输入同源
            evidence = build_bundle(measured, kinds=target_kinds(
                measured, level.target_sound if level else None,
                level.layer if level else "general"))
        else:
            evidence = {"status": "unavailable", "reason": evidence_error, "images": []}
        result = {
            "levelId": rec.level_id,
            "providerVersion": prov.provider_version,
            "algorithmVersion": analysis.ALGORITHM_VERSION,
            "quality": _quality_payload(signal.to_dict(), reading),
            "score": score,
            "phenomena": phenomena,
            "fourSteps": four_steps,
            "curve": curve,
            "formants": formants_report,
            "pronunciationEvidence": evidence,
        }
        # 建议请求与材料无条件规划组装：只依赖讯飞结果与声学分析，与是否真发调用无关；
        # 高分跳过 / 未配置时结果页下载的大模型反馈材料同样可得
        advice = pronunciation_advice.plan_request(
            prov, det, [p for p in content.get("practice") or [] if isinstance(p, str)],
            phenomena=phenomena, score=score,
            level_layer=level.layer if level else "general",
            target_sound=level.target_sound if level else None,
            dialect=dialect, formants=formants_report, curve=curve,
        )
        previous = _load_previous_round(db, rec) if rec.follow_up_of else None
        material = None
        if advice is not None and measured is not None:
            figures = evidence["images"]
            material = pronunciation_advice.build_material(advice, measured, figures,
                                                           previous=previous)
            # 页面图库改为实际发送清单（面板在前、类别图在后），下载材料与输入严格同源
            evidence["images"] = pronunciation_advice.image_entries(material)
            evidence["llm_input"] = pronunciation_advice.input_payload(material)
        if pronunciation_advice.high_score(score):
            # 高分：整体已达标，不再调用大模型（话术与建议一并跳过）
            result["llmStatus"] = "skipped"
        elif pronunciation_advice.configured() and advice is not None:
            result["llmStatus"] = "pending"
        else:
            result["llmStatus"] = "unavailable"
        completed = _finalize_completed(db, rec, result, cacheable={
            "provider": _provider_payload(prov), "reading": reading,
        })
        if completed and material is not None:
            pronunciation_advice.enqueue(recording_id, advice, material, path,
                                         previous=previous)
    except Exception:
        # 自家分析/规则/写库代码的崩溃不伪装成评分服务故障：INTERNAL_ERROR(500)。
        # Provider 调用已在 scoring 阶段内联捕获，此处理论上只见内部异常
        logger.exception("录音 %s 评分管线内部错误", recording_id)
        _fail_after_pipeline_error(db, recording_id, "INTERNAL_ERROR", retryable=True)
    finally:
        db.close()


def _load_previous_round(db: Session, rec: RecordingRow) -> "pronunciation_advice.PreviousRound | None":
    """对照重录的上一轮材料：上一条录音的 llm_input 快照（context + 面板图像）
    与建议行的回复摘要。

    快照缺失/不可见/建议未就绪时返回 None，本次建议按首轮降级——对照重录
    只改输入材料，不单独报错。
    """
    prev = db.get(RecordingRow, rec.follow_up_of)
    if prev is None or prev.deleted_at is not None or prev.level_id != rec.level_id:
        return None
    result = JSONText.load(prev.result_payload) if prev.result_payload else None
    llm_input = ((result or {}).get("pronunciationEvidence") or {}).get("llm_input") or {}
    context = llm_input.get("context")
    if not isinstance(context, dict):
        return None
    image = None
    data_url = (llm_input.get("image") or {}).get("data_url")
    if isinstance(data_url, str) and data_url.startswith("data:image/png;base64,"):
        try:
            image = base64.b64decode(data_url.removeprefix("data:image/png;base64,"),
                                     validate=True)
        except ValueError:
            image = None
    reply = None
    advice_row = db.get(PronunciationAdviceRow, prev.id)
    if advice_row is not None and advice_row.status == "ready":
        keep = ("index", "text", "pinyin", "part", "status", "analysis",
                "nextAction", "reasonCode")
        items = [{k: item[k] for k in keep if k in item}
                 for item in JSONText.load(advice_row.items, []) if isinstance(item, dict)]
        script = JSONText.load(advice_row.script, [])
        reply = {"items": items, "script": script or None}
    return pronunciation_advice.PreviousRound(prev.id, context, image, reply)


def _formants_report(db: Session, level: LevelRow | None, content: dict,
                     measured: "Analysis | None") -> tuple[dict, float | None]:
    """韵母关共振峰对比（FR-1005）。

    单韵母关与鼻韵母关：学习者稳态中点 z 值 vs 参考发音人置信区（鼻韵母关的
    参考区为评测拼音主元音口径，见 content 侧 compute_standard_curve），
    比较发生在个人元音空间 z 空间（参考侧有协方差时为马氏距离，否则为欧氏距离）。
    复合韵母关（二合/三合，如 ai/ao/ui/iu）：元音正中点是滑动过渡区，稳态参考区
    与单点语义均不成立，改按轨迹下发——用户侧为韵母区间 11 点等时采样
    （个人锚点 z 空间），参考侧为示范发音人基线轨迹（参考 z 空间），
    不下发单点与偏差。

    条件齐备（allowedMetrics 含 formants、关卡预计算了参考侧、测量可靠且
    已完成个人元音空间标定）时返回 ok 报告；否则返回 not_available 并注明
    原因，偏差为 None 不激活偏差现象。
    """
    from app.acoustics.imagery.common import final_type

    det = content.get("detection") or {}
    compound = final_type(str(content.get("targetSound") or "")) in ("diphthong", "triphthong")
    region = None
    reference_trajectory = None
    if level is not None and "formants" in set(det.get("allowedMetrics", ["score"])):
        standard = content.get("standardCurve") or {}
        if compound:
            reference_trajectory = standard.get("referenceTrajectory")
        elif level.layer in ("vowel", "final"):
            region = standard.get("referenceRegion")
    if compound:
        return _formants_trajectory_report(measured, reference_trajectory)
    if region is None:
        return {"status": "not_available",
                "note": "本关没有参考元音区，共振峰对比不适用"}, None
    syllable = measured.syllables[0] if measured is not None and measured.syllables else None
    if syllable is None or not syllable["reliability"]["vowel"]:
        return {"status": "not_available",
                "note": "本次录音的共振峰测量不可靠，无法与参考区对比"}, None
    mid_z = syllable["vowel"].get("mid_z")
    if mid_z is None:
        return {"status": "not_available",
                "note": "尚未完成元音空间标定，共振峰对比需要先完成个人标定"}, None

    user_z = np.asarray(mid_z, dtype=float)
    center = np.asarray(region.get("center") or [0.0, 0.0], dtype=float)
    covariance = _reference_covariance_z(db, det, region.get("vowel"))
    if covariance is not None:
        deviation = vowel_stats.mahalanobis_distance(user_z, center, covariance)
    else:
        deviation = float(np.linalg.norm(user_z - center))
    mid_hz = syllable["vowel"]["mid_hz"]
    report = {
        "status": "ok",
        "space": "personal_z",
        "user": {"f1": float(mid_z[0]), "f2": float(mid_z[1]),
                 "raw": {"f1Mean": mid_hz[0], "f2Mean": mid_hz[1]}},
        "userTrajectory": _user_trajectory_points(syllable, measured.rec.vowel_norm),
        "referenceRegion": region,
        "deviation": round(deviation, 3),
        "note": None,
    }
    return report, report["deviation"]


def _formants_trajectory_report(measured: "Analysis | None",
                                reference: dict | None) -> tuple[dict, None]:
    """复合韵母关的共振峰轨迹报告：用户轨迹（个人 z 空间）+ 参考基线轨迹。

    参考侧为示范发音人基线滑动轨迹；语料各说话人的参考轨迹由前端元音空间图
    按语料数据另行绘制，不在本报告内重复。偏差恒为 None（轨迹对比不产生
    单点马氏偏差，formant_deviation 现象不适用）。
    """
    if reference is None:
        return {"status": "not_available",
                "note": "本关没有参考韵母轨迹，共振峰轨迹对比不适用"}, None
    syllable = measured.syllables[0] if measured is not None and measured.syllables else None
    if syllable is None or not syllable["reliability"]["vowel"]:
        return {"status": "not_available",
                "note": "本次录音的共振峰测量不可靠，无法与参考轨迹对比"}, None
    trajectory = _user_trajectory_points(syllable, measured.rec.vowel_norm)
    if trajectory is None:
        return {"status": "not_available",
                "note": "尚未完成元音空间标定，共振峰轨迹对比需要先完成个人标定"}, None
    report = {
        "status": "ok",
        "space": "personal_z",
        "user": None,
        "userTrajectory": trajectory,
        "referenceTrajectory": reference,
        "deviation": None,
        "note": "复合韵母按滑动轨迹对比：本次发音轨迹见元音空间图的红色轨迹，"
                "参考侧为示范发音人基线轨迹与语料各说话人轨迹。",
    }
    return report, None


def _user_trajectory_points(syllable: dict, vowel_norm: dict | None) -> dict | None:
    """韵母区间滑动轨迹（测量层 vowel.trajectory_hz：未平滑轨迹按韵母区间内
    有效帧跨度 11 点等时采样）→ 个人锚点 z 空间轨迹点列。

    仅在已标定（vowel_norm.global，与测量层 mid_z 同一统计）时构建；未标定或
    测量层未产出轨迹时返回 None，不下发轨迹字段。z 归一化沿用
    vowel_stats.z_score 与 global 统计（mean1/mean2/std1/std2），与 mid_z 同口径。
    """
    global_stats = (vowel_norm or {}).get("global")
    if not global_stats:
        return None
    mean = [global_stats.get("mean1"), global_stats.get("mean2")]
    std = [global_stats.get("std1"), global_stats.get("std2")]
    if not all(v is not None for v in mean) or not all(v and v > 0 for v in std):
        return None
    trajectory = syllable["vowel"].get("trajectory_hz")
    if not trajectory:
        return None
    t_list = trajectory.get("t") or []
    f1_hz = trajectory.get("F1_hz") or []
    f2_hz = trajectory.get("F2_hz") or []
    n = min(len(t_list), len(f1_hz), len(f2_hz))
    if n < 2:
        return None
    points = []
    for i in range(n):
        f1h, f2h = f1_hz[i], f2_hz[i]
        if f1h is None or f2h is None:
            points.append({"t": round(float(t_list[i]), 3), "f1": None, "f2": None,
                           "f1Hz": f1h, "f2Hz": f2h})
            continue
        z1, z2 = vowel_stats.z_score([f1h, f2h], mean, std)
        points.append({"t": round(float(t_list[i]), 3),
                       "f1": round(float(z1), 2), "f2": round(float(z2), 2),
                       "f1Hz": f1h, "f2Hz": f2h})
    return {"vowel": (syllable.get("final") or {}).get("label"), "points": points}


def _reference_covariance_z(db: Session, det: dict, vowel: str | None) -> np.ndarray | None:
    """参考发音人目标元音在 z 空间的协方差（对角阵）；无标准差时返回 None（用欧氏距离）。"""
    speaker_id = det.get("referenceSpeakerId")
    speaker = db.get(ReferenceSpeakerRow, speaker_id) if speaker_id else None
    space = JSONText.load(speaker.vowel_space, {}) if speaker is not None and speaker.vowel_space else {}
    ref_v = space.get(vowel) or {}
    overall = space.get("overall") or {}
    o1, o2 = overall.get("f1Std"), overall.get("f2Std")
    f1_std, f2_std = ref_v.get("f1Std"), ref_v.get("f2Std")
    if not (o1 and o2 and f1_std and f2_std):
        return None
    return np.diag([(f1_std / o1) ** 2, (f2_std / o2) ** 2])


def user_dialect(db: Session, user_id: str) -> str | None:
    """用户方言区/母语背景（FR-1007 提示用）。"""
    from app.identity.models import UserRow

    user = db.get(UserRow, user_id)
    return user.dialect_background if user is not None else None


def _quality_payload(signal: dict, reading: dict | None) -> dict:
    """录音质量提示（FR-1301/附录 B）：指标 + 改善建议文案，不阻断结果。"""
    advice = None
    if reading and reading.get("advice"):
        advice = reading["advice"]
    if not advice:
        for dim in ("volume", "noise", "clipping", "duration", "silence"):
            if signal.get(dim, {}).get("advice"):
                advice = signal[dim]["advice"]
                break
    quality = {"signal": signal}
    if reading is not None:
        quality["reading"] = reading
    if advice:
        quality["advice"] = advice
    return quality


def _fail_after_pipeline_error(db: Session, recording_id: str, code: str,
                               *, retryable: bool) -> None:
    """管线异常收尾：回滚事务；仍处于 processing 的录音标记为可重试失败
    （重试会重建快照、重跑管线），调度器兜底把漏网的置为 TIMEOUT。"""
    try:
        db.rollback()
        rec = db.get(RecordingRow, recording_id)
        if rec is not None and rec.status == "processing":
            _fail(db, rec, code, retryable=retryable)
    except Exception:
        logger.exception("录音 %s 管线失败后标记 failed 时再出错", recording_id)


def _provider_payload(prov) -> dict:  # noqa: ANN001
    return {
        "provider_version": prov.provider_version,
        "overall_score": prov.overall_score,
        "scores": prov.scores,
        "reading": prov.reading,
        "syllables": [
            {"text": s.text, "pinyin": s.pinyin, "t0": s.t0, "t1": s.t1,
             "initial_ok": s.initial_ok, "final_ok": s.final_ok,
             "tone_ok": s.tone_ok, "tone_value": s.tone_value, "detail": s.detail}
            for s in prov.syllables
        ],
    }


def _provider_from_cache(data: dict):
    """评分缓存命中：重建 ProviderResult（分数/现象/四步可重复，FR-1003）。"""
    from app.scoring.provider import SyllableEval

    return type("CachedProvider", (), {
        "provider_version": data["provider_version"],
        "overall_score": data["overall_score"],
        "scores": data.get("scores", {}),
        "reading": data.get("reading", {}),
        "syllables": [
            SyllableEval(
                text=s["text"], pinyin=s.get("pinyin"), t0=s.get("t0", 0.0),
                t1=s.get("t1", 0.0), initial_ok=s.get("initial_ok", True),
                final_ok=s.get("final_ok", True), tone_ok=s.get("tone_ok", True),
                tone_value=s.get("tone_value"), detail=s.get("detail", {}),
            ) for s in data.get("syllables", [])
        ],
    })()


def _finalize_completed(db: Session, rec: RecordingRow, result: dict,
                        cacheable: dict | None) -> bool:
    """完成写入前重校验：未删除、账号未注销。"""
    from app.identity.models import UserRow

    db.refresh(rec)
    if rec.status != "processing":
        # 管线跑过硬截止、被调度器标 failed(TIMEOUT) 后醒来收尾：迟到的
        # 完成不得复活已判死的录音（与下方删除守卫同款语义）
        db.rollback()
        return False
    if rec.deleted_at is not None:
        db.rollback()
        return False
    user = db.get(UserRow, rec.user_id)
    if user is None:   # 账号已注销时其录音行也已随外键级联删除
        db.rollback()
        return False
    rec.status = "completed"
    rec.outcome = "scored"
    rec.completed_at = now()
    rec.result_payload = JSONText.dump(result)
    rec.result_created_at = now()
    if result.get("llmStatus") == "pending":
        db.add(PronunciationAdviceRow(recording_id=rec.id, status="pending",
                                      script_status="pending"))
    if cacheable is not None:
        audio = db.get(AudioRow, rec.audio_id)
        if audio is not None:
            scoring_uc.write_score_cache(
                db, user_id=rec.user_id,
                audio_id=rec.audio_id, pcm_sha256=audio.pcm_sha256,
                level_id=rec.level_id, payload=cacheable)
    db.commit()
    return True


def _fail(db: Session, rec: RecordingRow, code: str, *, retryable: bool) -> None:
    rec.status = "failed"
    rec.outcome = code
    rec.retryable = retryable
    rec.completed_at = now()
    db.commit()


# ---------------- 查询 / 超时恢复 ----------------

def get_recording(db: Session, *, user_id: str, recording_id: str) -> SubmitOutcome:
    rec = db.get(RecordingRow, recording_id)
    if rec is None or rec.deleted_at is not None or rec.user_id != user_id:
        raise ApiError(404, "NOT_FOUND", "录音不存在或不可见")
    if rec.status == "processing":
        return SubmitOutcome(202, rec, None)
    if rec.status == "completed":
        return SubmitOutcome(200, rec,
                             JSONText.load(rec.result_payload)
                             if rec.result_payload else None)
    code = rec.outcome or "INTERNAL_ERROR"
    raise ApiError(_stage_failed_code_status(code), code,
                   _failure_message(code),
                   data={"recordingId": rec.id, "retryable": bool(rec.retryable)})


def _failure_message(code: str) -> str:
    return {
        "TIMEOUT": "处理超时，可在此页面用同一提交重试",
        "PROVIDER_DOWN": "评分服务暂不可用，请稍后重试",
        "PROVIDER_ERROR": "评分服务返回异常，请稍后重试",
        "INTERNAL_ERROR": "处理遇到问题，请重试；若持续失败请重新录音",
    }.get(code, "处理失败，请重试")


def sweep_timeouts(db: Session) -> int:
    """processing 超过 deadline → failed(retryable, TIMEOUT)；查询返回 504。"""
    rows = db.query(RecordingRow).filter(
        RecordingRow.status == "processing",
        RecordingRow.deadline_at < now()).all()
    for rec in rows:
        _fail(db, rec, "TIMEOUT", retryable=True)
    return len(rows)


def recover_on_startup(db: Session) -> int:
    """重启恢复：遗留 processing 一律置为 failed(retryable, TIMEOUT)。"""
    rows = db.query(RecordingRow).filter(RecordingRow.status == "processing").all()
    for rec in rows:
        _fail(db, rec, "TIMEOUT", retryable=True)
    return len(rows)
