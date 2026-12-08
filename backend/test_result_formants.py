"""结果共振峰对比链路：参考元音区椭圆下发（content）与结果 formants 报告（detection）。

- compute_standard_curve 的 referenceRegion：参考值 v2（含每元音标准差）下发 67% 覆盖率
  z 空间置信椭圆顶点；缺标准差或样本不足时不下发参考区，结果侧按不可用处理；
- 评分管线的 result.formants：ok 分支与三种 not_available 分支（无参考元音区 /
  测量不可靠 / 未完成元音空间标定）；
- 评分管线的 result.curve：关卡 standardCurve 传入 analyze_user_curve，
  结果逐音节携带标准参考段、参考音域与示范媒体 id。

测试语料用仓库内对齐语料（docs/声学图像提取）；数据库用内存 SQLite，
不触碰 backend/data 业务库。运行：backend/ 目录下 pytest test_result_formants.py。
"""
from __future__ import annotations

import datetime
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from scipy.stats import chi2
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models_registry  # noqa: F401  注册全部表
from app.acoustics import vowel_stats
from app.acoustics.imagery.common import load_alignment, read_mono
from app.acoustics.pronunciation_figures.measure import SR
from app.api.schemas import AssessmentResult, ResultFormants
from app.acoustics.models import AudioRow
from app.content.models import LevelRow, MediaAssetRow, ReferenceSpeakerRow
from app.db import JSONText, Base, now
from app.detection.models import RecordingRow
from app.scoring.models import PitchRangeRow

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'docs' / '声学图像提取'
# 学习者个人元音空间（标定快照的 vowelSpace）：overall 统计 + 个人共振峰上限
USER_VOWEL_SPACE = {
    "overall": {"f1Mean": 550.0, "f2Mean": 1500.0, "f1Std": 150.0, "f2Std": 400.0},
    "speaker_max_formant": 5500.0,
}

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


# ---------------- 评分管线 result.formants 接线 ----------------

def _write_wav(path: Path, samples: np.ndarray, rate: int = SR) -> None:
    with wave.open(str(path), 'wb') as w:
        w.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        w.writeframes(np.clip(np.rint(samples * 32767), -32768, 32767).astype('<i2').tobytes())


def _reference_region_dict() -> dict:
    """与 content._reference_region 同口径的参考元音区（测试夹具直构）。"""
    ref_v, overall = V2_SPEAKER_SPACE["a"], V2_SPEAKER_SPACE["overall"]
    center = [round((ref_v["f1Mean"] - overall["f1Mean"]) / overall["f1Std"], 3),
              round((ref_v["f2Mean"] - overall["f2Mean"]) / overall["f2Std"], 3)]
    covariance = [[(ref_v["f1Std"] / overall["f1Std"]) ** 2, 0.0],
                  [0.0, (ref_v["f2Std"] / overall["f2Std"]) ** 2]]
    points = vowel_stats.confidence_ellipse(center, covariance, ref_v["nSamples"])
    return {"vowel": "a", "center": center,
            "points": [[round(float(x), 3), round(float(y), 3)] for x, y in points]}


def _vowel_level_content(region: dict | None) -> dict:
    det = {
        "promptText": "请自然朗读：啊", "evaluationText": "啊", "evaluationPinyin": "a1",
        "sampleVoice": "female", "allowedMetrics": ["score", "pitch_curve", "tone", "final", "formants"],
        "referenceSpeakerId": "spk_ref",
        "fourStepTemplates": [
            {"tag": "formant_deviation", "phenomenon": "占位现象。", "possibleCause": "占位原因。",
             "cue": "占位提示。", "practice": "占位短练习。"},
        ],
    }
    content = {"targetSound": "a", "detection": det}
    if region is not None:
        content["standardCurve"] = {"referenceRegion": region}
    return content


