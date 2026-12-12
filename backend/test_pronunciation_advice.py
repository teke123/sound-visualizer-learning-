import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from app.acoustics.pronunciation_figures import render as render_module
from app.detection import pronunciation_advice as advice
from app.llm import gemini
from app.llm.errors import LLMSchemaError
from app.scoring.provider import ProviderResult, SyllableEval


def provider(*codes):
    return ProviderResult("xfyun-ise-1.0", syllables=[
        SyllableEval(text=ch, detail={"phones": [
            {"part": "initial", "perrMsg": initial},
            {"part": "final", "perrMsg": final},
        ]})
        for ch, (initial, final) in zip("妈妈", codes)
    ])


DETECTION = {"evaluationText": "妈妈", "evaluationPinyin": "ma1|ma5"}


def plan(prov, detection=DETECTION, practice=(), **overrides):
    kwargs = {"phenomena": [], "score": {"overall": 60.0, "phone": None, "tone": None},
              "level_layer": "vowel", "target_sound": None, "dialect": None, "formants": None}
    kwargs.update(overrides)
    return advice.plan_request(prov, detection, list(practice), **kwargs)


def test_plan_uses_explicit_diagnostics_and_preserves_repeated_errors():
    assert plan(provider((0, 0), (0, 0))) is None
    broken = provider((None, 2), (1, 3))
    broken.syllables[1].detail["wordDpMessage"] = 128
    request = plan(broken, practice=("发音要领",))
    assert list(request.targets) == ["s0_tone"]
    assert request.context["syllables"][0]["passed"] == ["final"]
    assert request.context["syllables"][1]["passed"] == []
    mixed = plan(provider((0, 2), (0, 2)))
    assert list(mixed.targets) == ["s0_tone", "s1_tone"]
    zero = provider((1, 2))
    zero.syllables[0].text = "啊"
    zero.syllables[0].detail["phones"][0]["content"] = "_a"
    request = plan(zero, detection={"evaluationText": "啊", "evaluationPinyin": "a4"})
    assert list(request.targets) == ["s0_tone"]
    assert request.context["syllables"][0]["passed"] == ["final"]


def test_plan_context_carries_script_inputs():
    phenomena = [{"tag": "tone_error", "description": "声调走向不一致", "syllable": "妈"}]
    request = plan(provider((0, 2), (0, 2)), practice=("发音要领",), phenomena=phenomena,
                   score={"overall": 72.0, "phone": 80.0, "tone": 65.0},
                   level_layer="initial", target_sound="m", dialect="粤语")
    assert request.context["phenomena"] == [{**p, "deviation": None} for p in phenomena]
    assert request.context["score"]["overall"] == 72.0
    assert request.context["level"] == {"layer": "initial", "targetSound": "m"}
    assert request.context["dialectBackground"] == "粤语"


def test_plan_carries_formant_deviation_value():
    phenomena = [{"tag": "formant_deviation", "syllable": None,
                  "position": {"syllableIndex": None, "part": "final"},
                  "description": "元音的位置离标准参考区较远（舌位/开口度差别）",
                  "deviation": 2.1}]
    request = plan(provider((0, 2), (0, 2)), phenomena=phenomena)
    assert request.context["phenomena"] == [{"tag": "formant_deviation", "syllable": None,
                                             "description": "元音的位置离标准参考区较远（舌位/开口度差别）",
                                             "deviation": 2.1}]


