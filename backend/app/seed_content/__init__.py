# -*- coding: utf-8 -*-
"""分区关卡内容包：作者化文案按学习区分模块存放，由 content_seed_data 合并
覆盖种子骨架的占位字段（tags/practice/professional/quizzes）。

各模块只导出 LEVEL_TEXT: dict[level_id, dict]；本包负责汇总、查重与结构校验
（缺键、题目 id 不匹配、词干格式非法等直接抛错，不做静默兜底）。
"""
from __future__ import annotations

import re

# 分区模块与各自的关卡 id 集合（六区学习路径；模块名与区间一一对应，新增关卡先扩表）
_ZONE_MODULES: dict[str, set[str]] = {
    "zone_tone": {"L30", "L31", "L32", "L33", "L89", "L90", "L91"},
    "zone_vowel": {"L01", "L02", "L03", "L04", "L05", "L06", "L50", "L92", "L93"},
    "zone_initial": {f"L{n:02d}" for n in range(7, 30)} | {"L94", "L95"},
    "zone_final": ({f"L{n}" for n in range(34, 40)} | {f"L{n}" for n in range(42, 50)}
                   | {f"L{n}" for n in range(51, 54)} | {f"L{n}" for n in range(96, 109)}),
    "zone_syllable_a": {f"L{n}" for n in range(54, 71)},
    "zone_syllable_b": {f"L{n}" for n in range(71, 89)} | {"L109", "L110", "L111"},
}

_STIMULUS_STEM = re.compile(r"[a-zv]+[1-4]", re.IGNORECASE)
_TEXT_KEYS = ("tags", "practice", "professional", "quizzes")


def _validate(level_id: str, text: dict) -> None:
    missing = [k for k in _TEXT_KEYS if k not in text]
    if missing:
        raise ValueError(f"{level_id} 内容缺键：{missing}")
    extra = [k for k in text if k not in _TEXT_KEYS]
    if extra:
        raise ValueError(f"{level_id} 内容含未知键：{extra}")
    practice = text["practice"]
    if (not isinstance(practice, list) or len(practice) != 3
            or not all(isinstance(p, str) and p.strip() for p in practice)):
        raise ValueError(f"{level_id} practice 须为 3 条非空字符串")
    if not isinstance(text["professional"], dict) or not text["professional"].get("description"):
        raise ValueError(f"{level_id} professional.description 缺失")
    quizzes = text["quizzes"]
    if not isinstance(quizzes, list) or not quizzes:
        raise ValueError(f"{level_id} quizzes 不能为空")
    for n, quiz in enumerate(quizzes, start=1):
        quiz_id = quiz.get("id")
        if quiz_id != f"{level_id}-Q{n}":
            raise ValueError(f"{level_id} 第 {n} 题题目 id 应为 {level_id}-Q{n}，实际 {quiz_id!r}")
        options = quiz.get("options") or []
        if not (2 <= len(options) <= 4):
            raise ValueError(f"{quiz_id} 选项数须为 2-4")
        answer = quiz.get("answerIndex")
        if not isinstance(answer, int) or not (0 <= answer < len(options)):
            raise ValueError(f"{quiz_id} answerIndex 越界：{answer!r}")
        stem = quiz.get("stimulusStem") or ""
        if not _STIMULUS_STEM.fullmatch(stem):
            raise ValueError(f"{quiz_id} stimulusStem 非法（应为 音节+调号1-4）：{stem!r}")
        for key in ("prompt", "stimulusText", "explanation"):
            if not quiz.get(key):
                raise ValueError(f"{quiz_id} 缺 {key}")


def _load() -> dict[str, dict]:
    import importlib

    merged: dict[str, dict] = {}
    for module_name, expected_ids in _ZONE_MODULES.items():
        module = importlib.import_module(f"app.seed_content.{module_name}")
        text_by_level: dict[str, dict] = module.LEVEL_TEXT
        unexpected = set(text_by_level) - expected_ids
        if unexpected:
            raise ValueError(f"{module_name} 含越界关卡：{sorted(unexpected)}")
        absent = expected_ids - set(text_by_level)
        if absent:
            raise ValueError(f"{module_name} 缺少关卡内容：{sorted(absent)}")
        for level_id, text in text_by_level.items():
            if level_id in merged:
                raise ValueError(f"关卡内容重复定义：{level_id}")
            _validate(level_id, text)
            merged[level_id] = text
    return merged


TEXT_BY_LEVEL: dict[str, dict] = _load()
