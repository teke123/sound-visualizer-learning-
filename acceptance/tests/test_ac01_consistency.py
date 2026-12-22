"""AC01 话术一致性：三类结果 × 合格改写 / 各类违规。

验收口径（第 13–16 周分工表 C-1 第 13 周 H ①）：
    交付物：用例 + 报告；验收标准：**3 类结果全通过**；依赖 Z0。

Z0 的 /api/llm/chat 尚未接通，所以本套件先固化**判据**：拿"规则话术结果"作为基线，
用"同结论、换写法"的结果模拟大模型输出，验证：
  1. 合格改写 → 判为一致（结论不许动）
  2. 任何动结论字段的改动 → 必须被判不一致
接口一到位，把 `build_llm_result` 换成真实响应即可，判据不用改。
"""

import re

import pytest

from ac01.consistency import (
    RULE_SOURCE,
    apply_manual_rewrite,
    check_consistency,
    conclusion_fingerprint,
)
from ac01.fixtures import CLASSES, build_llm_result, build_rule_result

CLASS_KEYS = list(CLASSES)


# ===========================================================================
# 一、三类结果 × 合格改写 → 一致
# ===========================================================================
class TestThreeClassesPass:

    @pytest.mark.parametrize("cls", CLASS_KEYS)
    def test_three_classes_are_defined(self, cls):
        assert cls in ("all_pass", "single_part", "multi_plus_miss")

    @pytest.mark.parametrize("cls", CLASS_KEYS)
    def test_phenomena_count_matches_class(self, cls):
        result = build_rule_result(cls)
        expected = {"all_pass": 0, "single_part": 1, "multi_plus_miss": 2}[cls]
        assert len(result["phenomena"]) == expected
        assert len(result["fourSteps"]) == expected, "四步必须与现象一一对应"

    @pytest.mark.parametrize("cls", CLASS_KEYS)
    def test_rewritten_wording_stays_consistent(self, cls):
        rule = build_rule_result(cls)
        rep = check_consistency(rule, build_llm_result(cls))
        assert rep.ok, rep.violations
        if rule["fourSteps"]:
            assert rep.rewritten_fields > 0, "应当真的改写过文字，否则这条用例没有验证意义"
        else:
            assert rep.rewritten_fields == 0, "全部通过的结果没有四步，不该有改写"

    @pytest.mark.parametrize("cls", CLASS_KEYS)
    def test_manual_rewrite_one_line_keeps_conclusion(self, cls):
        """演示口径：现场人工审核改写一条，结论字段前后不变。"""
        rule = build_rule_result(cls)
        if not rule["fourSteps"]:
            pytest.skip("该结果无四步（全部通过），没有可改写的行")
        rewritten = apply_manual_rewrite(rule, 0, "cue", "人工改写后的提示语")
        rep = check_consistency(rule, rewritten, expect_source_change=False)
        assert rep.ok, rep.violations
        assert conclusion_fingerprint(rule)["phenomena"] == conclusion_fingerprint(rewritten)["phenomena"]
        assert rewritten["fourSteps"][0]["wordingSource"] == "manual_review"

    @pytest.mark.parametrize("cls", CLASS_KEYS)
    def test_score_is_identical(self, cls):
        a = conclusion_fingerprint(build_rule_result(cls))["score"]
        b = conclusion_fingerprint(build_llm_result(cls))["score"]
        assert a == b and a, "分数必须完全一致且非空"