def test_native_request_and_abstention_are_validated(monkeypatch, tmp_path):
    wav = tmp_path / "recording.wav"
    wav.write_bytes(b"RIFF sample")
    request = plan(provider((0, 2), (0, 2)), practice=("发音要领",))
    four_steps = [{"phenomenon": "p", "possibleCause": "c", "cue": "u", "practice": "r"}] * 4
    output = {
        "s0_tone": {"status": "explained", "analysis": "音高末尾开始下降。", "nextAction": "试着保持平稳。"},
        "s1_tone": {"status": "unable_to_assess", "reasonCode": "conflicting_evidence"},
        "script": {"steps": four_steps},
    }

    def reply():
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP",
            "content": {"parts": [{"text": json.dumps(output)}]}}]})

    post = Mock(side_effect=lambda *args, **kwargs: reply())
    monkeypatch.setattr(gemini.httpx, "post", post)

    def call():
        return gemini.generate_json(advice.SYSTEM_PROMPT, json.dumps(request.context), wav, b"PNG",
            schema=advice.response_schema(request.targets), base_url="https://api.inferera.com",
            model="gemini-4-hydrogen", api_key="test", timeout=4)

    assert call() == output
    post.assert_called_once()
    assert post.call_args.args[0].endswith("/gemini/v1beta/models/gemini-4-hydrogen:generateContent")
    payload = post.call_args.kwargs["json"]
    assert [p["inlineData"]["mimeType"] for p in payload["contents"][0]["parts"][1:]] == [
        "audio/wav", "image/png"]
    assert payload["generationConfig"]["responseJsonSchema"]["required"] == [
        "s0_tone", "s1_tone", "script"]
    output["s1_tone"]["analysis"] = "不应有分析"
    with pytest.raises(LLMSchemaError):
        call()
    output["s1_tone"]["analysis"] = "音高末尾开始下降。"
    output["script"]["steps"] = four_steps[:3]
    with pytest.raises(LLMSchemaError):
        call()


# ---------------- generate(): 韵母共振峰数值与参考区进 context ----------------

FORMANTS_OK = {"status": "ok", "space": "personal_z",
               "user": {"f1": -0.42, "f2": 1.1, "raw": {"f1Mean": 820.0, "f2Mean": 1310.0}},
               "referenceRegion": {"vowel": "a", "center": [0.21, -0.55],
                                   "points": [[0.2, -0.5], [0.9, -0.6]]},
               "deviation": 0.83, "note": None}


def fake_measured(*, vowel_ok=True, mid_z=(-0.42, 1.1), nasal_coda=None,
                  tone_ok=True, absolute_pitch=True):
    return SimpleNamespace(syllables=[{
        "consonant": {"vot_ms": 12.0, "release_s": 0.10, "voicing_onset_s": 0.22},
        "reliability": {"vot": True, "vowel": vowel_ok,
                        "tone_shape": tone_ok, "absolute_pitch": absolute_pitch},
        "final": {"label": "a"},
        "vowel": {"mid_hz": [820.0, 1310.0], "steady_hz": [840.0, 1290.0],
                  "mid_z": None if mid_z is None else list(mid_z),
                  "trajectory_length_hz": 150.0, "trajectory_angle_degree": 42.0},
        "nasal_coda": nasal_coda,
        "tone_target": 2,
        "tone": {"chao": "35", "start_degree": 2.4, "end_degree": 4.6,
                 "turning": {"kind": "min", "u": 0.5, "degree": 2.2},
                 "contour_degree": [round(2.0 + 0.1 * k, 2) for k in range(21)]},
        "timeline": {"creaky_intervals_s": []},
    }])


def final_request(formants, parts=("final",)):
    part = "final" if "final" in parts else "initial"
    target = {"index": 0, "text": "妈", "pinyin": "ma1", "part": part}
    return advice.AdviceRequest(
        context={"syllables": [], "practice": [], "phenomena": [], "score": None,
                 "level": {"layer": "vowel", "targetSound": "a"}, "dialectBackground": None},
        targets={f"s0_{part}": target},
        parts_by_index={0: set(parts)}, formants=formants)


