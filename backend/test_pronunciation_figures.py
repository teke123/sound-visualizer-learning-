"""发音证据的物理时间、缺失语义与产品接入回归，采用本地评分测试数据。"""
from copy import deepcopy
import json
from pathlib import Path
import wave

import numpy as np
import pytest

from app.acoustics import analysis, f0_pipeline, transcode
from app.acoustics import formants as formant_core
from app.acoustics.imagery.common import Alignment, PhoneSeg, SyllableSeg, load_alignment
from app.acoustics.pronunciation_figures import Recording, analyze, build_bundle, calibrate_vowel_space, export_bundle, load_recording
from app.acoustics.pronunciation_figures.compare import compare
from app.acoustics.pronunciation_figures.inputs import alignment_from_provider
from app.acoustics.pronunciation_figures.measure import SR, _frame_power, to_json
from app.scoring.provider_xfyun import _read_pcm, _result_from_parsed, parse_full

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'docs' / '声学图像提取'
QUALITY = {"verdict": "pass"}


def wav(path, x, rate=SR):
    with wave.open(str(path), 'wb') as w:
        w.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        w.writeframes(np.clip(np.rint(x*32767), -32768, 32767).astype('<i2').tobytes())


@pytest.fixture(scope='module')
def pa():
    aln = load_alignment(CORPUS / '对齐结果' / 'alignment.json')['pa2_FV1.wav']
    return analyze(load_recording(CORPUS / '样本' / 'FV1' / aln.file, aln))


def test_standard_rate_and_provider_copy(tmp_path):
    t = np.arange(SR) / SR
    source, normalized = tmp_path/'input.wav', tmp_path/'normalized.wav'
    wav(source, .2*np.sin(2*np.pi*1000*t))
    before = source.read_bytes()
    transcode.normalize_to_wav(source, normalized)
    with wave.open(str(normalized)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 1, 2)
        assert w.getnframes() == SR
    pcm = np.frombuffer(_read_pcm(str(normalized)), '<i2')
    assert len(pcm) == 16000
    assert np.argmax(np.abs(np.fft.rfft(pcm))) == 1000
    assert source.read_bytes() == before
    with wave.open(str(normalized)) as w:
        assert w.getframerate() == SR


def test_fft_does_not_truncate_20ms_window():
    x = np.zeros(SR)
    # 一个脉冲在 20ms 窗的末半段，512 点截断会丢失它。
    x[int(.5*SR)+300] = 1
    _, power = _frame_power(x, np.array([.5]), .020, 1024)
    assert power.sum() > 0
    with pytest.raises(ValueError, match='FFT'):
        _frame_power(x, np.array([.5]), .020, 512)


def test_missing_reference_and_shared_f0(pa, tmp_path):
    bundle = build_bundle(pa, goal='initial')
    assert bundle['measurements']['reference'] is None
    assert bundle['measurements']['comparison']['available'] is False
    assert 2 <= len(bundle['images']) <= 4
    assert any(im['name'] == 'P03_plosive_affricate.png' for im in bundle['images'])
    export_bundle(bundle, tmp_path)
    assert json.loads((tmp_path/'measurements.json').read_text(encoding='utf-8'))['reference'] is None
    s = pa.syllables[0]
    assert s['consonant']['vot_ms'] > 80
    assert len(s['vowel']['F1_hz']) == 11
    assert len(s['tone']['contour_degree']) == 21
    expected = f0_pipeline.process_syllables(pa.track, [(pa.aln.syllables[0].t0, s['voicing_end_s'])], *pa.f0_range)[0]
    assert s['tone']['chao'] == expected['chao']
    from app.scoring.rules import analyze_user_curve
    from app.scoring.provider import ProviderResult, SyllableEval
    provider = ProviderResult('test', syllables=[SyllableEval('爬', 'pa2')])
    curve = analyze_user_curve('', provider, {'fLo':pa.f0_range[0], 'fHi':pa.f0_range[1]}, None, measured=pa, track=pa.track)
    assert curve['segments'][0]['user'] == s['_tone_segment']
    assert curve['segments'][0]['reference'] is None


