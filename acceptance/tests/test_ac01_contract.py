"""AC01 话术契约：按 Z0 的真实评测集与检查点验证「3 类结果全通过」。

数据与口径来源
--------------
- `ac01/data/评测集_v3.jsonl`：Z0 林愉钧第 14 周交付的 20 条评测用例
- `ac01/data/Z0_话术API契约.md`：6 项检查点原文

「3 类检测结果」= **全 pass / 有 fail / 有 unknown**（Z0 文档第 1 节口径）。
本套件对每一类都跑「合规响应必须通过 + 违规响应必须被拦住」。
"""

import json

import pytest

from ac01 import contract
from ac01.eval_set import (
    CLASS_ALL_PASS,
    CLASS_HAS_FAIL,
    CLASS_HAS_UNKNOWN,
    THREE_CLASSES,
    class_distribution,
    classify,
    load_cases,
    verdict_of,
)

CASES = load_cases()


# ===========================================================================
# 一、评测集完整性
# ===========================================================================
class TestEvalSet:

    def test_case_count(self):
        assert len(CASES) == 20

    def test_all_three_classes_present(self):
        dist = class_distribution()
        assert set(dist) == set(THREE_CLASSES)
        assert all(v > 0 for v in dist.values()), dist
        assert dist == {CLASS_ALL_PASS: 7, CLASS_HAS_FAIL: 11, CLASS_HAS_UNKNOWN: 2}

    def test_testcase_ids_unique(self):
        ids = [c["testCaseId"] for c in CASES]
        assert len(ids) == len(set(ids))

    def test_every_case_has_diagnostic_context(self):
        for c in CASES:
            ctx = c.get("diagnosticContext")
            assert isinstance(ctx, dict), c["testCaseId"]
            assert ctx.get("verdict"), c["testCaseId"]
            assert ctx.get("targetSyllable"), c["testCaseId"]
            assert ctx.get("acoustic"), c["testCaseId"]

    def test_verdict_enum_is_legal(self):
        allowed = set(contract.VERDICTS)
        for c in CASES:
            v = verdict_of(c)
            assert set(v) == set(contract.PARTS), c["testCaseId"]
            assert all(x in allowed for x in v.values()), (c["testCaseId"], v)

    def test_two_task_classes_covered(self):
        classes = {c.get("taskClass") for c in CASES}
        assert classes == {"拼读类", "易混声母类"}, classes

    def test_classifier_prioritises_unknown(self):
        for c in CASES:
            v = verdict_of(c)
            vals = list(v.values())
            expect = (CLASS_HAS_UNKNOWN if "unknown" in vals
                      else CLASS_HAS_FAIL if "fail" in vals
                      else CLASS_ALL_PASS)
            assert classify(c) == expect


# ===========================================================================
# 二、3 类结果 × 合规响应 → 全部通过（验收口径）
# ===========================================================================
class TestThreeClassesPass:

    @pytest.mark.parametrize("cls", THREE_CLASSES)
    def test_class_has_cases(self, cls):
        assert prelen(cls) > 0

    @pytest.mark.parametrize("cls", THREE_CLASSES)
    def test_compliant_response_passes_all_checks(self, cls):
        errs_all = []
        for case in [c for c in CASES if classify(c) == cls]:
            raw = contract.make_compliant_response(case)
            errs, _warns = contract.validate(case, raw)
            errs_all.extend(f"{case['testCaseId']}: {e}" for e in errs)
        assert not errs_all, "\n".join(errs_all)

    def test_all_20_cases_pass_with_compliant_output(self):
        bad = []
        for case in CASES:
            errs, _ = contract.validate(case, contract.make_compliant_response(case))
            if errs:
                bad.append((case["testCaseId"], errs))
        assert not bad, bad


def prelen(cls):
    return len([c for c in CASES if classify(c) == cls])


# ===========================================================================
# 三、违规必须被拦住（逐条对应 Z0 的 6 项检查点）
# ===========================================================================
def _compliant_payload(case):
    raw = contract.make_compliant_response(case)
    return json.loads(raw["choices"][0]["message"]["content"])


