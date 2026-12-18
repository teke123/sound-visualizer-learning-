"""共振峰测量核心：默认上限、带宽取值范围、整条轨迹的提取，
以及「只有核心模块调用 Praat 提取共振峰」的约束。语料样本同时用于批处理线的运行检查。"""
import ast
from pathlib import Path

import numpy as np
import pytest

from app.acoustics import formants
from app.acoustics.imagery import common, generate_all

APP_DIR = Path(formants.__file__).resolve().parent.parent
CORPUS = APP_DIR.parent.parent / 'docs' / '声学图像提取'


def test_default_ceiling_follows_median_f0():
    assert formants.default_ceiling(164.9) == formants.CEILING_MALE_HZ
    assert formants.default_ceiling(165.0) == formants.CEILING_FEMALE_HZ


def test_bandwidth_plausible_accepts_only_the_configured_range():
    low, high = formants.BANDWIDTH_RANGE_HZ
    values = np.array([np.nan, low - 1.0, low, 250.0, high, high + 1.0])
    assert formants.bandwidth_plausible(values).tolist() == [False, False, True, True, True, False]


def test_extract_reports_four_formants_and_bandwidths_on_one_grid():
    name = 'a1_FV1.wav'
    aln = common.load_alignment(CORPUS / '对齐结果' / 'alignment.json')[name]
    x, sr = common.read_mono(CORPUS / '样本' / 'FV1' / name)
    track = formants.extract(common.to_sound(x, sr), formants.CEILING_FEMALE_HZ)
    assert track.freqs.shape == track.bandwidths.shape == (formants.N_FORMANTS, len(track.times))
    assert track.first_time == track.times[0]
    assert track.time_step == pytest.approx(formants.TIME_STEP)
    final = aln.syllables[0].final
    core = (track.times >= final.t0 + .3 * final.duration) & (track.times <= final.t0 + .7 * final.duration)
    assert core.sum() >= 5
    freqs = track.freqs[:, core]
    assert np.isfinite(freqs).all()
    assert (np.diff(freqs, axis=0) > 0).all()          # F1 < F2 < F3 < F4
    assert (freqs[-1] < formants.CEILING_FEMALE_HZ).all()
    assert formants.bandwidth_plausible(track.bandwidths[:, core]).mean() > .5


def test_only_the_core_module_calls_praat_for_formants():
    def direct_call_lines(tree: ast.AST, core_aliases: set[str]):
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr == 'to_formant_burg'
                    and not (isinstance(func.value, ast.Name) and func.value.id in core_aliases)):
                yield node.lineno
            elif (isinstance(func, ast.Name) and func.id == 'call' and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant) and node.args[1].value == 'To Formant (burg)'):
                yield node.lineno

    callers = {}
    for path in sorted(APP_DIR.rglob('*.py')):
        if path == Path(formants.__file__):
            continue
        tree = ast.parse(path.read_text(encoding='utf-8'))
        aliases = {item.asname or item.name for item in ast.walk(tree)
                   if isinstance(item, ast.ImportFrom) and item.module == 'app.acoustics'
                   for item in item.names if item.name == 'formants'}
        lines = list(direct_call_lines(tree, aliases))
        if lines:
            callers[path.relative_to(APP_DIR).as_posix()] = lines
    assert callers == {}


def test_f3f4_score_prefers_stable_f3_f4_tracking():
    steady = np.vstack([np.full(20, 300.0), np.full(20, 1200.0),
                        np.full(20, 2500.0), np.full(20, 3400.0)])
    drifting = np.vstack([np.full(20, 300.0), np.full(20, 1200.0),
                          np.linspace(2300.0, 2900.0, 20), np.linspace(3100.0, 3900.0, 20)])
    assert formants.f3f4_score(steady) == pytest.approx(0.0, abs=1e-12)
    assert formants.f3f4_score(drifting) > formants.f3f4_score(steady)


def test_select_ceiling_returns_second_criterion_annotation():
    name = 'a1_FV1.wav'
    aln = common.load_alignment(CORPUS / '对齐结果' / 'alignment.json')[name]
    x, sr = common.read_mono(CORPUS / '样本' / 'FV1' / name)
    snd = common.to_sound(x, sr)
    burg = formants.burg_cache(snd)
    times = np.asarray(formants.to_formant_burg(snd, formants.CEILING_FEMALE_HZ).xs(), dtype=float)
    final = aln.syllables[0].final
    frames = (times >= final.t0 + .3 * final.duration) & (times <= final.t0 + .7 * final.duration)
    chosen, scores, warning, criteria = formants.select_ceiling(
        burg, times, frames, formants.CEILING_FEMALE_HZ, final.label,
        vowel_window=formants.vowel_expected_window('female', final.label))
    assert warning is None and scores
    assert criteria in {'f3f4_agree', 'topology'}
    assert any(score is not None for score in scores.values())


