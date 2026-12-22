"""AC05 格式补充的回归：generic=null 过渡态 + specialized 新字段。

依据 B《模型对比数据格式_会签单》2026-12-13「本周实际使用中发现的格式补充」：
  1. specialized.syllables 新增 toneSource(toneWhisper) —— F0 定调兜底后可追溯
  2. generic 未到位时：models.generic=null、comparison.aligned=false、verdicts=[]，
     并在 report 的 status.generic 标记 pending
"""

import copy
import json

import sys
from pathlib import Path

import pytest

WEEK_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEEK_ROOT.parent / "scripts"))

import model_compare as mc  # noqa: E402


@pytest.fixture()
def dataset(tmp_path):
    """3 条样本：2 条正常对比 + 1 条 generic 未到位的过渡态。"""
    c = tmp_path
    (c / "records_v1").mkdir(parents=True)
    (c / "data").mkdir(parents=True)
    # 假音频（内容任意，只用于 sha256 对账）
    audio = c / "data" / "a.wav"
    audio.write_bytes(b"RIFFfake")
    import hashlib

    sha = hashlib.sha256(audio.read_bytes()).hexdigest()

    def entry(sid, cls):
        return {
            "sampleId": sid, "taskClass": cls,
            "targetSyllable": {"text": "啊", "pinyin": "a1", "initial": "", "final": "a", "tone": 1},
            "audio": {"path": "data/a.wav", "sha256": sha, "durationSec": 0.5, "sampleRate": 44100},
            "speaker": {"code": "MV1", "gender": "male"},
            "annotation": {"source": "test", "verifiedBy": None},
        }

    entries = [entry("MV1-a-0001", "拼读类"), entry("MV1-a-0002", "拼读类"), entry("MV1-a-0003", "易混声母类")]
    (c / "manifest_v1.jsonl").write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")

    def syll(verdict, **extra):
        s = {"text": "啊", "pinyin": "a1", "initial": "", "final": "a", "tone": 1,
             "startSec": 0.0, "endSec": 0.5, "verdict": verdict}
        s.update(extra)
        return s

    def record(sid, generic, specialized, aligned, verdicts):
        return {
            "formatVersion": "1.0", "sampleId": sid, "generatedAt": "2026-12-14T00:00:00Z",
            "models": {"generic": generic, "specialized": specialized},
            "comparison": {"aligned": aligned, "verdicts": verdicts},
        }

    gen_ok = {"name": "xfyun-ise", "version": "v1", "scoredAt": "x",
              "syllables": [syll({"initial": "pass", "final": "pass", "tone": "pass"})]}
    spec_ok = {"name": "whisper-small", "version": "w", "transcribedText": "啊",
               "syllables": [syll({"initial": "pass", "final": "pass", "tone": "fail"},
                                  confidence=0.9, toneSource="f0", toneWhisper="pass")]}
    rec1 = record("MV1-a-0001", gen_ok, spec_ok, True, [
        {"part": "initial", "generic": "pass", "specialized": "pass", "agreed": True},
        {"part": "final", "generic": "pass", "specialized": "pass", "agreed": True},
        {"part": "tone", "generic": "pass", "specialized": "fail", "agreed": False},
    ])
    rec2 = record("MV1-a-0002", gen_ok, spec_ok, True, [
        {"part": "initial", "generic": "pass", "specialized": "pass", "agreed": True},
        {"part": "final", "generic": "pass", "specialized": "pass", "agreed": True},
        {"part": "tone", "generic": "pass", "specialized": "fail", "agreed": False},
    ])
    # 过渡态：generic 未到位
    rec3 = record("MV1-a-0003", None, spec_ok, False, [])

    for r in (rec1, rec2, rec3):
        (c / "records_v1" / f"{r['sampleId']}.json").write_text(
            json.dumps(r, ensure_ascii=False), encoding="utf-8")
    return c


class TestPendingGeneric:

    def test_generic_null_with_unaligned_passes(self, dataset):
        errors, _warnings = mc.validate_dataset(dataset)
        assert not errors, errors

    def test_generic_null_but_aligned_is_rejected(self, dataset):
        p = dataset / "records_v1" / "MV1-a-0003.json"
        rec = json.loads(p.read_text(encoding="utf-8"))
        rec["comparison"] = {"aligned": True, "verdicts": [
            {"part": "initial", "generic": "pass", "specialized": "pass", "agreed": True}]}
        p.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        errors, _ = mc.validate_dataset(dataset)
        assert any("aligned=false" in e for e in errors), errors

    def test_specialized_tone_source_fields_accepted(self, dataset):
        """toneSource / toneWhisper 是可选补充字段，不得被判为错误。"""
        errors, _ = mc.validate_dataset(dataset)
        assert not errors

    def test_aggregate_marks_generic_pending(self, dataset):
        report = mc.aggregate(dataset, "2026-12-14T00:00:00Z")
        assert report["status"]["generic"] == "pending"
        assert report["status"]["pendingGenericSamples"] == 1
        assert report["status"]["specialized"] == "complete"
        assert report["totalSamples"] == 3
        assert report["alignedSamples"] == 2
        # 指标只按已对齐的 2 条算：每条 3 部位，一致 2 个 → 4/6 = 0.6667
        assert report["metrics"]["verdictAgreementRate"] == pytest.approx(4 / 6, abs=1e-4)
        assert report["metrics"]["byPart"]["tone"] == 0.0

    def test_complete_when_generic_present(self, dataset):
        import shutil

        p = dataset / "records_v1" / "MV1-a-0003.json"
        rec = json.loads(p.read_text(encoding="utf-8"))
        rec["models"]["generic"] = copy.deepcopy(
            json.loads((dataset / "records_v1" / "MV1-a-0001.json").read_text(encoding="utf-8"))[
                "models"]["generic"])
        rec["comparison"] = {"aligned": True, "verdicts": [
            {"part": "initial", "generic": "pass", "specialized": "pass", "agreed": True},
            {"part": "final", "generic": "pass", "specialized": "pass", "agreed": True},
            {"part": "tone", "generic": "pass", "specialized": "fail", "agreed": False},
        ]}
        p.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        report = mc.aggregate(dataset, "x")
        assert report["status"]["generic"] == "complete"
        assert report["alignedSamples"] == 3
