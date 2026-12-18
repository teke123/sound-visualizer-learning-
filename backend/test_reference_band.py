"""六人参考范围带（standardCurve.referenceBand）回归。

- 聚合器数学：逐点均值 ±1 总体标准差（ddof=0）、有效人数不足的点置 null；
- compute_standard_curve：demos 两位发音人真实语料成带（各自音域锚定），
  无 demos 或有效发音人不足时不下发；
- analyze_user_curve：referenceBand 随结果曲线逐字下发（同 referenceRange 白名单）。

测试语料用仓库内对齐语料（docs/声学图像提取/样本 的 FV1/MV1）；数据库用内存
SQLite，不触碰 backend/data 业务库。运行：backend/ 目录下 pytest test_reference_band.py。
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models_registry  # noqa: F401  注册全部表
from app.content.models import MediaAssetRow, ReferenceSpeakerRow
from app.content.usecases import (
    REFERENCE_BAND_MIN_COUNT,
    _aggregate_reference_band,
    compute_standard_curve,
)
from app.db import Base, now
from app.scoring.rules import analyze_user_curve

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'docs' / '声学图像提取' / '样本'


def _make_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


def test_aggregate_mean_and_population_sd():
    curves = [
        [[1.0, 2.0, None, 4.0]],          # 发音人 A：单音节 4 点
        [[3.0, 2.0, 5.0, None]],          # 发音人 B
        [[2.0, 6.0, None, None]],         # 发音人 C
    ]
    band = _aggregate_reference_band(curves, n_segments=1, n_points=4)
    assert band is not None and band["kind"] == "degree_mean_sd" and band["points"] == 4
    seg = band["segments"][0]
    assert seg["count"] == [3, 3, 1, 1]
    # p0：均值 (1+3+2)/3 = 2.0，总体标准差 sqrt(((1-2)^2+(3-2)^2+0)/3)
    assert seg["mean"][0] == pytest.approx(2.0, abs=1e-6)
    assert seg["sd"][0] == pytest.approx(float(np.std([1.0, 3.0, 2.0])), abs=1e-3)
    # p1 同理三点；p2/p3 有效人数不足 → 置 null（count 保留）
    assert seg["mean"][1] == pytest.approx(float(np.mean([2.0, 2.0, 6.0])), abs=1e-3)
    assert seg["sd"][1] == pytest.approx(float(np.std([2.0, 2.0, 6.0])), abs=1e-3)
    assert seg["mean"][2] is None and seg["sd"][2] is None
    assert seg["mean"][3] is None and seg["sd"][3] is None


def test_aggregate_rejects_below_min_count_everywhere():
    curves = [[[1.0, None]], [[None, 2.0]]]   # 每点至多 1 人有效
    assert _aggregate_reference_band(curves, 1, 2) is None


def test_aggregate_multi_segment_alignment():
    curves = [
        [[1.0, 1.0], [4.0, 4.0]],
        [[3.0, 3.0], [4.0, 4.0]],
    ]
    band = _aggregate_reference_band(curves, 2, 2)
    assert band is not None
    assert band["segments"][0]["mean"] == [2.0, 2.0]
    assert band["segments"][1]["mean"] == [4.0, 4.0]
    assert all(sd == 0.0 for sd in band["segments"][1]["sd"])


def _band_content() -> dict:
    """带 demos 的关卡内容：FV1/MV1 同文（啊）示范，各挂独立媒体资产。"""
    return {"targetSound": "a",
            "detection": {"sampleMediaId": "md_ref", "referenceSpeakerId": "spk_fv1",
                          "evaluationText": "啊", "evaluationPinyin": "a1"},
            "demos": [
                {"ref": "L_demo_normal_FV1", "speed": "normal", "voice": "FV1",
                 "mediaId": "md_demo_fv1"},
                {"ref": "L_demo_normal_MV1", "speed": "normal", "voice": "MV1",
                 "mediaId": "md_demo_mv1"},
            ]}


@pytest.fixture()
def band_db():
    db = _make_db()
    for mid, path in (("md_ref", 'FV1/a1_FV1.wav'),
                      ("md_demo_fv1", 'FV1/a1_FV1.wav'),
                      ("md_demo_mv1", 'MV1/a1_MV1.wav')):
        db.add(MediaAssetRow(id=mid, kind="audio", filename=Path(path).name,
                             storage_path=str(CORPUS / path),
                             mime="audio/wav", created_at=now()))
    for speaker_id, name, gender, lo, hi in (
            ("spk_fv1", "女声 1（FV1）", "female", 140.0, 350.0),
            ("spk_mv1", "男声 1（MV1）", "male", 95.0, 220.0)):
        db.add(ReferenceSpeakerRow(id=speaker_id, name=name, gender=gender,
                                   f_lo=lo, f_hi=hi, vowel_space=None,
                                   algorithm_version="test", registered_at=now()))
    db.commit()
    yield db
    db.close()


def test_compute_standard_curve_emits_band(band_db):
    curve = compute_standard_curve(band_db, _band_content())
    assert curve is not None
    band = curve.get("referenceBand")
    assert band is not None and band["kind"] == "degree_mean_sd"
    assert band["points"] == 21
    assert len(band["segments"]) == len(curve["segments"]) == 1
    seg = band["segments"][0]
    # 两位发音人真实录音：浊音网格点 count=2，带宽为二人五度差的均值±1σ
    assert max(seg["count"]) == 2
    voiced = [i for i, c in enumerate(seg["count"]) if c >= REFERENCE_BAND_MIN_COUNT]
    assert len(voiced) >= 10          # 单音节"啊"应有过半比较点有效
    for i in voiced:
        assert seg["mean"][i] is not None and seg["sd"][i] is not None
        assert seg["mean"][i] - seg["sd"][i] <= seg["mean"][i] <= seg["mean"][i] + seg["sd"][i]


def test_compute_standard_curve_omits_band_without_demos(band_db):
    content = _band_content()
    content["demos"] = []
    curve = compute_standard_curve(band_db, content)
    assert curve is not None and "referenceBand" not in curve


def test_compute_standard_curve_omits_band_with_single_speaker(band_db):
    content = _band_content()
    content["demos"] = [content["demos"][0]]   # 只剩 1 人 < REFERENCE_BAND_MIN_COUNT
    curve = compute_standard_curve(band_db, content)
    assert curve is not None and "referenceBand" not in curve


def test_result_curve_carries_reference_band(band_db):
    """analyze_user_curve 把关卡 standardCurve 的 referenceBand 逐字复制到结果曲线。"""
    standard = compute_standard_curve(band_db, _band_content())
    assert standard is not None and standard.get("referenceBand")
    provider = SimpleNamespace(
        syllables=[SimpleNamespace(t0=0.0, t1=1.0, text="啊", tone_value=1.0)])
    snapshot = {"id": "pr_test", "fLo": 120.0, "fHi": 300.0}
    result = analyze_user_curve(str(CORPUS / 'FV1' / 'a1_FV1.wav'),
                                provider, snapshot, standard)
    assert result["status"] == "ok"
    assert result["referenceBand"] == standard["referenceBand"]
