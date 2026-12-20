"""个人标定会话：四元音各 2 条录音 + 一条音域短文的会话式标定（参考原型
personalSpace 的中位数比对判定移植）。

- 会话持久化，刷新后从服务端恢复；会话创建时固定短文版本。
- 每条录音独立验收；一致性判定为"中位数比对 + 人工决断"：每元音第 1 条
  直接采纳为临时基准，其后每条与已采纳条目的跨条中位数比对（阈值保持后端
  Praat 口径 15%/10%）；未过且该元音未用过自动补录预算时作废本条并要求
  补录一条，预算已用则本条转 pending 等待人工决断（采纳 / 重录 / 作废本
  元音全部）。锚点完成 = 已采纳 ≥ 2 条。
- 任务齐备后发起最终计算：直接用各已采纳条目存储的测量构建个人元音空间
  （personal-anchors-v4），短文可靠基频帧计算音域；成功时同一事务写入个人
  标定值、快照与会话完成状态。
"""
from __future__ import annotations

import json

import numpy as np
from sqlalchemy.orm import Session

from app.acoustics import analysis, f0_pipeline
from app.acoustics.models import AudioRow
from app.acoustics.pronunciation_figures.vowel_space import (
    ANCHORS, calibrate_personal_vowel_space, measure_vowel_take,
)
from app.acoustics.steady_segment import anchor_dispersion, check_against_median, effective_takes
from app.acoustics.usecases import audio_path, get_audio_for_read, mark_deleted as mark_audio_deleted
from app.db import JSONText, get_session, now
from app.ids import new_id
from app.scoring.models import CalibrationSessionRow, PitchRangeRow
from app.scoring.usecases import _signal_advice, create_range_row, get_provider
from app.platform.executor import executor
from app.platform.envelope import ApiError
from app.content.usecases import _split_voiced_equal

PASSAGE_CATEGORY = "read_chapter"   # 短文评分显式题型
CONSISTENCY_F1_REL = 0.15           # 一致性阈值：F1 相对差异（占较大值比例，后端 Praat 口径）
CONSISTENCY_F2_REL = 0.10           # 一致性阈值：F2 相对差异（后端 Praat 口径，原型注释明确
                                    # 不受其 JS 口径 22%/20% 影响）
DECISION_ACTIONS = ("adopt", "reject", "discard_vowel")

# 任务配置：四个边缘元音的展示文字与目标条数（方案 §录音任务）
VOWEL_TASKS: tuple[dict, ...] = tuple(
    {"key": key, "displayText": text, "pinyin": pinyin, "ipa": ipa, "targetTakes": 2}
    for key, text, pinyin, ipa in (
        ("i", "衣", "yī", "[i]"),
        ("u", "乌", "wū", "[u]"),
        ("a", "啊", "ā", "[a]"),
        ("ü", "迂", "yū", "[y]"),
    )
)

VOWEL_PURPOSE = "calibration_vowel"   # 短元音质检（独立时长阈值）
PASSAGE_PURPOSE = "calibration"       # 短文沿用语流录音质量参数


# ---------------- 会话级扩展状态（自动补录预算） ----------------

def _session_extra(session: CalibrationSessionRow) -> dict:
    return JSONText.load(session.extra, {}) or {}


def _auto_supplement_used(session: CalibrationSessionRow) -> dict:
    """已消耗"自动补录 1 条"预算的元音表；其后比对失败必须人工决断。"""
    return _session_extra(session).get("autoSupplementUsed") or {}


def _mark_auto_supplement(session: CalibrationSessionRow, vowel: str) -> None:
    extra = _session_extra(session)
    used = extra.get("autoSupplementUsed") or {}
    used[vowel] = True
    extra["autoSupplementUsed"] = used
    session.extra = JSONText.dump(extra)


def _clear_auto_supplement(session: CalibrationSessionRow, vowel: str) -> None:
    extra = _session_extra(session)
    used = extra.get("autoSupplementUsed") or {}
    used.pop(vowel, None)
    extra["autoSupplementUsed"] = used
    session.extra = JSONText.dump(extra)


def _measurements(takes: list[dict]) -> list[dict]:
    return [t["result"] for t in takes]


# ---------------- 会话与任务状态 ----------------

