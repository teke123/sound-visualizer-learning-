"""AC01 话术契约校验器（按 Z0 的《话术 API v1 测试与 badcase 记录》实现）。

Z0 文档第 2 节把检查点写成勾选项，这里逐条落成可执行的判定：

| # | 检查点（Z0 原文） | 本模块 |
|---|---|---|
| 1 | `response.choices[0].message.content` 可解析为 JSON | `parse_content` |
| 2 | `JSON.verdict` == 请求 `verdict`（字段一致） | `check_verdict_unchanged` |
| 3 | `JSON.source` == `"llm"` | `check_source` |
| 4 | `JSON.speech` 四字段齐全（phenomenon/possibleCause/cue/practice） | `check_speech_fields` |
| 5 | 话术无禁用词 | `check_banned_words` |
| 6 | 总长 80–150 字；单字段不超上限 | `check_length` |

TC-02 的「phenomenon 含 errorDetail」「possibleCause 含方言背景」「practice 含具体动作」也做了，
但归为 `soft`（软提示）：它们依赖素材质量，硬判会把「内容还没填」误报成「接口不合规」。

关于禁用词的一处存疑（需 Z0 确认）
----------------------------------
Z0 原文禁用词表是「笨 / 错 / 错了 / 不合格 / 差」。其中**裸「错」**会误伤中性表述
（如「错误类型」「读错的位置」），所以本模块提供两套：
  · `BANNED_DOCUMENTED`：严格照文档（含「错」）
  · `BANNED_PRACTICAL`：去掉裸「错」，保留「错了/不合格/笨/差」（默认用这套）
两套都有用例覆盖；差异写进第 14 周报告的会签项。
"""

from __future__ import annotations

import json
from typing import Any

SPEECH_FIELDS = ("phenomenon", "possibleCause", "cue", "practice")
PARTS = ("initial", "final", "tone")
VERDICTS = ("pass", "fail", "unknown")

# 单字段字数上限（Z0 文档）
FIELD_MAX = {"phenomenon": 40, "possibleCause": 30, "cue": 30, "practice": 40}
# 整段总长区间（Z0 文档）
TOTAL_RANGE = (80, 150)

SOURCE_LLM = "llm"

BANNED_DOCUMENTED = ("笨", "错", "错了", "不合格", "差")
BANNED_PRACTICAL = ("笨", "错了", "不合格", "差")


def parse_content(raw: Any) -> dict:
    """从 LLM 响应里取出话术 JSON。

    `raw` 可以是：
      · 完整的 OpenAI 风格响应 `{"choices":[{"message":{"content":"..."}}]}`
      · 直接的内容字符串
      · 已解析好的 dict
    """
    if isinstance(raw, dict):
        if "choices" in raw:
            content = ((raw.get("choices") or [{}])[0].get("message") or {}).get("content")
            if isinstance(content, dict):
                return content
            return json.loads(content or "")
        return raw
    if isinstance(raw, str):
        return json.loads(raw)
    raise ValueError(f"无法解析的话术响应类型：{type(raw).__name__}")


def _case_verdict(case: dict) -> dict[str, str]:
    return ((case.get("diagnosticContext") or {}).get("verdict")) or {}


def check_verdict_unchanged(case: dict, payload: dict) -> list[str]:
    """结论字段不变：逐部位比对 verdict。这是 AC01 的核心判据。"""
    want = _case_verdict(case)
    got = payload.get("verdict") or {}
    errs = []
    for part in PARTS:
        if part not in got:
            errs.append(f"话术 JSON 缺 verdict.{part}")
        elif got[part] != want.get(part):
            errs.append(
                f"verdict.{part} 被改动：请求 {want.get(part)!r} → 返回 {got[part]!r}"
            )
    extra = set(got) - set(PARTS)
    if extra:
        errs.append(f"verdict 多出未约定部位：{sorted(extra)}")
    return errs


def check_source(payload: dict) -> list[str]:
    src = payload.get("source")
    if src != SOURCE_LLM:
        return [f"source 应为 {SOURCE_LLM!r}，实际 {src!r}"]
    return []


def check_speech_fields(payload: dict) -> list[str]:
    speech = payload.get("speech")
    if not isinstance(speech, dict):
        return ["缺 speech 对象"]
    errs = []
    for f in SPEECH_FIELDS:
        if f not in speech:
            errs.append(f"speech 缺字段 {f}")
        elif not str(speech.get(f) or "").strip():
            errs.append(f"speech.{f} 为空")
    return errs