def test_leading_silence_preserves_vot(pa):
    rec = deepcopy(pa.rec)
    offset = .30
    rec.x = np.concatenate([np.zeros(round(offset*SR)), rec.x])
    rec.aln.duration += offset
    for s in rec.aln.syllables:
        s.t0 += offset; s.t1 += offset
        for p in s.phones: p.t0 += offset; p.t1 += offset
    result = analyze(rec)
    assert result.syllables[0]['consonant']['vot_ms'] == pytest.approx(pa.syllables[0]['consonant']['vot_ms'], abs=8)


def synthetic(prevoiced=False, silence=False):
    t = np.arange(SR) / SR
    rng = np.random.default_rng(42)
    voice_start = .25 if prevoiced else .48
    x = .16*np.sin(2*np.pi*130*t)*(t >= voice_start)*(t < .9)
    burst = (t >= .40) & (t < .405)
    x += .6*rng.normal(size=len(t))*burst
    if not prevoiced: x += .06*rng.normal(size=len(t))*(t >= .405)*(t < voice_start)
    if silence: x[:] = 0
    aln = Alignment('synthetic.wav', 'test', 1., [SyllableSeg('爸', 'ba4', .20, .90,
        [PhoneSeg('b', 'initial', .20, .45), PhoneSeg('a', 'final', .45, .90)])])
    return Recording(x, aln, signal_quality=QUALITY)


def test_prevoicing_after_leading_silence():
    a = analyze(synthetic(prevoiced=True))
    c = a.syllables[0]['consonant']
    assert c['release_s'] == pytest.approx(.40, abs=.015)
    assert c['prevoiced'] is True
    assert c['vot_ms'] < -100


def test_affricate_events_follow_acoustic_order():
    name = 'cha2_FV1.wav'
    aln = load_alignment(CORPUS/'对齐结果/alignment.json')[name]
    a = analyze(load_recording(CORPUS/'样本/FV1'/name, aln))
    c = a.syllables[0]['consonant']
    assert c['release_s'] < c['frication_end_s'] < c['voicing_onset_s']
    assert c['vot_ms'] > c['frication_ms']


def test_silence_has_null_measurements():
    a = analyze(synthetic(silence=True))
    s = a.syllables[0]
    assert s['consonant']['vot_ms'] is None
    assert not s['tone']['can_diagnose']
    assert s['vowel']['mid_hz'] == [None]*4
    assert s['vowel']['steady_hz'] == s['vowel']['steady_bandwidth_hz'] == [None]*4
    assert s['vowel']['B1_hz'] == [None]*11
    assert len(s['tone']['contour_degree']) == 21
    json.dumps(to_json(a), allow_nan=False)


def test_four_formants_and_bandwidths_are_reported(pa):
    vowel = pa.syllables[0]['vowel']
    assert pa.formants.shape[0] == pa.bandwidths.shape[0] == 4
    for key in ('F1_hz', 'F2_hz', 'F3_hz', 'F4_hz', 'B1_hz', 'B2_hz', 'B3_hz', 'B4_hz'):
        assert len(vowel[key]) == 11
    for key in ('mid_hz', 'bandwidth_mid_hz', 'steady_hz', 'steady_bandwidth_hz'):
        assert len(vowel[key]) == 4
    assert all(len(reasons) == 4 for reasons in vowel['sample_reasons'])
    assert vowel['steady_hz'] == sorted(vowel['steady_hz'])
    low, high = formant_core.BANDWIDTH_RANGE_HZ
    reported = pa.bandwidths[np.isfinite(pa.bandwidths)]
    assert reported.size and ((reported >= low) & (reported <= high)).all()
    # 带宽只在对应共振峰有效的帧上报告
    assert not (np.isfinite(pa.bandwidths) & ~np.isfinite(pa.formants)).any()
    assert vowel['steady_bandwidth_hz'][0] is not None
    metadata = build_bundle(pa, goal='tone')['measurements']['metadata']
    assert metadata['formant_parameters']['BANDWIDTH_RANGE_HZ'] == (low, high)
    assert 'bandwidth_null' in metadata