def _owned_session(db: Session, *, user_id: str, session_id: str) -> CalibrationSessionRow:
    session = db.get(CalibrationSessionRow, session_id)
    if session is None or session.user_id != user_id:
        raise ApiError(404, "NOT_FOUND", "标定会话不存在或不可见")
    return session


def _session_takes(session: CalibrationSessionRow) -> list[dict]:
    """会话内标定录音条目（takes_payload，提交顺序即原记录 id 升序）。"""
    return JSONText.load(session.takes_payload, [])


def _persist_takes(session: CalibrationSessionRow, takes: list[dict]) -> None:
    session.takes_payload = JSONText.dump(takes) if takes else None


def _takes_by_vowel(takes: list[dict], vowel: str) -> list[dict]:
    return [t for t in takes if t["kind"] == "vowel" and t["vowel"] == vowel]


def _pitch_take(takes: list[dict]) -> dict | None:
    for t in takes:
        if t["kind"] == "pitch":
            return t
    return None


def _vowel_progress(db: Session, takes: list[dict]) -> list[dict]:
    progress = []
    for cfg in VOWEL_TASKS:
        accepted = [t for t in _takes_by_vowel(takes, cfg["key"]) if t["status"] == "accepted"]
        measurements = _measurements(accepted)
        done = len(accepted) >= 2   # 锚点完成 = 已采纳 ≥ 2 条（不再要求配对一致）
        entry = {**cfg, "acceptedTakes": len(accepted), "done": done,
                 "takes": [{"f1": m["f1"], "f2": m["f2"], "f3": m["f3"], "f4": m["f4"],
                            "stability": m["stability"], "ordinal": row["ordinal"]}
                           for row, m in zip(accepted, measurements)]}
        if measurements:
            effective = _effective_measurements(measurements)
            entry["f1Median"] = round(float(np.median([m["f1"] for m in effective])), 1)
            entry["f2Median"] = round(float(np.median([m["f2"] for m in effective])), 1)
        if len(measurements) >= 2:
            dispersion = anchor_dispersion(measurements)
            entry["dispersion"] = {k: (round(v, 4) if isinstance(v, float) else v)
                                   for k, v in dispersion.items()}
        progress.append(entry)
    return progress


def _effective_measurements(measurements: list[dict]) -> list[dict]:
    """有效条目测量（稳定分过滤，全低回退全部）；供中位数呈现复用。"""
    return effective_takes([m for m in measurements if m])


def _next_task(takes: list[dict]) -> dict | None:
    """当前待办任务：按 元音 i→u→a→ü→短文 顺序推进；某元音有待决断条目时
    先决断（决断未处理前不接受该元音的新录音）。"""
    for cfg in VOWEL_TASKS:
        rows = _takes_by_vowel(takes, cfg["key"])
        pending = [t for t in rows if t["status"] == "pending"]
        if pending:
            return {"kind": "vowel", "vowel": cfg["key"], "ordinal": pending[0]["ordinal"],
                    "pendingDecision": True}
        accepted = [t for t in rows if t["status"] == "accepted"]
        if len(accepted) < cfg["targetTakes"]:
            return {"kind": "vowel", "vowel": cfg["key"], "ordinal": len(accepted) + 1}
    if _pitch_take([t for t in takes if t["status"] == "accepted"]) is None:
        return {"kind": "pitch"}
    return None


def _take_view(take: dict) -> dict:
    return {
        "audioId": take["audio_id"],
        "kind": take["kind"],
        "vowel": take["vowel"],
        "ordinal": take["ordinal"],
        "status": take["status"],
        "measurements": take["result"],
        "createdAt": take.get("created_at"),
    }


def _pending_take_view(takes: list[dict]) -> dict | None:
    """待人工决断的条目视图：附与已采纳条目中位数的比对数值（决断 UI 来源）。"""
    pending = [t for t in takes if t["status"] == "pending"]
    if not pending:
        return None
    row = pending[0]
    accepted = [t for t in _takes_by_vowel(takes, row["vowel"]) if t["status"] == "accepted"]
    check = check_against_median(_measurements(accepted), row["result"],
                                 CONSISTENCY_F1_REL, CONSISTENCY_F2_REL)
    return {"vowel": row["vowel"], "take": _take_view(row),
            "medianF1": round(check["medianF1"], 1), "medianF2": round(check["medianF2"], 1),
            "f1Diff": round(check["f1Diff"], 4), "f2Diff": round(check["f2Diff"], 4)}


