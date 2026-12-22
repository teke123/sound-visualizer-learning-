"""读取 Z0 的 AC01 评测集（评测集_v3.jsonl），并按「3 类检测结果」分类。

数据来源
--------
Z0 林愉钧 第 14 周交付：`评测集_v3.jsonl`，共 **20 条**用例，每条含：

    testCaseId / scene / taskClass
    diagnosticContext: { sampleId, taskClass, targetSyllable, verdict{initial,final,tone},
                         phenomena{description,errorType,errorDetail},
                         acoustic{f0Mean,f0Range,durationSec},
                         speakerBackground{dialect,nativeLanguage,ageGroup} }

「3 类检测结果」的权威口径来自 Z0 的《话术 API v1 测试与 badcase 记录》第 1 节：

    全 pass / 有 fail / 有 unknown

（我此前在 Week13 自己划的 all_pass / single_part / multi_plus_miss 是猜测版，现已替换为真实口径。）
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "评测集_v3.jsonl"

# Z0 文档定义的 3 类检测结果
CLASS_ALL_PASS = "全 pass"
CLASS_HAS_FAIL = "有 fail"
CLASS_HAS_UNKNOWN = "有 unknown"
THREE_CLASSES = (CLASS_ALL_PASS, CLASS_HAS_FAIL, CLASS_HAS_UNKNOWN)

VERDICTS = ("pass", "fail", "unknown")
PARTS = ("initial", "final", "tone")


def load_cases(path: Path | None = None) -> list[dict]:
    p = path or DATA
    rows = []
    for lineno, line in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
        s = line.strip()
        if not s:
            continue
        try:
            rows.append(json.loads(s))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{p.name} 第 {lineno} 行不是合法 JSON：{exc}") from exc
    return rows


def verdict_of(case: dict) -> dict[str, str]:
    return (case.get("diagnosticContext") or {}).get("verdict") or {}


def classify(case: dict) -> str:
    """按 Z0 口径把一条用例归入 3 类之一（unknown 优先于 fail）。"""
    vals = [verdict_of(case).get(p) for p in PARTS]
    if "unknown" in vals:
        return CLASS_HAS_UNKNOWN
    if "fail" in vals:
        return CLASS_HAS_FAIL
    return CLASS_ALL_PASS


def class_distribution(cases: list[dict] | None = None) -> dict[str, int]:
    cases = cases if cases is not None else load_cases()
    c = Counter(classify(x) for x in cases)
    return {k: c.get(k, 0) for k in THREE_CLASSES}


def cases_by_class(cls: str, cases: list[dict] | None = None) -> list[dict]:
    cases = cases if cases is not None else load_cases()
    return [x for x in cases if classify(x) == cls]


def rule_result(case: dict) -> dict:
    """把评测集里的 diagnosticContext 转成「规则侧结果」形状（结论字段的唯一来源）。

    AC01 的判据是「结论字段不变」，所以规则侧结论 = 该用例的 verdict + phenomena 描述。
    """
    ctx = case.get("diagnosticContext") or {}
    phen = ctx.get("phenomena") or {}
    return {
        "verdict": {p: verdict_of(case).get(p) for p in PARTS},
        "phenomena": {
            "description": phen.get("description"),
            "errorType": phen.get("errorType"),
            "errorDetail": phen.get("errorDetail"),
        },
        "speech": {
            "phenomenon": phen.get("description") or "",
            "possibleCause": phen.get("errorDetail") or "",
            "cue": "",
            "practice": "",
        },
    }
