"""AC01 三类检测结果样例：用**真实的四步模板 tag**构造，文字用可读样例。

为什么不用生产模板的原文
------------------------
`backend/app/content_seed_data.py` 里 235 条四步模板目前**全是占位文本**
（"占位现象。/占位原因。/占位提示。/占位短练习。"），拿占位文本做"改写前后对比"没有意义。
所以这里用同一套 tag、换成可读样例文字；生产模板仍为占位的这一事实由
`tests/test_ac01_consistency.py::TestProductionTemplateGap` 单独锁定并写进报告。

三类结果的划分
--------------
按验收口径「3 类结果全通过」，取评分链路真实存在的三种形态：
  1. `all_pass`        全部部位通过 → 无现象、四步为空
  2. `single_part`     单一部位不合格（声调没到位）→ 1 条现象
  3. `multi_plus_miss` 多部位不合格 + 漏读 → ≥2 条现象
如果 Z0/J 的验收口径与此不同，替换本文件即可，判定逻辑不变。
"""

from __future__ import annotations

import copy

# 与 content_seed_data.GLOBAL_FOUR_STEP_FALLBACKS 的 tag 集合一致（13 个）
TEMPLATES: list[dict] = [
    {"tag": "low_overall_score", "phenomenon": "整体分数偏低", "possibleCause": "发音位置偏后",
     "cue": "把声音往前送到硬腭前部再发", "practice": "慢速跟读示范音 3 遍"},
    {"tag": "initial_error", "phenomenon": "声母没读准", "possibleCause": "成阻位置或送气方式不对",
     "cue": "先摆好口型再出声，注意送气", "practice": "对着镜子练 5 次成阻"},
    {"tag": "final_error", "phenomenon": "韵母口型不到位", "possibleCause": "开口度不足或舌位偏",
     "cue": "把口腔打开到位，保持到音节结束", "practice": "拖长韵母练 3 遍"},
    {"tag": "tone_error", "phenomenon": "声调走向不对", "possibleCause": "调域起点偏高或没有到位",
     "cue": "先定住起点音高再走调型", "practice": "用哼鸣走一遍调型再带词"},
    {"tag": "missing_syllable", "phenomenon": "有音节漏读", "possibleCause": "语速过快或换气被打断",
     "cue": "按提示词一个一个读完，不要抢拍", "practice": "放慢一半速度读两遍"},
    {"tag": "extra_syllable", "phenomenon": "有多读或回读", "possibleCause": "中途停顿后重复",
     "cue": "一次读完，不要回读", "practice": "按提示词稳定读完 2 遍"},
    {"tag": "tone_shape_flat", "phenomenon": "调型偏平", "possibleCause": "调域压缩，起伏不够",
     "cue": "把高低起伏拉开", "practice": "夸张幅度读 3 遍再收回到自然"},
    {"tag": "tone_start_high", "phenomenon": "起点偏高", "possibleCause": "起音没压住",
     "cue": "先降到合适起点再走", "practice": "先发低平音定住起点"},
    {"tag": "tone_start_low", "phenomenon": "起点偏低", "possibleCause": "起音太松",
     "cue": "起音略提一点", "practice": "先发高平音定住起点"},
    {"tag": "tone_rise_insufficient", "phenomenon": "上升幅度不够", "possibleCause": "升调没有走满",
     "cue": "结尾要明显抬上去", "practice": "单独练升调 5 次"},
    {"tag": "tone_fall_insufficient", "phenomenon": "下降幅度不够", "possibleCause": "降调没有落到底",
     "cue": "结尾要彻底放下来", "practice": "单独练降调 5 次"},
    {"tag": "tone_end_unstable", "phenomenon": "结尾不稳", "possibleCause": "收尾气息断开",
     "cue": "收尾保持气息不断", "practice": "拖住尾音 2 秒"},
    {"tag": "formant_deviation", "phenomenon": "元音空间偏离参考", "possibleCause": "舌位前后或高低偏",
     "cue": "按参考元音位置的图调整舌位", "practice": "对照元音空间图练 3 组"},
]

# 三类结果：现象（tag/位置/音节）与分数
CLASSES: dict[str, dict] = {
    "all_pass": {
        "label": "① 全部通过",
        "phenomena": [],
        "score": {"overall": 96.0, "initial": 100.0, "final": 95.0, "tone": 93.0},
    },
    "single_part": {
        "label": "② 单一部位不合格（声调）",
        "phenomena": [
            {"tag": "tone_error", "syllable": "妈",
             "position": {"syllableIndex": 0, "part": "tone"},
             "description": "「妈」的声调走向不对"},
        ],
        "score": {"overall": 62.0, "initial": 100.0, "final": 92.0, "tone": 30.0},
    },
    "multi_plus_miss": {
        "label": "③ 多部位不合格 + 漏读",
        "phenomena": [
            {"tag": "missing_syllable", "syllable": None,
             "position": {"syllableIndex": None, "part": "overall"},
             "description": "有漏读：妈"},
            {"tag": "initial_error", "syllable": "妈",
             "position": {"syllableIndex": 0, "part": "initial"},
             "description": "「妈」的声母（m）没有读准"},
        ],
        "score": {"overall": 41.0, "initial": 25.0, "final": 88.0, "tone": 40.0},
    },
}


def template_of(tag: str) -> dict:
    for t in TEMPLATES:
        if t["tag"] == tag:
            return t
    raise KeyError(f"样例模板里没有 tag={tag!r}")


def build_rule_result(class_key: str, *, wording_source: str = "rule_template") -> dict:
    """按真实 rules.build_phenomena_and_four_steps 的输出形状拼出"规则话术结果"。"""
    spec = CLASSES[class_key]
    # 必须深拷贝：position 是嵌套 dict，浅拷贝会让 CLASSES 与返回值共享同一对象，
    # 于是"改大模型侧"会连"规则侧"一起改，一致性就检不出差异了。
    phenomena = [copy.deepcopy(p) for p in spec["phenomena"]]
    steps = []
    for p in phenomena:
        tpl = template_of(p["tag"])
        steps.append({
            "phenomenon": tpl["phenomenon"],
            "possibleCause": tpl["possibleCause"],
            "cue": tpl["cue"],
            "practice": tpl["practice"],
            "wordingSource": wording_source,
        })
    return {
        "phenomena": phenomena,
        "fourSteps": steps,
        "score": dict(spec["score"]),
    }


# 模拟大模型改写：同样结论，换一套说法（这里用可预期的方式改，便于断言）
REWRITE_MAP = {
    "phenomenon": lambda s: f"（改写）{s}",
    "possibleCause": lambda s: f"（改写）简单说就是：{s}",
    "cue": lambda s: f"（改写）试试这样做：{s}",
    "practice": lambda s: f"（改写）现在练：{s}",
}


def build_llm_result(class_key: str, *, rewrite_fields: tuple[str, ...] = ("phenomenon", "possibleCause", "cue")) -> dict:
    """同结论、改写若干话术字段 —— 这就是一组合格的"大模型话术"。"""
    result = build_rule_result(class_key, wording_source="llm")
    for step in result["fourSteps"]:
        for key in rewrite_fields:
            step[key] = REWRITE_MAP[key](step[key])
    for p in result["phenomena"]:
        p["description"] = f"（改写）{p['description']}"
    return result