def session_view(db: Session, session: CalibrationSessionRow) -> dict:
    takes = _session_takes(session)
    accepted_pitch = _pitch_take([t for t in takes if t["status"] == "accepted"])
    completed = session.status == "completed"
    result = None
    if completed and session.snapshot_id:
        snap = db.get(PitchRangeRow, session.snapshot_id)
        if snap is not None:
            result = {
                "ok": True, "status": "personal",
                "pitchRange": {"fLo": round(snap.f_lo, 1), "fHi": round(snap.f_hi, 1)},
                "vowelSpaceReady": bool(snap.vowel_space),
                "rangeSnapshotId": snap.id,
                "updatedAt": snap.created_at.isoformat() if snap.created_at else None,
            }
    pending_take = None if completed else _pending_take_view(takes)
    return {
        "sessionId": session.id,
        "textVersion": session.text_version,
        "passageText": session.passage_text,
        "status": session.status,
        "calcState": session.calc_state,
        **({"lastError": session.last_error} if session.last_error else {}),
        "vowels": _vowel_progress(db, takes),
        "passageAccepted": accepted_pitch is not None,
        "nextTask": None if completed else _next_task(takes),
        "takes": [_take_view(t) for t in takes],
        **({"pendingTake": pending_take} if pending_take else {}),
        **({"result": result} if result else {}),
    }


def create_or_get_session(db: Session, *, user_id: str, text_row) -> dict:
    """创建或返回当前用户进行中的会话（一条 active 会话；完成后再标定建新会话）。"""
    session = (db.query(CalibrationSessionRow)
               .filter(CalibrationSessionRow.user_id == user_id,
                       CalibrationSessionRow.status == "active")
               .order_by(CalibrationSessionRow.created_at.desc()).first())
    if session is None:
        session = CalibrationSessionRow(
            id=new_id("cal_"),
            user_id=user_id,
            text_version=text_row.text_version,
            passage_text=text_row.text,
            passage_pinyin=text_row.syllables,
            status="active", calc_state="idle",
            created_at=now(), updated_at=now(),
        )
        db.add(session)
        db.commit()
    return session_view(db, session)


# ---------------- 单条录音验收 ----------------

def _reject_take(db: Session, audio: AudioRow, reason: str, signal: dict | None) -> dict:
    """验收不通过的录音立即失效（已上传的音频不再可用），不下会话记录。"""
    mark_audio_deleted(db, audio)
    db.commit()
    return {"outcome": "retry_take", "reason": reason, "signal": signal}


def _store_take(db: Session, *, session: CalibrationSessionRow, audio: AudioRow,
                kind: str, vowel: str | None, ordinal: int, measurements: dict) -> dict:
    takes = _session_takes(session)
    take = {
        "ordinal": ordinal, "audio_id": audio.id, "kind": kind, "vowel": vowel,
        "status": "accepted", "result": measurements,
        "created_at": now().isoformat(),
    }
    takes.append(take)
    _persist_takes(session, takes)
    db.flush()
    return take


def _retire_take(db: Session, session: CalibrationSessionRow, takes: list[dict],
                 take: dict) -> None:
    """录音被替换/不再参与计算：标记 replaced 并按私有音频清理机制失效。"""
    take["status"] = "replaced"
    _persist_takes(session, takes)
    audio = db.get(AudioRow, take["audio_id"])
    if audio is not None:
        mark_audio_deleted(db, audio)