def _run_pipeline(monkeypatch, tmp_path: Path, samples: np.ndarray, *,
                  level_content: dict, snapshot_vowel_space: dict | None) -> dict:
    """最小评分管线夹具：内存 SQLite + mock Provider，音源写临时 WAV。"""
    from app import config
    from app.acoustics.pronunciation_figures.measure import SR as sample_rate
    import app.detection.usecases as usecases
    from app.identity.models import UserRow
    from app.scoring.provider import ProviderResult, SyllableEval

    name = 'a1_FV1.wav'
    aln = load_alignment(CORPUS / '对齐结果' / 'alignment.json')[name]
    syll = aln.syllables[0]
    prov = ProviderResult(config.PROVIDER_VERSION, syllables=[SyllableEval(
        text=syll.text, pinyin=syll.symbol, t0=syll.t0, t1=syll.t1, tone_value=syll.tone,
        tone_ok=True,
        detail={'phones': [{'content': p.label, 'part': p.part, 'begPos': p.t0 * 100,
                            'endPos': p.t1 * 100, 'perrMsg': 0} for p in syll.phones]})])
    monkeypatch.setattr(usecases.scoring_uc, 'get_provider',
                        lambda: SimpleNamespace(evaluate=Mock(return_value=prov)))
    path = tmp_path / 'learner.wav'
    _write_wav(path, samples)
    monkeypatch.setattr(usecases, 'audio_path', lambda audio: path)

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(usecases, 'get_session', sessions)
    with sessions() as db:
        db.add(UserRow(id='user', username='user', password_hash='unused', created_at=now()))
        db.add(LevelRow(id='L01', order=1, layer='vowel', published=True,
                        target_sound='a', created_at=now(), updated_at=now(),
                        content=JSONText.dump(level_content)))
        db.add(ReferenceSpeakerRow(id='spk_ref', name='参考女声', gender='female',
                                   f_lo=160.0, f_hi=320.0,
                                   vowel_space=JSONText.dump(V2_SPEAKER_SPACE),
                                   algorithm_version='test', registered_at=now()))
        db.add(AudioRow(id='audio', user_id='user', purpose='recording', storage_path='unused',
                        duration_sec=len(samples) / sample_rate, pcm_sha256='testhash',
                        created_at=now()))
        db.add(PitchRangeRow(id='range', user_id='user', kind='submission_snapshot',
                             f_lo=160.0, f_hi=320.0, algorithm_version='test',
                             vowel_space=(JSONText.dump(snapshot_vowel_space)
                                          if snapshot_vowel_space is not None else None),
                             created_from=JSONText.dump({'kind': 'personal_calibration'}),
                             created_at=now()))
        db.add(RecordingRow(id='rec', user_id='user', audio_id='audio', level_id='L01',
                            submission_id='sub', submission_payload_hash='hash',
                            status='processing', deadline_at=now() + datetime.timedelta(minutes=1),
                            range_snapshot_id='range', created_at=now()))
        db.commit()
    usecases.run_pipeline('rec')
    with sessions() as db:
        row = db.get(RecordingRow, 'rec')
        assert row.status == 'completed', f'{row.status}/{row.outcome}'
        result = JSONText.load(row.result_payload)
    engine.dispose()
    AssessmentResult.model_validate(result)
    ResultFormants.model_validate(result['formants'])
    return result


@pytest.fixture(scope='module')
def a1_samples():
    x, _sr = read_mono(CORPUS / '样本' / 'FV1' / 'a1_FV1.wav')
    return x