@pytest.fixture(scope='module')
def ai4():
    aln = load_alignment(CORPUS / '对齐结果' / 'alignment.json')['ai4_FV1.wav']
    return analyze(load_recording(CORPUS / '样本' / 'FV1' / aln.file, aln))


def test_final_trajectory_tracks_diphthong_glide(ai4):
    """韵母区间滑动轨迹（vowel.trajectory_hz）：取未平滑轨迹按有效帧跨度等时
    采样（与参考语料 speakers.json 同口径）。ai 的滑动语义 = F1 下降、F2 上升，
    起止点齐备；平滑轨迹会滞后快速滑移，不得用于轨迹采样。"""
    s = ai4.syllables[0]
    traj = s['vowel']['trajectory_hz']
    assert traj is not None and traj['t'][0] == 0.0 and traj['t'][-1] == 1.0
    assert traj['t'] == sorted(traj['t']) and len(traj['F1_hz']) == 11
    pairs = [(f1, f2) for f1, f2 in zip(traj['F1_hz'], traj['F2_hz']) if None not in (f1, f2)]
    assert len(pairs) >= 9
    assert pairs[-1][0] < pairs[0][0]   # a → i：F1 下降
    assert pairs[-1][1] > pairs[0][1]   # a → i：F2 上升


def test_formant_feature_frames_carry_f4_and_bandwidths(pa, tmp_path):
    path = tmp_path/'a.wav'
    wav(path, pa.rec.x)
    voiced = [frame for frame in analysis.extract_formants(path).frames if 'f1' in frame]
    assert voiced
    middle = voiced[len(voiced)//3:2*len(voiced)//3]
    assert all('f3' in frame and 'f4' in frame for frame in middle)
    low, high = formant_core.BANDWIDTH_RANGE_HZ
    bandwidths = [frame[f'b{k}'] for frame in voiced for k in range(1, 5) if f'b{k}' in frame]
    assert bandwidths and all(low <= value <= high for value in bandwidths)


def test_absent_nasal_coda_is_not_invented():
    rec = synthetic()
    rec.aln.syllables[0].phones[-1].label = 'an'
    a = analyze(rec)
    coda = a.syllables[0]['nasal_coda']
    assert coda['detected'] is False
    assert 'murmur_ms' not in coda
    assert coda['F2_before_murmur_hz'] is None
    assert a.syllables[0]['reliability']['nasal_coda'] is False


def test_low_rate_bandwidth_and_explicit_reference(pa, tmp_path):
    from scipy.signal import resample_poly
    path = tmp_path/'low.wav'
    wav(path, resample_poly(pa.rec.x, 160, 441), rate=16000)
    low = analyze(load_recording(path, deepcopy(pa.aln)))
    assert low.rec.source_sample_rate == 16000
    assert low.bandwidth_hz == 7600
    bundle = build_bundle(pa, low, goal='tone')
    assert bundle['measurements']['reference'] is not None
    assert bundle['measurements']['comparison']['same_spectral_band'] is False
    assert bundle['images']


def test_comparison_gates(pa):
    ref = deepcopy(pa)
    ref.sex = 'male' if pa.sex == 'female' else 'female'
    result = compare(pa, ref)['syllables'][0]
    assert all(p['difference'] is None for p in result['vowel_mid_hz'])
    assert all(p['difference'] is None for p in result['vowel_steady_bandwidth_hz'])
    assert result['tone']['mean_abs_degree_diff'] is None  # 高度差使用个人标定音域
    same = compare(pa, deepcopy(pa))['syllables'][0]
    assert [p['difference'] for p in same['vowel_steady_hz']] == [0]*4
    assert [p['can_use'] for p in same['vowel_steady_bandwidth_hz']] == [True]*4
    ref.syllables[0]['symbol'] = 'ba4'
    assert compare(pa, ref)['syllables'][0]['consonant']['vot_ms']['can_use'] is False
    ref.syllables.append(deepcopy(ref.syllables[0]))
    assert compare(pa, ref)['available'] is False


def test_two_syllables_have_prosody(pa):
    rec = deepcopy(pa.rec)
    offset = len(rec.x)/SR + .2
    second = deepcopy(rec.aln.syllables[0])
    second.t0 += offset; second.t1 += offset
    for p in second.phones: p.t0 += offset; p.t1 += offset
    rec.x = np.concatenate([rec.x, np.zeros(round(.2*SR)), rec.x])
    rec.aln.syllables.append(second)
    rec.aln.duration = len(rec.x)/SR
    a = analyze(rec)
    bundle = build_bundle(a, goal='tone')
    assert any(im['name'] == 'P01_overview_prosody.png' for im in bundle['images'])
    assert len(bundle['measurements']['learner']['boundaries']) == 1
    assert sum(s['duration_share'] for s in a.syllables) == pytest.approx(1., abs=.002)


def _sustained_recording(formants, seconds=2.5):
    """合成持续元音（声门脉冲串过四组二阶谐振器）包装为带韵母对齐的 Recording。"""
    from scipy.signal import lfilter
    sr = SR
    n = int(seconds * sr)
    src = np.zeros(n)
    src[::int(round(sr / 130.0))] = 1.0
    x = np.zeros(n)
    for freq, bw in zip(formants, (70., 90., 120., 150.)):
        r = np.exp(-np.pi * bw / sr)
        theta = 2 * np.pi * freq / sr
        x += lfilter([1 - r], [1, -2 * r * np.cos(theta), r * r], src)
    x = .3 * x / np.max(np.abs(x))
    aln = Alignment('synthetic.wav', 'test', seconds,
                    [SyllableSeg('元', 'yuan1', .05, seconds - .05,
                                 [PhoneSeg('_v', 'initial', .05, .1),
                                  PhoneSeg('a', 'final', .1, seconds - .05)])])
    return Recording(x, aln, signal_quality=QUALITY)


def test_personal_vowel_space_anchor_entry():
    """对齐语料入口：每元音两条合成持续元音 → personal-anchors-v3 结构。"""
    recordings = {}
    for vowel, formants in [('i', (300., 2300., 3000., 3800.)),
                            ('u', (400., 1000., 2400., 3400.)),
                            ('a', (800., 1300., 2600., 3600.)),
                            ('ü', (300., 1700., 2400., 3400.))]:
        rec = _sustained_recording(formants)
        recordings[vowel] = [rec, deepcopy(rec)]
    space = calibrate_vowel_space(recordings)
    assert space['algorithmVersion'] == 'personal-anchors-v4'
    assert 4500 <= space['speaker_max_formant'] <= 5500   # 合成基频 130 Hz → 男声上限
    anchors = space['anchors']
    assert anchors['a']['f1Median'] > anchors['i']['f1Median']
    assert anchors['i']['f2Median'] > anchors['u']['f2Median']
    for vowel in ('a', 'i', 'u', 'ü'):
        entry = anchors[vowel]
        assert entry['f4Median'] > entry['f3Median'] > entry['f2Median'] > entry['f1Median']
        assert entry['nSamples'] == 2 and len(entry['takes']) == 2
        assert entry['dispersion']['nEffective'] == 2
        assert all(entry[f'{k}Std'] == 0.0 for k in ('f1', 'f2', 'f3', 'f4'))  # 同一条录音 ×2
    assert set(space['global']) == {'mean1', 'std1', 'mean2', 'std2',
                                    'mean3', 'std3', 'mean4', 'std4'}
    assert space['global']['std1'] > 0
    # 个人结构经登记边界换算得到参考发音人 v2
    from app.acoustics.pronunciation_figures.vowel_space import reference_speaker_v2
    v2 = reference_speaker_v2(space)
    for vowel in ('a', 'i', 'u', 'ü'):
        assert v2[vowel]['f1Mean'] == anchors[vowel]['f1Median']
        assert v2[vowel]['nSamples'] == 2
    assert v2['overall']['f1Mean'] == space['global']['mean1']
    name = 'xiao1_FV1.wav'
    alignments = load_alignment(CORPUS/'对齐结果/alignment.json')
    sample = analyze(load_recording(CORPUS/'样本/FV1'/name, alignments[name],
                                    vowel_norm=space, formant_ceiling_hz=space['speaker_max_formant'],
                                    signal_quality=QUALITY))
    # 个人标定上限作为测量上限寻优的基础（±500 Hz）
    assert abs(sample.formant_ceiling - space['speaker_max_formant']) <= 500
    assert sample.syllables[0]['vowel']['mid_z'] is not None
    assert any(image['name'] == 'P02_tone_vowel_norm.png' for image in build_bundle(sample)['images'])


def test_affricate_and_nasal_boundaries():
    alignments = load_alignment(CORPUS/'对齐结果/alignment.json')
    ca = analyze(load_recording(CORPUS/'样本/FV1/ca1_FV1.wav', alignments['ca1_FV1.wav']))
    c = ca.syllables[0]['consonant']
    assert .14 <= c['voicing_onset_s'] <= .17
    assert c['frication_end_s'] < c['voicing_onset_s']
    assert c['spectrum']['peak_hz'] > 3000
    assert all(key in c['spectrum'] for key in ('sd_hz', 'skewness', 'kurtosis'))
    an = analyze(load_recording(CORPUS/'样本/FV1/an1_FV1.wav', alignments['an1_FV1.wav']))
    nasal = an.syllables[0]['nasal_coda']
    assert nasal['murmur_ms'] > 200
    assert nasal['F2_change_hz'] is not None
    paired = compare(an, deepcopy(an))['syllables'][0]['nasal_coda']
    assert 'F4_change_hz' in paired and paired['F3_change_hz']['can_use'] is False


def test_phone_timestamps_survive_provider_and_cache():
    from app.detection.usecases import _provider_payload, _provider_from_cache
    xml = '''<xml><rec_paper><read_word total_score="90"><word content="爸" symbol="ba4" beg_pos="10" end_pos="60">
    <syll content="爸" symbol="ba4" beg_pos="10" end_pos="60"><phone content="b" is_yun="0" beg_pos="10" end_pos="20" perr_msg="0"/>
    <phone content="a" is_yun="1" beg_pos="20" end_pos="60" perr_msg="0"/></syll></word></read_word></rec_paper></xml>'''
    provider = _result_from_parsed(parse_full(xml))
    cached = _provider_from_cache(_provider_payload(provider))
    aln = alignment_from_provider(cached, 'test.wav', 1.)
    assert aln.syllables[0].initial.t0 == .1
    assert aln.syllables[0].final.t1 == .6
    provider.syllables[0].detail['phones'][0]['begPos'] = None
    with pytest.raises(ValueError, match='时间戳'):
        alignment_from_provider(provider, 'test.wav', 1.)


def test_pipeline_persists_evidence_and_cache_keeps_boundaries(pa, tmp_path, monkeypatch):
    import base64
    import datetime
    from types import SimpleNamespace
    from unittest.mock import Mock
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app import config, models_registry  # noqa: F401
    from app.db import Base, JSONText, now
    from app.acoustics.models import AudioRow
    from app.content.models import LevelRow
    from app.identity.models import UserRow
    from app.detection.models import PronunciationAdviceRow, RecordingRow
    from app.detection import usecases
    from app.scoring.models import PitchRangeRow
    from app.scoring.provider import ProviderResult, SyllableEval
    from app.api.schemas import AssessmentResult
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(usecases, 'get_session', sessions)
    advice = usecases.pronunciation_advice
    monkeypatch.setattr(advice, 'get_session', sessions)
    monkeypatch.setattr(advice, 'configured', lambda: True)
    monkeypatch.setattr(config, 'PROVIDER_VERSION', 'xfyun-ise-1.0')
    path = tmp_path/'learner.wav'
    wav(path, pa.rec.x)
    monkeypatch.setattr(usecases, 'audio_path', lambda audio: path)
    syll = pa.aln.syllables[0]
    prov = ProviderResult(config.PROVIDER_VERSION, overall_score=60.0,
                          syllables=[SyllableEval(
        text=syll.text, pinyin=syll.symbol, t0=syll.t0, t1=syll.t1, tone_value=syll.tone,
        tone_ok=False,
        detail={'phones':[{'content':p.label, 'part':p.part, 'begPos':p.t0*100, 'endPos':p.t1*100,
                           'perrMsg': 2 if p.part == 'final' else 0} for p in syll.phones]})])
    evaluate = Mock(return_value=prov)
    monkeypatch.setattr(usecases.scoring_uc, 'get_provider', lambda: SimpleNamespace(evaluate=evaluate))
    extract = Mock(wraps=f0_pipeline.extract_track)
    monkeypatch.setattr(f0_pipeline, 'extract_track', extract)
    waiting = Mock()
    monkeypatch.setattr(advice, 'enqueue', waiting)
    with sessions() as db:
        db.add(UserRow(id='user', username='user', password_hash='unused', created_at=now()))
        db.add(LevelRow(id='level', order=1, layer='initial', zone='initial', published=True, created_at=now(), updated_at=now(),
                        target_sound='p',
                        content=JSONText.dump({'detection':{'evaluationText':syll.text, 'evaluationPinyin':syll.symbol}})))
        db.add(AudioRow(id='audio', user_id='user', purpose='recording', storage_path='unused', duration_sec=pa.duration,
                        pcm_sha256='testhash', created_at=now()))
        db.add(PitchRangeRow(id='range', user_id='user', kind='submission_snapshot', f_lo=pa.f0_range[0], f_hi=pa.f0_range[1],
               algorithm_version='test', created_from=JSONText.dump({'kind':'recording_adaptive'}), created_at=now()))
        for i in range(2):
            db.add(RecordingRow(id=f'rec{i}', user_id='user', audio_id='audio', level_id='level',
                   submission_id=f'sub{i}', submission_payload_hash=f'hash{i}', status='processing',
                   deadline_at=now()+datetime.timedelta(minutes=1), range_snapshot_id='range', created_at=now()))
        db.commit()
    for i in range(2):
        usecases.run_pipeline(f'rec{i}')
        with sessions() as db:
            assert db.get(RecordingRow, f'rec{i}').status == 'completed'
            assert db.get(PronunciationAdviceRow, f'rec{i}').status == 'pending'
            result = JSONText.load(db.get(RecordingRow, f'rec{i}').result_payload)
            AssessmentResult.model_validate(result)
            assert result['llmStatus'] == 'pending'
            evidence = result['pronunciationEvidence']
            assert evidence['status'] == 'ready'
            assert evidence['measurements']['reference'] is None
            # llm_input 即在线链路的实际输入：系统提示词、context 与面板快照随证据下发
            assert evidence['llm_input']['system'] == advice.SYSTEM_PROMPT
            assert evidence['llm_input']['context']['syllables']
            assert evidence['llm_input']['audio'] == {'format': 'wav'}
            assert base64.b64decode(evidence['llm_input']['image']['data_url'].split(',', 1)[1]).startswith(b'\x89PNG')
            # 页面图库 = 实际发送清单（面板在前、类别图随后）；initial/p 关 → P01+P03
            assert evidence['llm_input']['imageNames'] == evidence['llm_input']['context']['figureImages']
            assert evidence['llm_input']['imageNames'] == [
                'advice_panels.png', 'P01_overview_prosody.png', 'P03_plosive_affricate.png']
            assert [image['name'] for image in evidence['images']] == evidence['llm_input']['imageNames']
            assert base64.b64decode(evidence['images'][1]['data_url'].split(',', 1)[1]).startswith(b'\x89PNG')
            assert result['curve']['segments'][0]['user']['chao'] == evidence['measurements']['learner']['syllables'][0]['tone']['chao']
    assert evaluate.call_count == 1
    assert extract.call_count == 2  # 每次录音提取一次 F0，缓存保留音素边界
    assert waiting.call_count == 2
    steps = [{'phenomenon': 'p', 'possibleCause': 'c', 'cue': 'u', 'practice': 'r'}] * 4
    mock_model = Mock(return_value={
        's0_tone': {'status': 'unable_to_assess', 'reasonCode': 'insufficient_evidence'},
        'script': {'steps': steps}})
    monkeypatch.setattr(advice, 'chat_json', mock_model)
    advice._run(*waiting.call_args.args)
    assert mock_model.call_args.kwargs['images'][0].startswith(b'\x89PNG')
    with sessions() as db:
        row = db.get(PronunciationAdviceRow, 'rec1')
        assert row.status == 'ready'
        assert row.script_status == 'ready'
        stored = JSONText.load(row.script)
        assert len(stored) == 4 and all(s['wordingSource'] == 'llm' for s in stored)
        assert JSONText.load(row.items)[0]['reasonCode'] == 'insufficient_evidence'
    # 话术结构畸形：建议 ready 而话术独立降级
    mock_model = Mock(return_value={
        's0_tone': {'status': 'unable_to_assess', 'reasonCode': 'insufficient_evidence'},
        'script': {'steps': [{'phenomenon': 'x'}]}})
    monkeypatch.setattr(advice, 'chat_json', mock_model)
    advice._run(*waiting.call_args_list[0].args)
    with sessions() as db:
        row = db.get(PronunciationAdviceRow, 'rec0')
        assert row.status == 'ready'
        assert row.script_status == 'unavailable'
        assert JSONText.load(row.script) is None
    engine.dispose()


def test_high_score_skip_thresholds():
    from app.detection import pronunciation_advice as advice
    assert advice.high_score({'overall': 85.0, 'phone': None, 'tone': None})
    assert advice.high_score({'overall': 92.5, 'phone': 90.0, 'tone': 88.0})
    assert not advice.high_score({'overall': 84.9, 'phone': None, 'tone': None})
    assert not advice.high_score({'overall': None, 'phone': 90.0, 'tone': 90.0})
    assert not advice.high_score(None)


def test_script_steps_validation():
    from app.detection import pronunciation_advice as advice
    good = [{'phenomenon': 'a', 'possibleCause': 'b', 'cue': 'c', 'practice': 'd'}] * 4
    expected = [{**s, 'wordingSource': 'llm'} for s in good]
    assert advice._script_steps({'script': {'steps': good}}) == expected
    assert advice._script_steps({'script': {'steps': good[:3]}}) is None
    assert advice._script_steps({}) is None
    empty_practice = [{**good[0], 'practice': ''}] + good[1:]
    assert advice._script_steps({'script': {'steps': empty_practice}}) is None


def test_target_kinds_maps_sound_type(monkeypatch):
    """图像类别按关卡目标声音类型映射；不可用的类别自动略过。"""
    from app.acoustics.pronunciation_figures import render as figures_render
    all_kinds = ["overview", "tone_vowel", "plosive", "sibilant", "nasal", "approximant"]
    monkeypatch.setattr(figures_render, "available_kinds", lambda a: list(all_kinds))
    select = figures_render.target_kinds
    assert select(None, "p", "initial") == ["overview", "plosive"]
    assert select(None, "z", "initial") == ["overview", "plosive", "sibilant"]
    assert select(None, "s", "initial") == ["overview", "sibilant"]
    assert select(None, "m", "initial") == ["overview", "nasal"]
    assert select(None, "l", "initial") == ["overview", "approximant"]
    assert select(None, "an", "final") == ["overview", "tone_vowel", "nasal"]
    assert select(None, None, "tone") == ["overview", "tone_vowel"]
    assert select(None, "ma", "syllable") == all_kinds          # 整音练习发全部适用图
    monkeypatch.setattr(figures_render, "available_kinds", lambda a: ["overview", "tone_vowel"])
    assert select(None, "p", "initial") == ["overview"]          # 类别图不可用时不硬凑


def _tone_frame(t, degree=None, intensity_db=None):
    return {"t": t, "degree": degree, "hz": None, "intensityDb": intensity_db}


def test_bridge_runs_bridges_short_voiced_gap():
    from app.acoustics.pronunciation_figures.render import _bridge_runs
    frames = [_tone_frame(0.00, 4.0, 80),
              *[_tone_frame(0.01 + k * .01, None, 72 - k) for k in range(4)],
              _tone_frame(0.05, 3.4, 79)]
    bridged, bands = _bridge_runs(frames, "degree")
    assert bands == []
    assert len(bridged) == 1
    pts = bridged[0]
    assert pts[0] == (0.0, 4.0) and pts[-1] == (0.05, 3.4)
    assert len(pts) == 6  # 两锚点 + 4 补点
    assert pts[1][1] == pytest.approx(4.0 + (3.4 - 4.0) / 5)


def test_bridge_runs_keeps_silent_and_long_gaps_open():
    from app.acoustics.pronunciation_figures.render import _bridge_runs
    # 短但强度跌出峰值 −22dB：不桥接，进标注带
    silent = [_tone_frame(0.0, 4.0, 80),
              _tone_frame(0.01, None, 50), _tone_frame(0.02, None, 48),
              _tone_frame(0.03, 3.6, 79)]
    bridged, bands = _bridge_runs(silent, "degree")
    assert bridged == [] and bands == [(0.0, 0.03)]
    # 声但超窗（锚点距 > 0.12s）：不桥接，进标注带
    long = [_tone_frame(0.0, 4.0, 80),
            *[_tone_frame(0.01 + k * .01, None, 70) for k in range(14)],
            _tone_frame(0.15, 3.6, 79)]
    bridged, bands = _bridge_runs(long, "degree")
    assert bridged == [] and bands == [(0.0, 0.15)]


def test_bridge_runs_ignores_edge_gaps_and_missing_intensity():
    from app.acoustics.pronunciation_figures.render import _bridge_runs
    # 缺口缺强度读数：不可判定，不桥接
    no_intensity = [_tone_frame(0.0, 4.0, 80),
                    _tone_frame(0.01, None, 72), _tone_frame(0.02, None, None),
                    _tone_frame(0.03, 3.6, 79)]
    bridged, bands = _bridge_runs(no_intensity, "degree")
    assert bridged == [] and bands == [(0.0, 0.03)]
    # 首尾缺口无双侧锚点：既不桥接也不标带
    edges = [_tone_frame(0.0, None, 70), _tone_frame(0.01, None, 70),
             _tone_frame(0.02, 4.0, 80), _tone_frame(0.03, None, 70)]
    bridged, bands = _bridge_runs(edges, "degree")
    assert bridged == [] and bands == []


def test_bridge_options_match_f0_pipeline_rescue_constants():
    # 显示层桥接常量与分析侧救援常量绑定，防止两处静默漂移
    from app.acoustics.pronunciation_figures import render
    assert render.BRIDGE_WINDOW_SEC == pytest.approx(
        f0_pipeline.RESCUE_INTERNAL_MAX_FRAMES * f0_pipeline.HOP_SEC)
    assert render.BRIDGE_PEAK_DROP_DB == f0_pipeline.RESCUE_PEAK_DROP_DB