def _vowel_outcome(db: Session, session: CalibrationSessionRow, take: dict) -> dict:
    """元音一致性判定（中位数比对）：第 1 条直接采纳为临时基准；其后每条与
    已采纳条目的跨条中位数比对。通过则采纳；未过且该元音未用自动补录预算
    时，作废本条、记入预算并要求补录一条；预算已用则本条转 pending 等待
    人工决断（不占已采纳）。返回 outcome 与决断所需的比对数值。"""
    takes = _session_takes(session)
    current = next(t for t in takes if t["audio_id"] == take["audio_id"])
    accepted = [t for t in _takes_by_vowel(takes, take["vowel"])
                if t["status"] == "accepted"]
    measurements = _measurements(accepted)
    if len(measurements) <= 1:
        return {"outcome": "accepted"}
    check = check_against_median(measurements[:-1], measurements[-1],
                                 CONSISTENCY_F1_REL, CONSISTENCY_F2_REL)
    if check["pass"]:
        return {"outcome": "accepted"}
    if not _auto_supplement_used(session).get(take["vowel"]):
        _mark_auto_supplement(session, take["vowel"])
        current["status"] = "replaced"
        _persist_takes(session, takes)
        audio = db.get(AudioRow, current["audio_id"])
        if audio is not None:
            mark_audio_deleted(db, audio)
        return {"outcome": "additional_take_required"}
    current["status"] = "pending"
    _persist_takes(session, takes)
    return {"outcome": "pending_decision",
            "medianF1": round(check["medianF1"], 1), "medianF2": round(check["medianF2"], 1),
            "f1Diff": round(check["f1Diff"], 4), "f2Diff": round(check["f2Diff"], 4)}


def accept_vowel_take(db: Session, *, user_id: str, session: CalibrationSessionRow,
                      audio_id: str, vowel: str) -> dict:
    audio = _take_audio(db, user_id=user_id, audio_id=audio_id)
    signal = analysis.check_signal(audio_path(audio), purpose=VOWEL_PURPOSE)
    if signal.verdict != "pass":
        return _reject_take(db, audio, _signal_advice(signal), signal.to_dict())
    try:
        measurements = measure_vowel_take(audio_path(audio), vowel=vowel)
    except f0_pipeline.F0PipelineError:
        return _reject_take(db, audio, "这段录音没有足够的稳定嗓音，请用正常说话的音量重录",
                            signal.to_dict())
    if not measurements.get("ok"):
        return _reject_take(db, audio, measurements["reason"], signal.to_dict())

    ordinal = max((t["ordinal"] for t in _takes_by_vowel(_session_takes(session), vowel)),
                  default=0) + 1
    take = _store_take(db, session=session, audio=audio, kind="vowel", vowel=vowel,
                       ordinal=ordinal, measurements=measurements)
    outcome = _vowel_outcome(db, session, take)
    _touch_session(session)
    db.commit()
    return {"outcome": outcome.pop("outcome"), "reason": None, "signal": None,
            "take": _take_view(take), **outcome}


# ---------------- 人工决断（pending 条目） ----------------

def decide_pending_take(db: Session, *, user_id: str, session_id: str, action: str) -> dict:
    """人工决断：处理会话中唯一一条 pending 元音录音。adopt 采纳为有效条目
    （由此达到目标条数即自然推进）；reject 作废本条并引导重录；discard_vowel
    作废该元音全部已采纳与待决断条目、清补录预算（从该元音第 1 条重新开始）。"""
    session = _owned_session(db, user_id=user_id, session_id=session_id)
    if session.status != "active":
        raise ApiError(422, "VALIDATION_ERROR", "标定会话已完成，请重新发起标定")
    if action not in DECISION_ACTIONS:
        raise ApiError(422, "VALIDATION_ERROR",
                       "action 必须是 adopt、reject 或 discard_vowel")
    takes = _session_takes(session)
    pending = [t for t in takes if t["status"] == "pending"]
    if not pending:
        raise ApiError(422, "VALIDATION_ERROR", "没有等待人工决断的录音")
    row = pending[0]
    if action == "adopt":
        row["status"] = "accepted"
    elif action == "reject":
        _retire_take(db, session, takes, row)
    else:   # discard_vowel
        for t in _takes_by_vowel(takes, row["vowel"]):
            if t["status"] in ("accepted", "pending"):
                _retire_take(db, session, takes, t)
        _clear_auto_supplement(session, row["vowel"])
    _persist_takes(session, takes)
    _touch_session(session)
    db.commit()
    return session_view(db, session)


