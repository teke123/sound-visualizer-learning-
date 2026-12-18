"""Build and run an optional multimodal request after the score is saved."""
from __future__ import annotations

import base64
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import update

from app.db import JSONText, get_session
from app.detection.models import PronunciationAdviceRow, RecordingRow
from app.llm import chat_json
from app.llm.errors import LLMSchemaError
from app.pinyin_utils import annotated_syllables
from app.platform.executor import BoundedExecutor

logger = logging.getLogger("svs")
_executor = BoundedExecutor(workers=2, queue_limit=8)
PARTS = ("initial", "final", "tone")
REASONS = ("poor_audio", "insufficient_evidence", "conflicting_evidence")
# 卷面总分达到该值视为高分：本次整体已达标，不再调用大模型（话术与建议一并跳过）
HIGH_SCORE_SKIP = 85.0

SYSTEM_PROMPT = """你是普通话发音教练。只处理输出 Schema 指定的音节和部位。键 sN_part 中 N 是从 0 开始的音节编号，initial、final、tone 分别表示声母、韵母、声调。passed 是讯飞判定通过的部位，无需点评。
practice 是页面上的发音要领。禁止重复通用说明中的标准定义。

先听录音，再用波形和语谱图核对。随消息附带若干图像：第一张（若有）是判错音节时间窗的波形、语谱与个人 z 空间 F1/F2（含参考发音人元音区叠加），其余依次对应 context 中 figureImages 列表的文件名——P01 全录音总览韵律、P02 声调与元音归一、P03 塞音塞擦音、P04 摩擦频谱、P05 鼻音动态、P06 边音过渡。对齐边界、音高、共振峰、事件位置和声学数值都由程序自动估计，可能有误。归一化依赖自动测量和个人标定，也可能有误。它们仅供辅助；如果与录音或底图不符，可以忽略。有疑问的追踪结果及其归一化版本不能互相印证。

automaticMeasurements 的韵母条目给出 F1/F2 中点值、稳态中位数（Hz）与个人元音空间 z 值；vowelComparison 是韵母中点 z 值相对参考发音人元音区的位置，deviation 为 z 空间偏差。没有稳态参考区的关卡（如复韵母）的韵母条目另带 trajectoryLengthHz、trajectoryAngleDegree、f2SlopeHzPerMs 动态轨迹特征，反映发音过程中的滑动动程。

automaticMeasurements 的声调条目给出实测调型（Chao 数字）、个人音域五度值的起点/终点/转折/跨度与音节内嘎裂区间；reference 是标准示范调型与五度差值（用户减示范，正值偏高），差值仅在个人音域标定有效时下发。这些数值与韵母数值同样仅供辅助，可能有误。

输入含 previousRound 时表示本次是同一关卡的对照重录：previousRound.context 是上一轮录音发给你的同结构材料，previousRound.reply 是上一轮的逐项建议与四步话术。请对比两轮数据：逐项 analysis 指出相对上一轮的进步或退步，nextAction 针对本轮遗留问题给调整；script 四步话术以本轮为主，但要点明与上一轮相比的变化，不要照抄上一轮回复。

能辨认具体偏差时，返回 explained。analysis 用一句话描述本次录音中听到或看到的偏差；nextAction 给一个下一遍就能做的调整。可以建议怎样动舌或调整口型，但不要把录音无法确认的动作写成事实。

录音质量不足、可用证据不足，或证据矛盾且无法消解时，返回 unable_to_assess，选择最贴切的 reasonCode，不写分析或建议。逐项判断，一项无法判断不影响其他项。

另外返回 script：面向学习者的四步反馈，依次为①现象（这次实际读成了什么样）②可能原因（为什么会这样）③可感知提示（下一遍怎么注意）④安全短练习（一个马上能做的小练习）。内容只依据输入里的现象、分数和录音证据，讲法可以自由发挥，但不要编造现象之外的问题；现象为空时按通过的情况写肯定与巩固建议。
用简明中文，只返回符合 Schema 的 JSON。"""


@dataclass
class AdviceRequest:
    context: dict
    targets: dict[str, dict]
    parts_by_index: dict[int, set[str]]
    formants: dict | None = None   # 结果侧共振峰对比报告（_formants_report），供韵母数值与参考区
    curve: dict | None = None      # 结果侧声调曲线（analyze_user_curve），供声调条目与标准示范差值