def test_formants_ok_branch(monkeypatch, tmp_path, a1_samples):
    region = _reference_region_dict()
    result = _run_pipeline(monkeypatch, tmp_path, a1_samples,
                           level_content=_vowel_level_content(region),
                           snapshot_vowel_space=USER_VOWEL_SPACE)
    formants = result['formants']
    assert formants['status'] == 'ok'
    assert formants['space'] == 'personal_z'
    assert formants['referenceRegion'] == region
    assert formants['note'] is None
    # 学习者 z 点与测量层 mid_z 同源
    vowel_measurement = (result['pronunciationEvidence']['measurements']['learner']
                         ['syllables'][0]['vowel'])
    assert formants['user']['f1'] == vowel_measurement['mid_z'][0]
    assert formants['user']['f2'] == vowel_measurement['mid_z'][1]
    assert formants['user']['raw']['f1Mean'] == vowel_measurement['mid_hz'][0]
    assert formants['user']['raw']['f2Mean'] == vowel_measurement['mid_hz'][1]
    # 偏差 = z 空间马氏距离（参考侧有协方差）
    ref_v, overall = V2_SPEAKER_SPACE["a"], V2_SPEAKER_SPACE["overall"]
    covariance = [[(ref_v["f1Std"] / overall["f1Std"]) ** 2, 0.0],
                  [0.0, (ref_v["f2Std"] / overall["f2Std"]) ** 2]]
    expected = vowel_stats.mahalanobis_distance(
        [formants['user']['f1'], formants['user']['f2']], region['center'], covariance)
    assert formants['deviation'] == pytest.approx(round(expected, 3))
    # 偏差 > 1.5 时激活 formant_deviation 现象
    tags = [p['tag'] for p in result['phenomena']]
    assert ('formant_deviation' in tags) == (formants['deviation'] > 1.5)


def test_formants_not_available_without_calibration(monkeypatch, tmp_path, a1_samples):
    result = _run_pipeline(monkeypatch, tmp_path, a1_samples,
                           level_content=_vowel_level_content(_reference_region_dict()),
                           snapshot_vowel_space=None)
    assert result['formants']['status'] == 'not_available'
    assert '元音空间标定' in result['formants']['note']


def test_formants_not_available_without_reference_region(monkeypatch, tmp_path, a1_samples):
    result = _run_pipeline(monkeypatch, tmp_path, a1_samples,
                           level_content=_vowel_level_content(None),
                           snapshot_vowel_space=USER_VOWEL_SPACE)
    assert result['formants']['status'] == 'not_available'
    assert '参考元音' in result['formants']['note']


def test_formants_not_available_with_unreliable_measurement(monkeypatch, tmp_path):
    silence = np.zeros(int(2.0 * SR)) + np.random.default_rng(1).standard_normal(int(2.0 * SR)) * 1e-4
    result = _run_pipeline(monkeypatch, tmp_path, silence,
                           level_content=_vowel_level_content(_reference_region_dict()),
                           snapshot_vowel_space=USER_VOWEL_SPACE)
    assert result['formants']['status'] == 'not_available'
    assert '测量不可靠' in result['formants']['note']


# ---------------- 评分管线 result.curve 携带标准参考 ----------------

def test_result_curve_carries_standard_reference(monkeypatch, tmp_path, curve_db, a1_samples):
    """run_pipeline 把关卡 standardCurve 传给 analyze_user_curve：结果曲线
    逐音节携带标准参考段（frames 同源下发），并带上参考音域与示范媒体 id
    （前端标准曲线叠加与「按我的音域听标准」依赖这三个字段）。"""
    from app.content import usecases as content_uc

    standard = content_uc.compute_standard_curve(curve_db, _curve_content("spk_v2"))
    assert standard is not None and standard.get("segments")
    content = _vowel_level_content(_reference_region_dict())
    content["standardCurve"] = standard
    result = _run_pipeline(monkeypatch, tmp_path, a1_samples,
                           level_content=content,
                           snapshot_vowel_space=USER_VOWEL_SPACE)
    curve = result['curve']
    assert curve['status'] == 'ok'
    assert curve['referenceRange'] == standard['referenceRange']
    assert curve['sampleMediaId'] == standard['sampleMediaId']
    ref = curve['segments'][0]['reference']
    assert ref is not None
    assert ref['frames'] == standard['segments'][0]['frames']
    assert ref['analysisStart'] is not None and ref['analysisEnd'] is not None
    assert ref['quality']['validFrames'] >= 2
