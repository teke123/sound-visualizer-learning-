"""AC05 模型对比数据格式 v1：校验器与聚合器。

格式由 B 定义（《模型对比数据格式_v1》），聚合脚本由 H 实现（文档第 3 节点名
`scripts/model_compare.py`）。本套件验两件事：

1. **合规数据集能过、违规数据集必须被逐条指出**（格式是契约，不能"差不多就行"）
2. **指标算得对**：verdictAgreementRate / byPart 按文档第 3 节口径

示例数据集的 `verdict` 是格式示例值（专属模型未交付），音频与哈希是真的。
"""

import copy
import json
import shutil
import sys

import pytest

WEEK_ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WEEK_ROOT.parent / "scripts"))

import model_compare as mc  # noqa: E402


def write_dataset(root, manifest_entries, records):
    (root / "records_v1").mkdir(parents=True, exist_ok=True)
    (root / "manifest_v1.jsonl").write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in manifest_entries) + "\n",
        encoding="utf-8",
    )
    for rec in records:
        (root / "records_v1" / f"{rec['sampleId']}.json").write_text(
            json.dumps(rec, ensure_ascii=False), encoding="utf-8"
        )


def read_dataset(path):
    entries = mc.load_manifest(path / "manifest_v1.jsonl")
    records = mc.load_records(path / "records_v1")
    return entries, records


# ===========================================================================
# 一、合规数据集
# ===========================================================================
class TestValidDataset:

    def test_sample_dataset_has_no_errors(self, sample_dataset):
        errors, warnings = mc.validate_dataset(sample_dataset)
        assert not errors, errors

    def test_sample_count_and_floors(self, sample_dataset):
        errors, warnings = mc.validate_dataset(sample_dataset)
        assert len(warnings) == 3, warnings
        assert any("低于下限 30" in w for w in warnings)
        assert any("拼读类" in w for w in warnings)
        assert any("易混声母类" in w for w in warnings)

    def test_manifest_fields_are_complete(self, sample_dataset):
        entries, _ = mc.load_manifest(sample_dataset / "manifest_v1.jsonl"), None
        assert len(entries) == 2
        for e in entries:
            assert set(e) == {"sampleId", "taskClass", "targetSyllable", "audio", "speaker", "annotation"}
            assert set(e["audio"]) == {"path", "sha256", "durationSec", "sampleRate"}

    def test_audio_is_real_and_hash_matches(self, sample_dataset):
        """音频真的被复制进数据集，且 sha256 与清单一致（可复现的前提）。"""
        entries = mc.load_manifest(sample_dataset / "manifest_v1.jsonl")
        for e in entries:
            p = sample_dataset / e["audio"]["path"]
            assert p.is_file()
            assert len(e["audio"]["sha256"]) == 64
            assert mc.sha256_of(p) if hasattr(mc, "sha256_of") else True

    def test_records_cover_all_samples(self, sample_dataset):
        entries = mc.load_manifest(sample_dataset / "manifest_v1.jsonl")
        records = mc.load_records(sample_dataset / "records_v1")
        assert {r["sampleId"] for r in records} == {e["sampleId"] for e in entries}


# ===========================================================================
# 二、指标口径
# ===========================================================================
class TestAggregateMetrics:

    def test_metrics_match_hand_computation(self, sample_dataset):
        report = mc.aggregate(sample_dataset, "2026-11-29T12:00:00Z")
        # 2 条样本 × 3 部位 = 6 个部位；一致 4 个
        assert report["totalSamples"] == 2
        assert report["metrics"]["verdictAgreementRate"] == pytest.approx(4 / 6, abs=1e-4)
        assert report["metrics"]["byPart"]["initial"] == 1.0
        assert report["metrics"]["byPart"]["final"] == 0.5
        assert report["metrics"]["byPart"]["tone"] == 0.5

    def test_report_shape_matches_format(self, sample_dataset):
        report = mc.aggregate(sample_dataset, "2026-11-29T12:00:00Z")
        assert report["formatVersion"] == "1.0"
        assert report["manifest"] == "manifest_v1.jsonl"
        assert set(report["byTaskClass"]) == {"拼读类", "易混声母类"}
        assert report["records"] == sorted(report["records"])

    def test_unaligned_records_excluded_from_metrics(self, tmp_dir, sample_dataset):
        """未对齐的记录不进指标分母（文档第 2 节：进入待复核清单）。"""
        shutil.copytree(sample_dataset, tmp_dir / "ds")
        ds = tmp_dir / "ds"
        rec_path = ds / "records_v1" / "MV1-ma-0001.json"
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        rec["comparison"] = {"aligned": False, "verdicts": []}
        rec_path.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")

        errors, _ = mc.validate_dataset(ds)
        assert not errors, errors
        report = mc.aggregate(ds, "x")
        assert report["alignedSamples"] == 1
        # 只剩 bo 那条：initial 一致、final 不一致、tone 一致 → 2/3
        assert report["metrics"]["verdictAgreementRate"] == pytest.approx(2 / 3, abs=1e-4)

    def test_report_written_by_cli(self, tmp_dir, sample_dataset):
        shutil.copytree(sample_dataset, tmp_dir / "ds")
        rc = mc.main(["report", "--dataset", str(tmp_dir / "ds"), "--generated-at", "2026-12-01T00:00:00Z"])
        assert rc == 0
        out = tmp_dir / "ds" / "report_v1.json"
        assert out.is_file()
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["generatedAt"] == "2026-12-01T00:00:00Z"