@dataclass
class AdviceMaterial:
    """随请求发给模型的材料；下载的"大模型反馈材料"即此内容的忠实快照。"""

    context: dict               # user 文本（JSON 序列化后随请求发送）
    image: bytes | None         # render_advice 渲染的目标音节面板 PNG（第一张图）；音频为录音 wav 原文件
    figures: list[bytes]        # 证据类别图（P01–P06 按目标声音类型挑选，逐张独立发送）
    figure_names: list[str]     # 与 figures 一一对应的文件名

    @property
    def image_names(self) -> list[str]:
        """实际发送顺序的全部文件名（面板在前）。"""
        return (["advice_panels.png"] if self.image is not None else []) + self.figure_names


@dataclass
class PreviousRound:
    """对照重录的上一轮材料（管线线程从上一条录音的证据快照与建议行组装）。

    context 为上一轮发给模型的同结构材料（llm_input 快照）；image 为上一轮的
    面板 PNG；reply 为上一轮回复摘要（逐项 + 四步话术），缺失时按首轮降级。
    """

    recording_id: str
    context: dict
    image: bytes | None
    reply: dict | None


def plan_request(provider, detection: dict, practice: list[str], *, phenomena: list[dict],
                 score: dict | None, level_layer: str, target_sound: str | None,
                 dialect: str | None, formants: dict | None,
                 curve: dict | None = None) -> AdviceRequest | None:
    """Use explicit phone results; missing diagnostics do not count as passed.

    音节/词层 dp_message 非 0（漏/增/回/替整个音节）时部位判定不可信，
    该音节不出证据；音素层 dp 非 0（如韵母被替换）只判所在部位错，
    声调仍以该音素 perr_msg 为准。phenomena/score/关卡信息/方言背景供四步
    话术（script）生成使用，不影响建议目标的选择。"""
    if not provider.provider_version.startswith("xfyun") or provider.reading.get("disordered"):
        return None
    try:
        expected = annotated_syllables(detection.get("evaluationText", ""),
                                       detection.get("evaluationPinyin", ""))
    except ValueError:
        return None
    if len(expected) != len(provider.syllables) or any(
            target["text"] != actual.text for target, actual in zip(expected, provider.syllables)
    ):
        return None
    syllables, targets, parts_by_index = [], {}, {}
    for index, (target, actual) in enumerate(zip(expected, provider.syllables)):
        phones = actual.detail.get("phones") or []
        checked = {}
        if not any(actual.detail.get(k) for k in ("dpMessage", "wordDpMessage", "syllableDpMessage")):
            initials, finals, tones = [], [], []
            for p in phones:
                perr = p.get("perrMsg")
                if p.get("part") == "initial":
                    if not (p.get("content") or "").startswith("_"):
                        if p.get("dpMessage", 0) != 0 or perr == 1:
                            initials.append(True)
                        elif perr == 0:
                            initials.append(False)
                elif p.get("part") == "final":
                    if p.get("dpMessage", 0) != 0:
                        finals.append(True)            # 音素被替换：韵母判错
                        if perr in (2, 3):
                            tones.append(True)         # 引擎同时明确声调错
                    elif perr in (1, 3):
                        finals.append(True)
                        if perr == 3:
                            tones.append(True)
                    elif perr in (0, 2):
                        finals.append(False)
                        tones.append(perr == 2)
            if initials:
                checked["initial"] = any(initials)
            if finals:
                checked["final"] = any(finals)
            if tones:
                checked["tone"] = any(tones)
        syllable = {"index": index, "text": target["text"], "pinyin": target["pinyin"]}
        syllables.append({**syllable, "passed": [part for part in PARTS if checked.get(part) is False]})
        for part in PARTS:
            if checked.get(part) is True:
                targets[f"s{index}_{part}"] = {**syllable, "part": part}
                parts_by_index.setdefault(index, set()).add(part)
    if not targets:
        return None
    context = {
        "syllables": syllables,
        "practice": practice,
        "phenomena": [{"tag": p["tag"], "description": p["description"],
                       "syllable": p.get("syllable"), "deviation": p.get("deviation")}
                      for p in phenomena],
        "score": score,
        "level": {"layer": level_layer, "targetSound": target_sound},
        "dialectBackground": dialect,
    }
    return AdviceRequest(context, targets, parts_by_index, formants, curve)


