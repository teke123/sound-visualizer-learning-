"""发声质量指标测量测试：合成谐波/噪声信号（LCG 确定性伪噪声口径），验证
各指标的方向性与量级——等幅谐波高周期性且校正谐波差为正、气声噪声压低
HNR/CPP、衰减谐波谱倾斜更负、静音返回 None、区间选取正确等。

直接运行：backend/.venv/Scripts/python.exe -I test_voice_quality.py（离线，无网络）。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from app.acoustics import voice_quality as vq  # noqa: E402

SR = 44100
DURATION = 1.0
F0 = 200.0
FORMANTS = vq.VqFormants(f1=500, b1=90, f2=1500, b2=110, f3=2500, b3=170)


def lcg_noise(count: int, seed: int, amplitude: float) -> np.ndarray:
    """确定性伪噪声（Numerical Recipes LCG）：与前端 TS 逐值一致
    （1664525·x + 1013904223 mod 2³² 在双精度浮点内可精确表示）。"""
    out = np.empty(count)
    x = np.uint32(seed)
    for i in range(count):
        x = np.uint32((1664525 * int(x) + 1013904223) % 4294967296)
        out[i] = amplitude * ((int(x) / 4294967296.0) * 2 - 1)
    return out


def synth(harmonic_amp, noise_amp: float = 0.0, seed: int = 20260101) -> np.ndarray:
    """合成谐波信号（float32 口径，与前端 Float32Array 一致）。"""
    t = np.arange(int(DURATION * SR)) / SR
    x = np.zeros_like(t)
    for n in range(1, 11):
        x += harmonic_amp(n) * np.sin(2 * np.pi * F0 * n * t)
    if noise_amp > 0:
        x = x + lcg_noise(len(t), seed, noise_amp)
    return x.astype(np.float32)


def f0_trajectory():
    times = np.arange(0.0, DURATION, 0.01)
    hz = np.full_like(times, F0)
    return times, hz


def measure(x: np.ndarray, **kw) -> vq.VoiceQualityResult:
    times, hz = f0_trajectory()
    return vq.measure_voice_quality(x.astype(np.float64), SR, times, hz, FORMANTS, **kw)


def flat() -> np.ndarray:
    return synth(lambda n: 0.3)


def breathy() -> np.ndarray:
    return synth(lambda n: 0.5 / n, noise_amp=0.1)


def decaying() -> np.ndarray:
    return synth(lambda n: 0.5 / (n * n))


# ---------------- 方向性与量级 ----------------

def test_flat_harmonics_high_periodicity_and_positive_corrected_diffs():
    res = measure(flat())
    assert res.voiced_frames == 40
    assert res.f0_median_hz == 200.0
    assert res.hnr_db >= 25
    assert res.cpp_db >= 25
    assert res.h1_star_minus_h2_star_db > 0        # 等幅谐波 → 校正去除共振峰增益差后为正
    assert res.h1_star_minus_a1_star_db > 0
    assert res.spectral_tilt_db_per_khz < 0


def test_breathy_signal_directionality():
    clean = measure(flat())
    airy = measure(breathy())
    assert clean.hnr_db - airy.hnr_db > 5          # 噪声压低 HNR
    assert clean.cpp_db > airy.cpp_db              # 噪声压低 CPP
    assert airy.h1_star_minus_h2_star_db - clean.h1_star_minus_h2_star_db > 3  # H1 主导


def test_decaying_harmonics_more_negative_tilt():
    flat_res = measure(flat())
    decay_res = measure(decaying())
    assert flat_res.spectral_tilt_db_per_khz - decay_res.spectral_tilt_db_per_khz > 3


def test_iseli_gain_monotonic_below_formant():
    gain200 = vq.formant_gain_db_iseli2007(200, FORMANTS, SR)
    gain400 = vq.formant_gain_db_iseli2007(400, FORMANTS, SR)
    gain500 = vq.formant_gain_db_iseli2007(500, FORMANTS, SR)
    assert gain400 > gain200
    assert gain500 > gain400


def test_silence_returns_null_metrics():
    times, hz = f0_trajectory()
    res = vq.measure_voice_quality(np.zeros(SR, dtype=np.float64), SR, times, hz, FORMANTS)
    assert res.evaluated_frames == 0 and res.voiced_frames == 0
    assert res.cpp_db is None and res.hnr_db is None
    assert res.h1_star_minus_h2_star_db is None and res.h1_star_minus_a1_star_db is None
    assert res.spectral_tilt_db_per_khz is None and res.f0_median_hz is None


def test_noise_dominant_signal_low_periodicity():
    periodic = measure(flat())
    noisy = measure(synth(lambda n: 0.0, noise_amp=0.3, seed=777))
    assert noisy.hnr_db is None or noisy.hnr_db < periodic.hnr_db - 10
    assert periodic.cpp_db - noisy.cpp_db > 10


def test_interval_selection():
    full = measure(flat())
    half = measure(flat(), start_sec=0.5)
    assert abs(full.end_sec - DURATION) < 1e-6
    assert abs(half.start_sec - 0.5) < 1e-6
    assert half.voiced_frames == full.voiced_frames // 2
    assert abs(half.cpp_db - full.cpp_db) < 0.1


if __name__ == "__main__":
    sys.exit(0)