# ===========================================================================
# 二、动结论字段 → 必须判不一致（负例）
# ===========================================================================
class TestViolations:
    """每一条都是"大模型把结论改了"，必须被挡住。"""

    def test_changed_tag_is_rejected(self):
        rule = build_rule_result("single_part")
        bad = build_llm_result("single_part")
        bad["phenomena"][0]["tag"] = "final_error"
        rep = check_consistency(rule, bad)
        assert not rep.ok and any("结论字段被改动" in v for v in rep.violations)

    def test_changed_position_part_is_rejected(self):
        rule = build_rule_result("single_part")
        bad = build_llm_result("single_part")
        bad["phenomena"][0]["position"]["part"] = "initial"
        rep = check_consistency(rule, bad)
        assert not rep.ok

    def test_changed_syllable_index_is_rejected(self):
        rule = build_rule_result("single_part")
        bad = build_llm_result("single_part")
        bad["phenomena"][0]["position"]["syllableIndex"] = 3
        rep = check_consistency(rule, bad)
        assert not rep.ok

    def test_dropped_phenomenon_is_rejected(self):
        rule = build_rule_result("multi_plus_miss")
        bad = build_llm_result("multi_plus_miss")
        bad["phenomena"].pop()
        bad["fourSteps"].pop()
        rep = check_consistency(rule, bad)
        assert not rep.ok
        assert any("现象条数变化" in v for v in rep.violations)

    def test_added_phenomenon_is_rejected(self):
        rule = build_rule_result("single_part")
        bad = build_llm_result("single_part")
        bad["phenomena"].append({"tag": "final_error", "syllable": "妈",
                                 "position": {"syllableIndex": 0, "part": "final"},
                                 "description": "多出来的一条"})
        rep = check_consistency(rule, bad)
        assert not rep.ok

    def test_changed_score_is_rejected(self):
        rule = build_rule_result("single_part")
        bad = build_llm_result("single_part")
        bad["score"]["overall"] = 88.0
        rep = check_consistency(rule, bad)
        assert not rep.ok
        assert any("分数被改动" in v for v in rep.violations)

    def test_missing_four_step_field_is_rejected(self):
        rule = build_rule_result("single_part")
        bad = build_llm_result("single_part")
        del bad["fourSteps"][0]["cue"]
        rep = check_consistency(rule, bad)
        assert not rep.ok
        assert any("缺字段" in v for v in rep.violations)

    def test_empty_four_step_field_is_rejected(self):
        rule = build_rule_result("single_part")
        bad = build_llm_result("single_part")
        bad["fourSteps"][0]["practice"] = "   "
        rep = check_consistency(rule, bad)
        assert not rep.ok
        assert any("空字段" in v for v in rep.violations)

    def test_unchanged_wording_source_is_rejected(self):
        """若"大模型话术"的 wordingSource 仍是规则模板，说明其实没换来源。"""
        rule = build_rule_result("single_part")
        fake = build_rule_result("single_part")  # 同样标记为 rule_template
        rep = check_consistency(rule, fake)
        assert not rep.ok
        assert any("wordingSource 未变化" in v for v in rep.violations)

    def test_manual_rewrite_rejects_conclusion_fields(self):
        rule = build_rule_result("single_part")
        for bad_field in ("tag", "score", "description"):
            if bad_field == "description":
                # description 属于可改写的现象描述
                continue
            with pytest.raises(ValueError):
                apply_manual_rewrite(rule, 0, bad_field, "x")

    def test_manual_rewrite_out_of_range(self):
        rule = build_rule_result("single_part")
        with pytest.raises(IndexError):
            apply_manual_rewrite(rule, 5, "cue", "x")


# ===========================================================================
# 三、生产模板现状（AC01 的内容阻塞）
# ===========================================================================
class TestProductionTemplateGap:
    """第 16 周起：四步模板已在运行期被真实文案替换（内容组填完），不再有占位。

    源文件里仍写着占位模板，但 content_seed_data.py 末尾会把它们统一替换成
    `_FOUR_STEP_TEMPLATES[tag].format(sound=目标音)` —— 所以断言要查**导入后的 LEVELS**。
    """

    def test_raw_file_still_uses_placeholder_before_substitution(self, seed_data_text):
        """源文件仍是占位（运行期替换），锁定这个机制。"""
        assert '"占位现象。"' in seed_data_text

    def test_processed_templates_have_no_placeholder(self, seed_levels):
        total = placeholder = 0
        for item in seed_levels:
            for tpl in ((item.get("detection") or {}).get("fourStepTemplates") or []):
                total += 1
                if tpl.get("phenomenon") == "占位现象。":
                    placeholder += 1
        assert total == 896, f"导入后四步模板条数变化：{total}"
        assert placeholder == 0, f"仍有 {placeholder} 条占位模板"

    def test_processed_template_text_is_readable(self, seed_levels):
        sample = ((seed_levels[0].get("detection") or {}).get("fourStepTemplates") or [{}])[0]
        assert sample.get("phenomenon") and sample.get("phenomenon") != "占位现象。"
        assert sample.get("possibleCause") and sample.get("cue") and sample.get("practice")

    def test_global_fallback_tags_are_13(self, seed_data_text):
        block = re.search(r"(?s)GLOBAL_FOUR_STEP_FALLBACKS = \[(.*?)\n\]", seed_data_text)
        assert block, "找不到全局兜底模板定义"
        tags = re.findall(r'"tag":\s*"([a-z_]+)"', block.group(1))
        assert len(tags) == 13, f"兜底 tag 数变化：{len(tags)}"
        assert "tone_error" in tags and "missing_syllable" in tags

    def test_rule_source_marker_is_rule_template(self, repo_root):
        """规则话术的来源标记必须与 rules.py 里的值一致，否则判据会失效。"""
        rules = (repo_root / "backend" / "app" / "scoring" / "rules.py").read_text(encoding="utf-8")
        assert f'"wordingSource": "{RULE_SOURCE}"' in rules