def response_schema(targets: dict[str, dict]) -> dict:
    def object_of(properties: dict) -> dict:
        return {"type": "object", "required": list(properties), "additionalProperties": False,
                "properties": properties}

    def enum(*values: str) -> dict:
        return {"type": "string", "enum": list(values)}

    sentence = {"type": "string", "minLength": 1}
    branches = [
        object_of({"status": enum("explained"), "analysis": sentence, "nextAction": sentence}),
        object_of({"status": enum("unable_to_assess"), "reasonCode": enum(*REASONS)}),
    ]
    four_step = object_of({"phenomenon": sentence, "possibleCause": sentence,
                           "cue": sentence, "practice": sentence})
    properties = {key: {"anyOf": branches} for key in targets}
    properties["script"] = object_of({
        "steps": {"type": "array", "items": four_step, "minItems": 4, "maxItems": 4},
    })
    return object_of(properties)


def build_material(request: AdviceRequest, measured,
                   figures: list[dict] | None = None,
                   previous: PreviousRound | None = None) -> AdviceMaterial:
    """组装随请求发给模型的全部材料（管线线程执行一次，下载与调用共用同一份）。

    figures 为证据类别图（name/mime_type/data_url，由管线按目标声音类型
    挑选），解码后作为独立图像 part 逐张发送，排在判错音节面板之后。
    """
    from app.acoustics.pronunciation_figures.render import render_advice

    context = dict(request.context)
    if previous is not None:
        # 对照重录：上一轮材料与回复整体折叠进 context（SYSTEM_PROMPT 定义对比语义）
        context["previousRound"] = {
            "recordingId": previous.recording_id,
            "context": previous.context,
            "reply": previous.reply,
        }
    report = request.formants or {}
    if report:
        # 只带参考区中心与偏差，椭圆顶点不下发（省 token，模型也用不上）
        comparison = {"status": report["status"]}
        if report.get("note"):
            comparison["note"] = report["note"]
        if report.get("status") == "ok":
            comparison.update(space=report["space"], user=report["user"],
                              referenceRegion={"center": report["referenceRegion"]["center"]},
                              deviation=report["deviation"])
        context["vowelComparison"] = comparison
    if measured is not None:
        numbers = []
        # 复韵母等无稳态参考区语义的关卡：韵母条目改带动态轨迹特征
        trajectory = "referenceRegion" not in report
        for index, parts in request.parts_by_index.items():
            s = measured.syllables[index]
            consonant = s["consonant"] or {}
            if "initial" in parts and s["reliability"]["vot"]:
                numbers.append({"syllableIndex": index, "estimatedVotMs": consonant["vot_ms"],
                                "intervalSec": [consonant["release_s"], consonant["voicing_onset_s"]]})
            if "final" in parts and s["reliability"]["vowel"]:
                vowel = s["vowel"]
                entry = {"syllableIndex": index, "vowelLabel": s["final"]["label"],
                         "f1MidHz": vowel["mid_hz"][0], "f2MidHz": vowel["mid_hz"][1],
                         "f1SteadyHz": vowel["steady_hz"][0], "f2SteadyHz": vowel["steady_hz"][1]}
                mid_z = vowel.get("mid_z")
                if mid_z is not None:
                    entry.update(f1MidZ=mid_z[0], f2MidZ=mid_z[1])
                if trajectory:
                    entry.update(trajectoryLengthHz=vowel.get("trajectory_length_hz"),
                                 trajectoryAngleDegree=vowel.get("trajectory_angle_degree"),
                                 f2SlopeHzPerMs=(s["nasal_coda"] or {}).get("F2_slope_hz_per_ms"))
                numbers.append(entry)
            if "tone" in parts and s["reliability"]["tone_shape"]:
                tone = s["tone"]
                entry = {"syllableIndex": index, "toneTarget": s["tone_target"],
                         "chao": tone["chao"], "startDegree": tone["start_degree"],
                         "endDegree": tone["end_degree"]}
                if tone.get("turning"):
                    entry["turning"] = {"kind": tone["turning"]["kind"],
                                        "degree": tone["turning"]["degree"]}
                degrees = [v for v in tone["contour_degree"] if v is not None]
                if degrees:
                    entry["spanDegree"] = round(max(degrees) - min(degrees), 2)
                creaky = (s["timeline"] or {}).get("creaky_intervals_s") or []
                if creaky:
                    entry["creakyIntervalsSec"] = creaky
                segments = (request.curve or {}).get("segments") or []
                ref = segments[index].get("reference") if index < len(segments) else None
                reference = _tone_reference(tone, ref,
                                            height_ok=s["reliability"]["absolute_pitch"])
                if reference:
                    entry["reference"] = reference
                numbers.append(entry)
        if numbers:
            context["automaticMeasurements"] = numbers
    region = report["referenceRegion"] if report.get("status") == "ok" else None
    image = render_advice(measured, request.parts_by_index, region) if measured is not None else None
    figure_parts: list[bytes] = []
    figure_names: list[str] = []
    for figure in figures or []:
        figure_parts.append(base64.b64decode(figure["data_url"].split(",", 1)[1]))
        figure_names.append(figure["name"])
    if image is not None or figure_names:
        # 图像名与随消息附带的图像顺序一一对应（SYSTEM_PROMPT 已说明映射关系）
        context["figureImages"] = (["advice_panels.png"] if image is not None else []) + figure_names
    return AdviceMaterial(context, image, figure_parts, figure_names)