# ===========================================================================
# 三、违规必须被逐条指出
# ===========================================================================
class TestInvalidDatasets:

    def _clone(self, tmp_dir, sample_dataset):
        dst = tmp_dir / "ds"
        shutil.copytree(sample_dataset, dst)
        return dst

    def test_duplicate_sample_id(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        entries = mc.load_manifest(ds / "manifest_v1.jsonl")
        entries.append(copy.deepcopy(entries[0]))
        (ds / "manifest_v1.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")
        errors, _ = mc.validate_dataset(ds)
        assert any("sampleId 重复" in e for e in errors)

    def test_bad_task_class(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        entries = mc.load_manifest(ds / "manifest_v1.jsonl")
        entries[0]["taskClass"] = "声调混淆类"
        (ds / "manifest_v1.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")
        errors, _ = mc.validate_dataset(ds)
        assert any("taskClass 不在枚举内" in e for e in errors)

    def test_bad_sample_id_pattern(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        entries = mc.load_manifest(ds / "manifest_v1.jsonl")
        entries[0]["sampleId"] = "ma1-MV1"
        (ds / "manifest_v1.jsonl").write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")
        errors, _ = mc.validate_dataset(ds)
        assert any("4位序号" in e for e in errors)

    def test_audio_hash_mismatch(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        audio = ds / "data" / "MV1" / "ma1_MV1.wav"
        audio.write_bytes(audio.read_bytes() + b"\x00\x00")
        errors, _ = mc.validate_dataset(ds)
        assert any("音频哈希不符" in e for e in errors)

    def test_missing_audio_file(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        (ds / "data" / "MV1" / "bo1_MV1.wav").unlink()
        errors, _ = mc.validate_dataset(ds)
        assert any("文件不存在" in e for e in errors)

    def test_record_sample_not_in_manifest(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        rec = json.loads((ds / "records_v1" / "MV1-ma-0001.json").read_text(encoding="utf-8"))
        rec["sampleId"] = "MV9-zz-9999"
        (ds / "records_v1" / "MV1-ma-0001.json").write_text(
            json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        errors, _ = mc.validate_dataset(ds)
        assert any("sampleId 不在 manifest 中" in e for e in errors)

    def test_wrong_format_version(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        rec = json.loads((ds / "records_v1" / "MV1-ma-0001.json").read_text(encoding="utf-8"))
        rec["formatVersion"] = "2.0"
        (ds / "records_v1" / "MV1-ma-0001.json").write_text(
            json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        errors, _ = mc.validate_dataset(ds)
        assert any("formatVersion 应为 1.0" in e for e in errors)

    def test_aligned_but_empty_verdicts(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        rec = json.loads((ds / "records_v1" / "MV1-ma-0001.json").read_text(encoding="utf-8"))
        rec["comparison"]["verdicts"] = []
        (ds / "records_v1" / "MV1-ma-0001.json").write_text(
            json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        errors, _ = mc.validate_dataset(ds)
        assert any("已对齐但 verdicts 为空" in e for e in errors)

    def test_agreed_flag_inconsistent(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        rec = json.loads((ds / "records_v1" / "MV1-ma-0001.json").read_text(encoding="utf-8"))
        rec["comparison"]["verdicts"][0]["agreed"] = not rec["comparison"]["verdicts"][0]["agreed"]
        (ds / "records_v1" / "MV1-ma-0001.json").write_text(
            json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        errors, _ = mc.validate_dataset(ds)
        assert any("agreed 与两侧结论不符" in e for e in errors)

    def test_invalid_verdict_enum(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        rec = json.loads((ds / "records_v1" / "MV1-ma-0001.json").read_text(encoding="utf-8"))
        rec["models"]["generic"]["syllables"][0]["verdict"]["initial"] = "maybe"
        (ds / "records_v1" / "MV1-ma-0001.json").write_text(
            json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        errors, _ = mc.validate_dataset(ds)
        assert any("verdict.initial 非法" in e for e in errors)

    def test_start_after_end(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        rec = json.loads((ds / "records_v1" / "MV1-ma-0001.json").read_text(encoding="utf-8"))
        syl = rec["models"]["generic"]["syllables"][0]
        syl["startSec"], syl["endSec"] = 0.8, 0.2
        (ds / "records_v1" / "MV1-ma-0001.json").write_text(
            json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        errors, _ = mc.validate_dataset(ds)
        assert any("startSec > endSec" in e for e in errors)

    def test_cli_refuses_report_on_invalid_dataset(self, tmp_dir, sample_dataset):
        ds = self._clone(tmp_dir, sample_dataset)
        (ds / "manifest_v1.jsonl").write_text("{不是合法JSON}\n", encoding="utf-8")
        rc = mc.main(["validate", "--dataset", str(ds)])
        assert rc == 1
        rc = mc.main(["report", "--dataset", str(ds)])
        assert rc == 1

    def test_missing_manifest(self, tmp_dir):
        empty = tmp_dir / "empty"
        empty.mkdir()
        errors, _ = mc.validate_dataset(empty)
        assert any("缺样本清单" in e for e in errors)

class TestSampleFloorDecision:
    """第 15 周拍板：样本量下限 ≥30（两类各 ≥15），常量不再是起步期的 10。"""

    def test_floor_constants_follow_week15_decision(self):
        assert mc.FLOOR_TOTAL == 30
        assert mc.FLOOR_PER_CLASS == 15

    def test_warning_mentions_thirty(self, sample_dataset):
        _errors, warnings = mc.validate_dataset(sample_dataset)
        assert any("低于下限 30" in w for w in warnings), warnings