def test_vowel_expected_window_maps_labels_and_genders():
    assert formants.vowel_expected_window('female', 'i') == (200, 450, 2300, 3400)
    assert formants.vowel_expected_window('male', 'i') == (200, 400, 1700, 2800)
    assert formants.vowel_expected_window('female', 'ü') == formants.EXPECTED_FORMANT_HZ['F']['v']
    assert formants.vowel_expected_window('female', 'ai') is None    # 复合韵母无期望范围
    assert formants.vowel_expected_window('female', 'an') is None    # 鼻韵尾无期望范围
    assert formants.vowel_expected_window('unknown', 'a') is None


def _collapsed_style_burg(ceiling):
    """女声 [i] 两种候选形态：上限 ≤5750 时 F2 塌缩（轨迹完美平滑、B2 巨宽），
    6000 才锁定真实 F2（带自然波动）。"""
    n = 100
    if ceiling < 6000.0:
        freqs = np.vstack([np.full(n, 300.0), np.full(n, 2100.0),
                           np.full(n, 3050.0), np.full(n, 3800.0)])
        bands = np.vstack([np.full(n, 60.0), np.full(n, 1200.0),
                           np.full(n, 150.0), np.full(n, 180.0)])
    else:
        freqs = np.vstack([np.full(n, 300.0), 2950.0 + np.linspace(-20.0, 20.0, n),
                           np.full(n, 3200.0), np.full(n, 3850.0)])
        bands = np.vstack([np.full(n, 60.0), np.full(n, 200.0),
                           np.full(n, 150.0), np.full(n, 180.0)])
    return freqs, bands


def test_select_ceiling_rejects_collapsed_f2_candidate():
    """F2 带宽可信性拒绝：塌缩解即使轨迹平滑度更优也不得选中。"""
    times = np.linspace(0.0, 0.5, 100)
    frames = np.ones(100, dtype=bool)
    chosen, scores, warning, criteria = formants.select_ceiling(
        _collapsed_style_burg, times, frames, 5500.0, 'yi1')
    assert chosen == 6000.0
    assert warning is None
    assert scores[5000.0] is None and scores[5500.0] is None
    assert scores[6000.0] is not None
    assert criteria in {'f3f4_agree', 'topology'}


def test_select_ceiling_gates_on_expected_vowel_window():
    """已知目标元音时：F2 出期望范围的候选全部落选，窗内候选取平滑度最优。"""
    times = np.linspace(0.0, 0.5, 100)
    frames = np.ones(100, dtype=bool)
    window = formants.vowel_expected_window('female', 'i')
    assert window == (200, 450, 2300, 3400)

    def burg(ceiling):
        freqs, bands = _collapsed_style_burg(ceiling)
        if ceiling < 6000.0:
            freqs = freqs.copy()
            bands = bands.copy()
            freqs[1] = 1000.0   # /u/ 方向的真实解，但本 token 是 [i]
            bands[1] = 200.0    # 带宽可信：只能靠期望范围门控拒绝
        return freqs, bands

    chosen, scores, warning, _ = formants.select_ceiling(
        burg, times, frames, 5500.0, 'yi1', vowel_window=window)
    assert chosen == 6000.0
    assert all(score is None for c, score in scores.items() if c != 6000.0)


def test_select_ceiling_falls_back_to_default_when_window_blocks_everything():
    """无任何候选落入期望范围时回退默认上限并给出告警。"""
    times = np.linspace(0.0, 0.5, 100)
    frames = np.ones(100, dtype=bool)

    def burg(ceiling):
        freqs, bands = _collapsed_style_burg(6000.0)   # F2 2950 恒在窗外
        return freqs, bands

    chosen, scores, warning, criteria = formants.select_ceiling(
        burg, times, frames, 5500.0, 'yi1', vowel_window=(200, 450, 2300, 2600))
    assert chosen == 5500.0 and criteria == 'default'
    assert warning is not None and 'yi1' in warning
    assert all(score is None for score in scores.values())


@pytest.mark.parametrize(('name', 'modules'), [
    ('ca1_FV1.wav', ('formants', 'obstruents', 'phonation')),   # 塞擦音：辅音过渡用 15 ms 窗提取
    ('an1_FV1.wav', ('formants', 'sonorants', 'phonation')),    # 鼻韵尾：鼻音段 B1 取自核心轨迹
])
def test_batch_modules_run_through_the_core(tmp_path, name, modules):
    alignments = common.load_alignment(CORPUS / '对齐结果' / 'alignment.json')
    x, sr = common.read_mono(CORPUS / '样本' / 'FV1' / name)
    results = generate_all(x, sr, alignments[name], tmp_path, modules=modules)
    errors = {module: res['error'] for module, res in results.items() if 'error' in res}
    assert errors == {}
    assert all(res['tables'] for res in results.values())