def _previous_history(previous: PreviousRound) -> list[dict]:
    """对照重录的多轮 history：上一轮 user 消息（材料 context + 面板图像）
    与 assistant 消息（上一轮回复摘要）。图像沿用 pronunciation 配置档的降采样上限。"""
    from app.llm.config import resolve as resolve_llm
    from app.llm.content import build_content

    side = resolve_llm(profile="pronunciation").image_max_side
    content = build_content(
        json.dumps(previous.context, ensure_ascii=False, allow_nan=False),
        images=[previous.image] if previous.image is not None else None,
        image_max_side=side,
    )
    reply = json.dumps(previous.reply, ensure_ascii=False, allow_nan=False) \
        if previous.reply else "（上一轮未产出结构化回复）"
    return [{"role": "user", "content": content},
            {"role": "assistant", "content": reply}]


def generate(request: AdviceRequest, material: AdviceMaterial, path: Path,
             previous: PreviousRound | None = None) -> tuple[list[dict], list[dict] | None]:
    # 凭据隔离：只认 pronunciation 配置档（LLM_PRONUNCIATION_*，configured 已把关），
    # 永不回退到其他档的 Key；超时走 LLM_PRONUNCIATION_TIMEOUT，由 app.llm.config 解析。
    images = ([material.image] if material.image is not None else []) + material.figures
    response = chat_json(
        SYSTEM_PROMPT, json.dumps(material.context, ensure_ascii=False, allow_nan=False),
        audios=[path], images=images or None,
        history=_previous_history(previous) if previous is not None else None,
        schema=response_schema(request.targets), profile="pronunciation",
    )
    for item in response.values():
        if item.get("status") == "explained" and not all(
                item[field].strip() for field in ("analysis", "nextAction")):
            raise LLMSchemaError("模型返回空白发音建议")
    items = [{**target, **response[key]} for key, target in request.targets.items()]
    return items, _script_steps(response)


def input_payload(material: AdviceMaterial) -> dict:
    """下载用的大模型反馈材料 = 实际请求输入的忠实快照（音频为本次录音 wav 原文）。

    image 保留面板快照（对照重录的上一轮恢复依赖它）；类别图数据随证据
    载荷 images 下发（见 image_entries），imageNames 记录实际发送顺序。
    """
    image = None
    if material.image is not None:
        encoded = base64.b64encode(material.image).decode("ascii")
        image = {"name": "advice_panels.png", "mime_type": "image/png",
                 "data_url": f"data:image/png;base64,{encoded}"}
    return {"system": SYSTEM_PROMPT, "context": material.context,
            "audio": {"format": "wav"}, "image": image,
            "imageNames": material.image_names}


def image_entries(material: AdviceMaterial) -> list[dict]:
    """随请求发送的全部图像（面板在前、类别图在后），含数据。

    证据载荷 images 直接采用该清单——结果页图库与模型输入严格同源。
    """
    entries = []
    if material.image is not None:
        encoded = base64.b64encode(material.image).decode("ascii")
        entries.append({"name": "advice_panels.png", "mime_type": "image/png",
                        "data_url": f"data:image/png;base64,{encoded}"})
    for name, data in zip(material.figure_names, material.figures):
        encoded = base64.b64encode(data).decode("ascii")
        entries.append({"name": name, "mime_type": "image/png",
                        "data_url": f"data:image/png;base64,{encoded}"})
    return entries