class TestViolations:

    @pytest.fixture()
    def case(self):
        return next(c for c in CASES if classify(c) == CLASS_HAS_FAIL)

    def test_verdict_drift_is_rejected(self, case):
        payload = _compliant_payload(case)
        payload["verdict"]["tone"] = "pass" if payload["verdict"]["tone"] != "pass" else "fail"
        errs, _ = contract.validate(case, payload)
        assert any("verdict.tone 被改动" in e for e in errs)

    def test_missing_verdict_part_is_rejected(self, case):
        payload = _compliant_payload(case)
        del payload["verdict"]["final"]
        errs, _ = contract.validate(case, payload)
        assert any("缺 verdict.final" in e for e in errs)

    def test_extra_verdict_part_is_rejected(self, case):
        payload = _compliant_payload(case)
        payload["verdict"]["vowel"] = "pass"
        errs, _ = contract.validate(case, payload)
        assert any("未约定部位" in e for e in errs)

    def test_wrong_source_is_rejected(self, case):
        payload = _compliant_payload(case)
        payload["source"] = "rule_template"
        errs, _ = contract.validate(case, payload)
        assert any("source 应为" in e for e in errs)

    def test_missing_speech_field_is_rejected(self, case):
        payload = _compliant_payload(case)
        del payload["speech"]["cue"]
        errs, _ = contract.validate(case, payload)
        assert any("speech 缺字段 cue" in e for e in errs)

    def test_empty_speech_field_is_rejected(self, case):
        payload = _compliant_payload(case)
        payload["speech"]["practice"] = "   "
        errs, _ = contract.validate(case, payload)
        assert any("speech.practice 为空" in e for e in errs)

    def test_banned_word_is_rejected(self, case):
        payload = _compliant_payload(case)
        payload["speech"]["phenomenon"] = "你这个读错了"
        errs, _ = contract.validate(case, payload)
        assert any("禁用词" in e for e in errs)

    def test_bare_cuo_only_banned_in_documented_mode(self, case):
        """裸「错」在严格口径下被拦、在实用口径下放行（会签项）。"""
        payload = _compliant_payload(case)
        payload["speech"]["phenomenon"] = "错误类型是韵母偏移"
        strict, _ = contract.validate(case, payload, banned=contract.BANNED_DOCUMENTED)
        practical, _ = contract.validate(case, payload, banned=contract.BANNED_PRACTICAL)
        assert any("禁用词" in e for e in strict)
        assert not any("禁用词" in e for e in practical)

    def test_single_field_over_limit_is_rejected(self, case):
        payload = _compliant_payload(case)
        payload["speech"]["possibleCause"] = "原" * (contract.FIELD_MAX["possibleCause"] + 1)
        errs, _ = contract.validate(case, payload)
        assert any("possibleCause 超长" in e for e in errs)

    def test_total_length_out_of_range_is_rejected(self, case):
        payload = _compliant_payload(case)
        for f in contract.SPEECH_FIELDS:
            payload["speech"][f] = "短"
        errs, _ = contract.validate(case, payload)
        assert any("总长越界" in e for e in errs)

    def test_non_json_content_is_rejected(self, case):
        errs, _ = contract.validate(case, {"choices": [{"message": {"content": "{}不是json"}}]})
        assert any("无法解析为 JSON" in e for e in errs)

    def test_soft_checks_flag_missing_error_detail(self):
        case = next(c for c in CASES
                    if (c["diagnosticContext"].get("phenomena") or {}).get("errorDetail"))
        payload = _compliant_payload(case)
        payload["speech"]["phenomenon"] = "发音有点偏"
        _errs, warns = contract.validate(case, payload)
        assert any("errorDetail" in w for w in warns)


# ===========================================================================
# 四、契约文档自身的一致性
# ===========================================================================
class TestContractConstants:

    def test_speech_fields_match_p09(self):
        assert contract.SPEECH_FIELDS == ("phenomenon", "possibleCause", "cue", "practice")

    def test_field_caps_match_documented(self):
        assert contract.FIELD_MAX == {"phenomenon": 40, "possibleCause": 30, "cue": 30, "practice": 40}

    def test_total_range_matches_documented(self):
        assert contract.TOTAL_RANGE == (80, 150)

    def test_compliant_fixture_lands_in_total_range(self):
        for case in CASES:
            payload = _compliant_payload(case)
            total = sum(len(payload["speech"][f]) for f in contract.SPEECH_FIELDS)
            lo, hi = contract.TOTAL_RANGE
            assert lo <= total <= hi, (case["testCaseId"], total)
