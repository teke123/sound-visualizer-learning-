"""AC01 话术一致性判据：**结论字段不变，只有话术文字可变**。

判据来源
--------
- SRS V2-AC01（第 13–16 周分工表 E 表）：「大模型结合方言/母语背景、检错现象、声学特征
  生成或改写四步话术；**结论字段不变**；LLM 不可用回落规则模板；有人审位」
- 演示口径（同表）：「同一检测结果：规则话术 vs 大模型话术并排，**现场人工审核改写一条，
  结论字段前后不变**；断网演示回落」
- 代码事实 `backend/app/api/schemas.py`：
    FourStep    = phenomenon / possibleCause / cue / practice / wordingSource
    Phenomenon  = tag / syllable / position{syllableIndex, part} / description
    ScoreBreakdown = overall + 声母/韵母/声调分项

因此「结论」= 现象集合（tag + 位置 + 音节）+ 四步条数与骨架 + 分数；
「话术文字」= 四步里那四段可读文本 + 现象描述。二者必须分开判。

用法
----
    from ac01.consistency import check_consistency
    report = check_consistency(rule_result, llm_result)
    assert report.ok, report.violations
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# 四步骨架：这四段必须在，缺一即结构损坏
FOUR_STEP_KEYS = ("phenomenon", "possibleCause", "cue", "practice")

# 允许被改写（即"话术"）的字段
REWRITABLE = ("phenomenon", "possibleCause", "cue", "practice")

# 规则话术的来源标记；LLM 改写后应变为其它值（约定 llm）
RULE_SOURCE = "rule_template"

# 分数分项（与 rules.build_phenomena_and_four_steps 的输出对齐）
SCORE_KEYS = ("overall", "initial", "final", "tone")


def conclusion_fingerprint(result: dict[str, Any]) -> dict[str, Any]:
    """抽取「结论」指纹：只含有判定意义的字段，不含任何可改写文本。"""
    phenomena = result.get("phenomena") or []
    steps = result.get("fourSteps") or []
    score = result.get("score") or {}

    phen_fp = [
        {
            "tag": p.get("tag"),
            "syllable": p.get("syllable"),
            "syllableIndex": (p.get("position") or {}).get("syllableIndex"),
            "part": (p.get("position") or {}).get("part"),
        }
        for p in phenomena
    ]
    return {
        "phenomena": phen_fp,
        "stepCount": len(steps),
        "score": {k: score.get(k) for k in SCORE_KEYS if k in score},
        "wordingSource": [s.get("wordingSource") for s in steps],
    }


@dataclass
class ConsistencyReport:
    ok: bool
    classes: str = ""
    violations: list[str] = field(default_factory=list)
    rewrites: list[str] = field(default_factory=list)
    rewritten_fields: int = 0
    total_text_fields: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "classes": self.classes,
            "violations": self.violations,
            "rewrites": self.rewrites,
            "rewrittenFields": self.rewritten_fields,
            "totalTextFields": self.total_text_fields,
        }


def check_consistency(rule_result: dict[str, Any], llm_result: dict[str, Any],
                      *, expect_source_change: bool = True) -> ConsistencyReport:
    """比对"规则话术结果"与"大模型话术结果"。

    `expect_source_change=True` 时要求 wordingSource 真的变了（证明这次确实换了话术来源）；
    若 LLM 不可用而回落规则模板，传 False。
    """
    rep = ConsistencyReport(ok=True)
    left = conclusion_fingerprint(rule_result)
    right = conclusion_fingerprint(llm_result)

    # --- 1. 现象集合（tag / 位置 / 音节）必须逐条一致 ---
    lp, rp = left["phenomena"], right["phenomena"]
    if len(lp) != len(rp):
        rep.violations.append(f"现象条数变化：规则 {len(lp)} 条 / 大模型 {len(rp)} 条")
    for i, (a, b) in enumerate(zip(lp, rp)):
        if a != b:
            diff = {k: (a[k], b[k]) for k in a if a[k] != b.get(k)}
            rep.violations.append(f"第 {i + 1} 条现象的结论字段被改动：{diff}")

    # --- 2. 四步条数与骨架 ---
    rule_steps = rule_result.get("fourSteps") or []
    llm_steps = llm_result.get("fourSteps") or []
    if left["stepCount"] != right["stepCount"]:
        rep.violations.append(f"四步条数变化：规则 {left['stepCount']} 条 / 大模型 {right['stepCount']} 条")
    for i, step in enumerate(llm_steps):
        missing = [k for k in FOUR_STEP_KEYS if k not in step]
        empty = [k for k in FOUR_STEP_KEYS if k in step and not str(step.get(k) or "").strip()]
        if missing:
            rep.violations.append(f"第 {i + 1} 条四步缺字段：{missing}")
        if empty:
            rep.violations.append(f"第 {i + 1} 条四步有空字段：{empty}")

    # --- 3. 分数必须完全一致 ---
    if left["score"] != right["score"]:
        diff = {k: (left["score"].get(k), right["score"].get(k))
                for k in set(left["score"]) | set(right["score"])
                if left["score"].get(k) != right["score"].get(k)}
        rep.violations.append(f"分数被改动：{diff}")

    # --- 4. 话术来源 ---
    if expect_source_change:
        rule_src = set(left["wordingSource"])
        llm_src = set(right["wordingSource"])
        if rule_src == {RULE_SOURCE} and llm_src == {RULE_SOURCE}:
            rep.violations.append("wordingSource 未变化：仍是规则模板，说明这次没有真的换成大模型话术")

    # --- 5. 文字改写统计（不算违规，只记录）---
    for i, (a, b) in enumerate(zip(rule_steps, llm_steps)):
        for key in REWRITABLE:
            if key not in a or key not in b:
                continue
            rep.total_text_fields += 1
            if (a.get(key) or "") != (b.get(key) or ""):
                rep.rewritten_fields += 1
                rep.rewrites.append(f"第 {i + 1} 条 {key} 已改写")
    for i, (a, b) in enumerate(zip(rule_result.get("phenomena") or [], llm_result.get("phenomena") or [])):
        if (a.get("description") or "") != (b.get("description") or ""):
            rep.total_text_fields += 1
            rep.rewritten_fields += 1
            rep.rewrites.append(f"第 {i + 1} 条现象描述已改写")
        else:
            rep.total_text_fields += 1

    rep.ok = not rep.violations
    return rep


# --- 供人审位使用：把一条话术替换掉，但仍保持结论不变 ---------------------------
def apply_manual_rewrite(result: dict[str, Any], index: int, field_name: str,
                         new_text: str) -> dict[str, Any]:
    """模拟「现场人工审核改写一条」：只替换文字，结论字段一动不动。

    返回新对象（不修改入参），便于在演示里对比改写前后的结论指纹。
    """
    if field_name not in REWRITABLE:
        raise ValueError(f"只允许改写话术字段，收到 {field_name!r}")
    import copy

    out = copy.deepcopy(result)
    steps = out.get("fourSteps") or []
    if not (0 <= index < len(steps)):
        raise IndexError(f"四步下标越界：{index} / 共 {len(steps)} 条")
    steps[index][field_name] = new_text
    steps[index]["wordingSource"] = "manual_review"
    return out
