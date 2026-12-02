"""结果共振峰对比链路：参考元音区椭圆下发（content）与结果 formants 报告（detection）。

- compute_standard_curve 的 referenceRegion：参考值 v2（含每元音标准差）下发 67% 覆盖率
  z 空间置信椭圆顶点；缺标准差或样本不足时不下发参考区，结果侧按不可用处理；
- 评分管线的 result.formants：ok 分支与三种 not_available 分支（无参考元音区 /
  测量不可靠 / 未完成元音空间标定）。

测试语料用仓库内对齐语料（docs/声学图像提取）；数据库用内存 SQLite，
不触碰 backend/data 业务库。运行：backend/ 目录下 pytest test_result_formants.py。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from scipy.stats import chi2
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models_registry  # noqa: F401  注册全部表
from app.acoustics import vowel_stats
from app.api.schemas import ResultFormants
from app.content.models import MediaAssetRow, ReferenceSpeakerRow
from app.db import JSONText, Base, now

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'docs' / '声学图像提取'

# 参考发音人 vowel_space：v2（每元音均值 + 标准差 + 样本数）与 v1（仅均值）两种构造
V2_SPEAKER_SPACE = {
    "a": {"f1Mean": 850.0, "f2Mean": 1200.0, "f1Std": 40.0, "f2Std": 60.0, "nSamples": 3},
    "o": {"f1Mean": 500.0, "f2Mean": 900.0, "f1Std": 30.0, "f2Std": 50.0, "nSamples": 3},
    "overall": {"f1Mean": 500.0, "f2Mean": 1300.0, "f1Std": 180.0, "f2Std": 350.0},
}
V1_SPEAKER_SPACE = {
    "a": {"f1Mean": 850.0, "f2Mean": 1200.0},
    "overall": V2_SPEAKER_SPACE["overall"],
}
NO_OVERALL_SPEAKER_SPACE = {
    "a": {"f1Mean": 850.0, "f2Mean": 1200.0, "f1Std": 40.0, "f2Std": 60.0, "nSamples": 3},
}


def make_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


def _curve_content(speaker_id: str) -> dict:
    return {"targetSound": "a",
            "detection": {"sampleMediaId": "md_ref", "referenceSpeakerId": speaker_id,
                          "evaluationText": "啊", "evaluationPinyin": "a1"}}


@pytest.fixture()
def curve_db():
    db = make_db()
    db.add(MediaAssetRow(id="md_ref", kind="audio", filename="a1_FV1.wav",
                         storage_path=str(CORPUS / '样本' / 'FV1' / 'a1_FV1.wav'),
                         mime="audio/wav", created_at=now()))
    for speaker_id, space in (("spk_v2", V2_SPEAKER_SPACE), ("spk_v1", V1_SPEAKER_SPACE),
                              ("spk_no_overall", NO_OVERALL_SPEAKER_SPACE)):
        db.add(ReferenceSpeakerRow(id=speaker_id, name="参考", gender="female",
                                   f_lo=160.0, f_hi=320.0, vowel_space=JSONText.dump(space),
                                   algorithm_version="test", registered_at=now()))
    db.commit()
    yield db
    db.close()


def test_reference_region_emits_confidence_ellipse_with_std(curve_db):
    from app.content import usecases as content_uc

    curve = content_uc.compute_standard_curve(curve_db, _curve_content("spk_v2"))
    assert curve is not None
    region = curve["referenceRegion"]
    overall, ref_v = V2_SPEAKER_SPACE["overall"], V2_SPEAKER_SPACE["a"]
    assert region["vowel"] == "a"
    assert "radius" not in region
    assert region["center"] == [
        round((ref_v["f1Mean"] - overall["f1Mean"]) / overall["f1Std"], 3),
        round((ref_v["f2Mean"] - overall["f2Mean"]) / overall["f2Std"], 3)]
    points = region["points"]
    assert len(points) == vowel_stats.ELLIPSE_POINTS
    covariance = [[(ref_v["f1Std"] / overall["f1Std"]) ** 2, 0.0],
                  [0.0, (ref_v["f2Std"] / overall["f2Std"]) ** 2]]
    radius = float(np.sqrt(chi2.ppf(vowel_stats.ELLIPSE_COVERAGE, df=2)))
    for x, y in points:
        # 顶点与中心按契约取整到 3 位小数，马氏距离允许取整误差
        assert vowel_stats.mahalanobis_distance([x, y], region["center"], covariance) \
            == pytest.approx(radius, abs=5e-3)


def test_reference_region_omitted_without_std(curve_db):
    from app.content import usecases as content_uc

    curve = content_uc.compute_standard_curve(curve_db, _curve_content("spk_v1"))
    assert curve is not None
    assert "referenceRegion" not in curve


def test_reference_region_omitted_without_overall(curve_db):
    from app.content import usecases as content_uc

    curve = content_uc.compute_standard_curve(curve_db, _curve_content("spk_no_overall"))
    assert curve is not None
    assert "referenceRegion" not in curve


def test_result_formants_schema_accepts_ellipse_region():
    ResultFormants.model_validate({
        "status": "ok", "space": "personal_z",
        "user": {"f1": -0.42, "f2": 1.10, "raw": {"f1Mean": 420.0, "f2Mean": 1980.0}},
        "referenceRegion": {"vowel": "a", "center": [0.21, -0.55], "points": [[0.2, -0.5]]},
        "deviation": 0.83, "note": None,
    })