def accept_pitch_take(db: Session, *, user_id: str, session: CalibrationSessionRow,
                      audio_id: str) -> dict:
    audio = _take_audio(db, user_id=user_id, audio_id=audio_id)
    # 短文使用语流录音的质量参数（沿用现有标定时长范围 1.5–40 s）
    signal = analysis.check_signal(audio_path(audio), purpose=PASSAGE_PURPOSE)
    if signal.verdict != "pass":
        return _reject_take(db, audio, _signal_advice(signal), signal.to_dict())
    try:
        track = f0_pipeline.extract_track(audio_path(audio))
    except f0_pipeline.F0PipelineError:
        return _reject_take(db, audio, "这段录音没有足够的稳定嗓音，请用正常说话的音量再读一遍",
                            signal.to_dict())

    segments = _passage_segments(session, audio, track)
    frequencies = f0_pipeline.calibration_frequencies(track, segments)
    rng = analysis.robust_pitch_range(frequencies)
    if rng is None:
        return _reject_take(db, audio,
                            "这段录音没有读出足够的音高起伏，请按提示词的声调、"
                            "用正常说话的音量再读一遍",
                            signal.to_dict())
    f_lo, f_hi = rng
    measurements = {
        "fLo": round(f_lo, 1), "fHi": round(f_hi, 1),
        "f0Median": round(float(np.nanmedian(frequencies)), 1),
        "validFrames": int(len(frequencies)),
        "textVersion": session.text_version,
    }
    take = _store_take(db, session=session, audio=audio, kind="pitch", vowel=None,
                       ordinal=1, measurements=measurements)
    _touch_session(session)
    db.commit()
    return {"outcome": "accepted", "reason": None, "signal": None, "take": _take_view(take)}


def _take_audio(db: Session, *, user_id: str, audio_id: str) -> AudioRow:
    """会话录音校验：归属、未删除、标定用途、未被其它任务占用。"""
    audio = get_audio_for_read(db, audio_id=audio_id, user_id=user_id,
                               purposes=("calibration",))
    for session in db.query(CalibrationSessionRow).filter(
            CalibrationSessionRow.takes_payload.is_not(None)).all():
        if any(t["audio_id"] == audio_id for t in _session_takes(session)):
            raise ApiError(422, "VALIDATION_ERROR", "这条录音已被其它标定任务占用，请重新录制")
    return audio


def _passage_segments(session: CalibrationSessionRow, audio: AudioRow,
                      track: f0_pipeline.PitchTrack) -> list[tuple[float, float]]:
    """短文音节时间戳：评分服务（read_chapter 题型）优先，失败退回有声段等分。"""
    syllables = json.loads(session.passage_pinyin)
    text = "".join(s["text"] for s in syllables)
    pinyin = "|".join(s["pinyin"] for s in syllables)
    segments: list[tuple[float, float]] = []
    try:
        prov = get_provider().evaluate(str(audio_path(audio)), text, pinyin=pinyin,
                                       category=PASSAGE_CATEGORY)
        segments = [(s.t0, s.t1) for s in prov.syllables]
    except Exception:
        segments = []
    if not segments:
        voiced = [[float(track.times[a]), float(track.times[b])]
                  for a, b in f0_pipeline._runs(np.isfinite(track.f0)) if b > a]
        segments = _split_voiced_equal(voiced, max(1, len(syllables)))
    return segments


def _touch_session(session: CalibrationSessionRow) -> None:
    session.updated_at = now()


def accept_take(db: Session, *, user_id: str, session_id: str, audio_id: str,
                kind: str, vowel: str | None) -> dict:
    """单条录音验收入口：校验任务类型与顺序，按 kind 分派。"""
    session = _owned_session(db, user_id=user_id, session_id=session_id)
    if session.status != "active":
        raise ApiError(422, "VALIDATION_ERROR", "标定会话已完成，请重新发起标定")
    next_task = _next_task(_session_takes(session))
    if kind == "vowel":
        if vowel not in ANCHORS:
            raise ApiError(422, "VALIDATION_ERROR", "vowel 必须是 i、u、a、ü 之一")
        if next_task is not None and next_task.get("pendingDecision") and next_task["vowel"] == vowel:
            raise ApiError(422, "VALIDATION_ERROR",
                           "这个元音有一条录音等待人工决断，请先处理决断后再录音")
        if next_task is None or next_task["kind"] != "vowel" or next_task["vowel"] != vowel:
            raise ApiError(422, "VALIDATION_ERROR", "请按当前任务顺序录音")
        return accept_vowel_take(db, user_id=user_id, session=session,
                                 audio_id=audio_id, vowel=vowel)
    if kind != "pitch":
        raise ApiError(422, "VALIDATION_ERROR", "kind 必须是 vowel 或 pitch")
    if next_task is None or next_task["kind"] != "pitch":
        raise ApiError(422, "VALIDATION_ERROR", "请按当前任务顺序录音")
    return accept_pitch_take(db, user_id=user_id, session=session, audio_id=audio_id)