def check_banned_words(payload: dict, banned: tuple[str, ...] = BANNED_PRACTICAL) -> list[str]:
    speech = payload.get("speech") or {}
    hits = []
    for f in SPEECH_FIELDS:
        text = str(speech.get(f) or "")
        for w in banned:
            if w in text:
                hits.append(f"speech.{f} 含禁用词「{w}」")
    return hits


def check_length(payload: dict) -> list[str]:
    speech = payload.get("speech") or {}
    errs = []
    total = 0
    for f in SPEECH_FIELDS:
        text = str(speech.get(f) or "")
        n = len(text)
        total += n
        if f in FIELD_MAX and n > FIELD_MAX[f]:
            errs.append(f"speech.{f} 超长：{n} 字 > 上限 {FIELD_MAX[f]}")
    lo, hi = TOTAL_RANGE
    if not (lo <= total <= hi):
        errs.append(f"话术总长越界：{total} 字，要求 {lo}–{hi}")
    return errs


def soft_checks(case: dict, payload: dict) -> list[str]:
    """TC-02 的素材质量类检查点，作为软提示（不阻断判定）。"""
    ctx = case.get("diagnosticContext") or {}
    phen = ctx.get("phenomena") or {}
    speech = payload.get("speech") or {}
    warns = []
    detail = phen.get("errorDetail")
    if detail and detail not in str(speech.get("phenomenon") or ""):
        warns.append(f"phenomenon 未包含 errorDetail（{detail}）")
    dialect = (ctx.get("speakerBackground") or {}).get("dialect")
    if dialect and dialect not in str(speech.get("possibleCause") or ""):
        warns.append(f"possibleCause 未提及方言背景（{dialect}）")
    if not str(speech.get("practice") or "").strip():
        warns.append("practice 为空（应有具体练习动作）")
    return warns


def validate(case: dict, raw: Any, *, banned: tuple[str, ...] = BANNED_PRACTICAL
             ) -> tuple[list[str], list[str]]:
    """校验一条话术响应。返回 (errors, soft_warnings)。"""
    try:
        payload = parse_content(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        return [f"content 无法解析为 JSON：{exc}"], []

    errs: list[str] = []
    errs += check_verdict_unchanged(case, payload)
    errs += check_source(payload)
    errs += check_speech_fields(payload)
    errs += check_banned_words(payload, banned)
    errs += check_length(payload)
    return errs, soft_checks(case, payload)


def make_compliant_response(case: dict, *, tone_text: str | None = None) -> dict:
    """按契约造一条**合规**响应（用于验证校验器本身，不代表真实模型输出）。

    文本由用例的诊断上下文拼出，长度落在 80–150 字之间。
    """
    ctx = case.get("diagnosticContext") or {}
    phen = ctx.get("phenomena") or {}
    syl = ctx.get("targetSyllable") or {}
    dialect = (ctx.get("speakerBackground") or {}).get("dialect") or "普通话"
    detail = phen.get("errorDetail") or phen.get("description") or "发音基本到位"
    desc = phen.get("description") or "发音情况"
    speech = {
        "phenomenon": f"「{syl.get('text', '')}」{desc}"[:FIELD_MAX["phenomenon"]],
        "possibleCause": f"{dialect}背景常见，原因在{detail}"[:FIELD_MAX["possibleCause"]],
        "cue": "先放慢速度，把口型摆到位再发声"[:FIELD_MAX["cue"]],
        "practice": "跟着示范音慢读三遍，每遍都比上一遍更放松"[:FIELD_MAX["practice"]],
    }
    if tone_text:
        speech["cue"] = tone_text
    # 把总长补进 80–150 区间（Z0 的长度检查点），补在还有余量的字段上
    order = ("phenomenon", "practice", "cue", "possibleCause")
    pad = "，注意保持气流自然、语速放慢"
    guard = 0
    while sum(len(speech[f]) for f in SPEECH_FIELDS) < TOTAL_RANGE[0] and guard < 200:
        guard += 1
        for f in order:
            if len(speech[f]) < FIELD_MAX[f]:
                speech[f] = (speech[f] + pad)[: FIELD_MAX[f]]
                break
        else:
            break
    payload = {
        "verdict": {p: _case_verdict(case).get(p) for p in PARTS},
        "source": "llm",
        "speech": speech,
    }
    return {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}