def run_generate(monkeypatch, request, measured_obj):
    monkeypatch.setenv("LLM_PRONUNCIATION_BASE_URL", "https://gateway.test")
    monkeypatch.setenv("LLM_PRONUNCIATION_MODEL", "gemini-test")
    monkeypatch.setenv("LLM_PRONUNCIATION_API_KEY", "test")
    output = {key: {"status": "explained", "analysis": "开口度偏大。", "nextAction": "收小开口。"}
              for key in request.targets}
    output["script"] = {"steps": [{"phenomenon": "p", "possibleCause": "c",
                                   "cue": "u", "practice": "r"}] * 4}
    send = Mock(return_value=output)
    monkeypatch.setattr(advice, "generate_json", send)
    draw = Mock(return_value=b"PNG")
    monkeypatch.setattr(render_module, "render_advice", draw)
    items, steps = advice.generate(request, Path("recording.wav"), measured_obj)
    return items, steps, json.loads(send.call_args.args[1]), draw


# ---------------- generate(): 声调五度特征与标准示范差值进 context ----------------

CONTOUR = [round(2.0 + 0.1 * k, 2) for k in range(21)]           # 用户 21 点五度序列
REF_CONTOUR = [{"degree": round(d + 0.5, 2)} for d in CONTOUR]   # 示范整体高 0.5 度
CURVE_OK = {"status": "ok", "segments": [
    {"syllable": "妈", "toneValue": 2, "user": {},
     "reference": {"chao": "35", "quality": {"canDiagnose": True},
                   "comparisonPoints": REF_CONTOUR,
                   "featurePoints": {"start": {"degree": 2.3}, "end": {"degree": 4.8}}}}]}


def tone_request(curve):
    target = {"index": 0, "text": "妈", "pinyin": "ma2", "part": "tone"}
    return advice.AdviceRequest(
        context={"syllables": [], "practice": [], "phenomena": [], "score": None,
                 "level": {"layer": "tone", "targetSound": None}, "dialectBackground": None},
        targets={"s0_tone": target}, parts_by_index={0: {"tone"}},
        formants=None, curve=curve)


def test_plan_carries_curve_for_tone_evidence():
    curve = {"status": "ok", "segments": []}
    assert plan(provider((0, 2), (0, 2)), curve=curve).curve is curve
    assert plan(provider((0, 2), (0, 2))).curve is None


def test_generate_tone_entry_carries_degree_features_and_reference(monkeypatch):
    _, _, context, _ = run_generate(monkeypatch, tone_request(CURVE_OK), fake_measured())
    entry = context["automaticMeasurements"][0]
    assert entry == {"syllableIndex": 0, "toneTarget": 2, "chao": "35",
                     "startDegree": 2.4, "endDegree": 4.6,
                     "turning": {"kind": "min", "degree": 2.2}, "spanDegree": 2.0,
                     "reference": {"chao": "35", "meanDegreeDiff": -0.5,
                                   "meanAbsDegreeDiff": 0.5,
                                   "startDegreeDiff": 0.1, "endDegreeDiff": -0.2}}


def test_generate_tone_carries_creaky_intervals(monkeypatch):
    obj = fake_measured()
    obj.syllables[0]["timeline"]["creaky_intervals_s"] = [[0.10, 0.18]]
    _, _, context, _ = run_generate(monkeypatch, tone_request(None), obj)
    entry = context["automaticMeasurements"][0]
    assert entry["creakyIntervalsSec"] == [[0.10, 0.18]]
    assert "reference" not in entry


def test_generate_tone_gates_on_reliability_and_calibration(monkeypatch):
    # 未完成个人音域标定：只带示范调型，不带五度差值
    _, _, context, _ = run_generate(monkeypatch, tone_request(CURVE_OK),
                                    fake_measured(absolute_pitch=False))
    assert context["automaticMeasurements"][0]["reference"] == {"chao": "35"}
    # 声调测量不可靠：不产生声调条目
    _, _, context, _ = run_generate(monkeypatch, tone_request(CURVE_OK),
                                    fake_measured(tone_ok=False))
    assert "automaticMeasurements" not in context