# ---------------- 最终计算 ----------------

def request_completion(db: Session, *, user_id: str, session_id: str) -> dict:
    """任务齐备后启动最终计算；幂等，重复请求返回同一计算状态。"""
    session = _owned_session(db, user_id=user_id, session_id=session_id)
    if session.status == "completed" or session.calc_state == "processing":
        return session_view(db, session)
    takes = _session_takes(session)
    incomplete = [v["key"] for v in _vowel_progress(db, takes) if not v["done"]]
    if incomplete or _pitch_take([t for t in takes if t["status"] == "accepted"]) is None:
        missing = "、".join(incomplete) if incomplete else "音域短文"
        raise ApiError(422, "VALIDATION_ERROR", f"标定任务尚未完成（缺 {missing}）")
    claimed = (db.query(CalibrationSessionRow)
               .filter(CalibrationSessionRow.id == session.id,
                       CalibrationSessionRow.status == "active",
                       CalibrationSessionRow.calc_state.in_(("idle", "failed")))
               .update({"calc_state": "processing", "last_error": None,
                        "updated_at": now()}, synchronize_session="fetch"))
    db.commit()
    if not claimed:
        return session_view(db, session)
    if executor.try_submit(compute_session_calibration, session_id=session.id) is None:
        session.calc_state = "idle"
        db.commit()
        raise ApiError(503, "SERVER_BUSY", "当前处理排队已满，请稍后重试",
                       headers={"Retry-After": "5"})
    return session_view(db, session)


def compute_session_calibration(*, session_id: str) -> dict:
    """执行器线程内自建数据库会话（与 compute_calibration 同款约束）。

    成功：同一事务写个人标定值、不可变快照与会话完成状态，会话录音即删；
    失败：会话回到可重试状态（calc_state=failed），同一会话可重新发起计算。
    """
    db = get_session()
    try:
        try:
            return _compute_session(db, session_id)
        except Exception as exc:  # noqa: BLE001 计算失败须落库为可重试状态
            db.rollback()
            session = db.get(CalibrationSessionRow, session_id)
            if session is not None:
                session.calc_state = "failed"
                session.last_error = f"{type(exc).__name__}: {exc}"
                _touch_session(session)
                db.commit()
            return {"ok": False, "reason": "标定计算失败，请稍后重试"}
    finally:
        db.close()


def _compute_session(db: Session, session_id: str) -> dict:
    session = db.get(CalibrationSessionRow, session_id)
    if session is None or session.status == "completed":
        return {"ok": True}
    takes = [t for t in _session_takes(session) if t["status"] == "accepted"]

    # 直接用各已采纳条目验收时存储的测量构建个人元音空间（不再重测音频）
    takes_data: dict[str, list[dict]] = {v: [] for v in ANCHORS}
    for t in takes:
        if t["kind"] != "vowel":
            continue
        measurements = t["result"]
        if not measurements or not measurements.get("ok"):
            raise ValueError(f"元音录音测量缺失（{t['vowel']} 第 {t['ordinal']} 条）")
        takes_data[t["vowel"]].append(measurements)

    vowel_space = calibrate_personal_vowel_space(takes_data)

    pitch = _pitch_take(takes)
    if pitch is None:
        raise ValueError("会话缺少音域短文录音")
    pitch_measurements = pitch["result"]
    f_lo, f_hi = float(pitch_measurements["fLo"]), float(pitch_measurements["fHi"])

    range_row = create_range_row(db, user_id=session.user_id, kind="calibration",
                                 f_lo=f_lo, f_hi=f_hi, vowel_space=vowel_space,
                                 created_from={"kind": "calibration_session",
                                               "sessionId": session_id})
    session.status = "completed"
    session.calc_state = "done"
    session.snapshot_id = range_row.id
    _touch_session(session)
    # 会话录音按私有音频清理机制处理：完成即失效，物理删除走清理任务
    for t in _session_takes(session):
        audio = db.get(AudioRow, t["audio_id"])
        if audio is not None:
            mark_audio_deleted(db, audio)
    db.commit()
    return {"ok": True, "rangeSnapshotId": range_row.id}