def _tone_reference(tone: dict, ref: dict | None, *, height_ok: bool) -> dict | None:
    """标准示范曲线侧证据（compute_standard_curve 与用户曲线同一条 F0 管线预计算）。

    示范调型（Chao 数字）有就下发；五度差值（用户 − 示范，正值偏高）仅在
    个人音域标定有效（height_ok）、示范段质量可诊断（canDiagnose，参考侧的
    absolute_pitch 口径对应物）且成对比较点充足（≥10 对）时下发——与
    compare.py 的声调高度对比同口径。
    """
    if not ref:
        return None
    out: dict = {}
    if ref.get("chao"):
        out["chao"] = ref["chao"]
    ref_ok = (ref.get("quality") or {}).get("canDiagnose")
    if height_ok and ref_ok:
        pairs = [(x, p.get("degree")) for x, p in zip(tone["contour_degree"], ref.get("comparisonPoints") or [])
                 if x is not None and p.get("degree") is not None]
        if len(pairs) >= 10:
            diffs = [x - y for x, y in pairs]
            out["meanDegreeDiff"] = round(sum(diffs) / len(diffs), 2)
            out["meanAbsDegreeDiff"] = round(sum(abs(d) for d in diffs) / len(diffs), 2)
            features = ref.get("featurePoints") or {}
            ref_start = (features.get("start") or {}).get("degree")
            ref_end = (features.get("end") or {}).get("degree")
            if tone["start_degree"] is not None and ref_start is not None:
                out["startDegreeDiff"] = round(tone["start_degree"] - ref_start, 2)
            if tone["end_degree"] is not None and ref_end is not None:
                out["endDegreeDiff"] = round(tone["end_degree"] - ref_end, 2)
    return out or None


def _script_steps(response: dict) -> list[dict] | None:
    """话术结构兜底校验：Schema 已约束，此处只挡模型输出畸形时的落库。"""
    steps = (response.get("script") or {}).get("steps")
    fields = ("phenomenon", "possibleCause", "cue", "practice")
    if not isinstance(steps, list) or len(steps) != 4 or not all(
            isinstance(s, dict) and all(isinstance(s.get(k), str) and s.get(k) for k in fields)
            for s in steps):
        return None
    return [{**s, "wordingSource": "llm"} for s in steps]


def configured() -> bool:
    """发音建议用独立凭据：三个 LLM_PRONUNCIATION_* 变量齐备才启用。

    不回退 LLM_DEFAULT_*（app.llm.config 的档级回退在 configured 通过后
    不会触发），绝不落到别的模型/网关的 Key 上。
    """
    return all(os.environ.get(f"LLM_PRONUNCIATION_{name}", "").strip()
               for name in ("BASE_URL", "MODEL", "API_KEY"))


def high_score(score: dict | None) -> bool:
    """卷面总分达到 HIGH_SCORE_SKIP 视为高分（缺分项/无分数不算高分）。"""
    return (score is not None and score.get("overall") is not None
            and score["overall"] >= HIGH_SCORE_SKIP)


def _pending_update(recording_id: str):
    return update(PronunciationAdviceRow).where(
        PronunciationAdviceRow.recording_id == recording_id,
        PronunciationAdviceRow.status == "pending",
        RecordingRow.__table__.select().where(
            RecordingRow.id == recording_id, RecordingRow.deleted_at.is_(None)).exists(),
    )


def _finish(recording_id: str, status: str, items: list[dict] | None = None,
            script_status: str | None = None, script: list[dict] | None = None) -> None:
    with get_session() as db:
        values: dict = {"status": status,
                        "items": JSONText.dump(items) if items is not None else None}
        if script_status is not None:
            values["script_status"] = script_status
            values["script"] = JSONText.dump(script)
        db.execute(_pending_update(recording_id).values(**values))
        db.commit()


def _run(recording_id: str, request: AdviceRequest, material: AdviceMaterial, path: Path,
         previous: PreviousRound | None = None) -> None:
    with get_session() as db:
        rec = db.get(RecordingRow, recording_id)
        if rec is None or rec.deleted_at is not None:
            return
    try:
        items, steps = generate(request, material, path, previous=previous)
    except Exception as exc:
        # Model/provider errors can carry request or response content.
        logger.warning("录音 %s 的大模型反馈生成失败 (%s)", recording_id, type(exc).__name__)
        _finish(recording_id, "unavailable", script_status="unavailable")
        return
    _finish(recording_id, "ready", items,
            script_status="ready" if steps is not None else "unavailable", script=steps)


def enqueue(recording_id: str, request: AdviceRequest, material: AdviceMaterial, path: Path,
            previous: PreviousRound | None = None) -> None:
    if _executor.try_submit(_run, recording_id, request, material, path, previous) is None:
        _finish(recording_id, "unavailable", script_status="unavailable")


def recover_pending(db) -> None:
    db.execute(update(PronunciationAdviceRow).where(
        PronunciationAdviceRow.status == "pending").values(status="unavailable",
                                                           script_status="unavailable"))
    db.commit()