def test_generate_tone_reference_needs_quality_and_pairs(monkeypatch):
    # 示范段质量不可诊断：只带示范调型，不带五度差值
    curve = {"status": "ok", "segments": [
        {"syllable": "妈", "toneValue": 2, "user": {},
         "reference": {"chao": "35", "quality": {"canDiagnose": False},
                       "comparisonPoints": REF_CONTOUR,
                       "featurePoints": {"start": {"degree": 2.3}, "end": {"degree": 4.8}}}}]}
    _, _, context, _ = run_generate(monkeypatch, tone_request(curve), fake_measured())
    assert context["automaticMeasurements"][0]["reference"] == {"chao": "35"}
    # 成对比较点不足 10：同样只带示范调型
    curve = {"status": "ok", "segments": [
        {"syllable": "妈", "toneValue": 2, "user": {},
         "reference": {"chao": "35", "quality": {"canDiagnose": True},
                       "comparisonPoints": [{"degree": 3.0}] + [{"degree": None}] * 19,
                       "featurePoints": {"start": {"degree": 2.3}, "end": {"degree": 4.8}}}}]}
    _, _, context, _ = run_generate(monkeypatch, tone_request(curve), fake_measured())
    assert context["automaticMeasurements"][0]["reference"] == {"chao": "35"}


def test_generate_carries_vowel_measurements_and_reference(monkeypatch):
    obj = fake_measured()
    request = final_request(FORMANTS_OK)
    items, steps, context, draw = run_generate(monkeypatch, request, obj)
    entry = context["automaticMeasurements"][0]
    assert entry == {"syllableIndex": 0, "vowelLabel": "a",
                     "f1MidHz": 820.0, "f2MidHz": 1310.0,
                     "f1MidZ": -0.42, "f2MidZ": 1.1,
                     "f1SteadyHz": 840.0, "f2SteadyHz": 1290.0}
    assert context["vowelComparison"] == {
        "status": "ok", "space": "personal_z", "user": FORMANTS_OK["user"],
        "referenceRegion": {"center": [0.21, -0.55]}, "deviation": 0.83}
    # 参考区整体（含椭圆顶点）传给底图叠加，不下发给模型
    assert draw.call_args.args == (obj, request.parts_by_index,
                                   FORMANTS_OK["referenceRegion"])
    assert items[0]["part"] == "final" and steps[0]["wordingSource"] == "llm"


def test_generate_compound_final_carries_trajectory(monkeypatch):
    obj = fake_measured(mid_z=None)
    request = final_request({"status": "not_available",
                             "note": "本关没有参考元音区，共振峰对比不适用"})
    _, _, context, draw = run_generate(monkeypatch, request, obj)
    entry = context["automaticMeasurements"][0]
    assert entry["trajectoryLengthHz"] == 150.0
    assert entry["trajectoryAngleDegree"] == 42.0
    assert entry["f2SlopeHzPerMs"] is None
    assert "f1MidZ" not in entry and "f2MidZ" not in entry
    assert context["vowelComparison"] == {"status": "not_available",
                                          "note": "本关没有参考元音区，共振峰对比不适用"}
    assert draw.call_args.args[2] is None


def test_generate_nasal_slope_and_no_final_or_unreliable(monkeypatch):
    slope_obj = fake_measured(nasal_coda={"F2_slope_hz_per_ms": -3.2})
    request = final_request(None)
    _, _, context, _ = run_generate(monkeypatch, request, slope_obj)
    assert context["automaticMeasurements"][0]["f2SlopeHzPerMs"] == -3.2
    assert "vowelComparison" not in context
    # 无 final 部位：只保留声母 VOT 条目
    request = final_request(FORMANTS_OK, parts=("initial",))
    _, _, context, _ = run_generate(monkeypatch, request, fake_measured())
    assert context["automaticMeasurements"] == [{
        "syllableIndex": 0, "estimatedVotMs": 12.0, "intervalSec": [0.10, 0.22]}]
    # 韵母测量不可靠：不产生韵母条目
    request = final_request(FORMANTS_OK)
    _, _, context, _ = run_generate(monkeypatch, request, fake_measured(vowel_ok=False))
    assert "automaticMeasurements" not in context
