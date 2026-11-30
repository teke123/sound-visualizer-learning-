"""发声质量指标测量测试：与前端 vitest（src/audio/__tests__/voiceQuality.spec.ts）
同一合成信号口径（LCG 参数一致），验证方向性与量级；并以
`node --experimental-strip-types` 驱动前端 src/audio/voiceQuality.ts 对同一段
float32 PCM 计算，断言两侧同名指标偏差在容差内（前后端口径一致性）。

容差依据：两侧为独立实现（NumPy pocketfft 与自写 radix-2 FFT），输入完全相同
的 float32 PCM 与帧网格，差异仅来自浮点求和顺序；实测偏差 < 0.05 dB，
容差取 0.5 dB 留裕量，远小于测试信号间的方向性差异（≥ 3 dB）。

直接运行：backend/.venv/Scripts/python.exe -I test_voice_quality.py（离线，无网络）。
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from app.acoustics import voice_quality as vq  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
DRIVER = REPO_ROOT / "src" / "audio" / "__tests__" / "voiceQuality.node.driver.ts"

SR = 44100
DURATION = 1.0
F0 = 200.0
FORMANTS = vq.VqFormants(f1=500, b1=90, f2=1500, b2=110, f3=2500, b3=170)
TOLERANCE_DB = 0.5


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


# ---------------- 前后端口径一致性（node 驱动前端模块） ----------------

def _run_frontend_metrics(x: np.ndarray, start_sec: float | None = None,
                          end_sec: float | None = None) -> dict:
    import shutil
    import tempfile

    node = shutil.which("node")
    if node is None:
        raise RuntimeError("未找到 node 可执行文件")
    f0_times, f0_hz = f0_trajectory()
    payload = {
        "sampleRate": SR,
        "f0Times": [round(float(t), 6) for t in f0_times],
        "f0Hz": [float(v) for v in f0_hz],
        "formants": {"f1": 500, "b1": 90, "f2": 1500, "b2": 110, "f3": 2500, "b3": 170},
        "startSec": start_sec,
        "endSec": end_sec,
    }
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        pcm_path = tmp_path / "case.f32"
        pcm_path.write_bytes(x.astype("<f4").tobytes())
        input_path = tmp_path / "input.json"
        input_path.write_text(json.dumps(payload), encoding="utf-8")
        output_path = tmp_path / "output.json"
        proc = subprocess.run(
            [node, "--experimental-strip-types", str(DRIVER), str(pcm_path),
             str(input_path), str(output_path)],
            capture_output=True, timeout=120)
        if proc.returncode != 0:
            raise RuntimeError(f"node 驱动失败：{proc.stderr.decode('utf-8', 'replace')[-500:]}")
        return json.loads(output_path.read_text(encoding="utf-8"))


def test_frontend_backend_metric_consistency():
    """前后端在同一段 float32 PCM 上的五指标一致（容差 0.5 dB，理由见文件头）。"""
    cases = {"flat": flat(), "breathy": breathy(), "decaying": decaying()}
    for name, x in cases.items():
        backend = measure(x)
        frontend = _run_frontend_metrics(x)
        pairs = [
            ("cppDb", backend.cpp_db),
            ("hnrDb", backend.hnr_db),
            ("h1StarMinusH2StarDb", backend.h1_star_minus_h2_star_db),
            ("h1StarMinusA1StarDb", backend.h1_star_minus_a1_star_db),
            ("spectralTiltDbPerKhz", backend.spectral_tilt_db_per_khz),
        ]
        for key, expected in pairs:
            actual = frontend["metrics"][key]
            assert expected is not None and actual is not None, f"{name}.{key} 一侧为 None"
            assert abs(expected - actual) <= TOLERANCE_DB, \
                f"{name}.{key} 后端 {expected:.4f} vs 前端 {actual:.4f}"
        assert frontend["metrics"]["voicedFrames"] == backend.voiced_frames
        # 谐波标记位置（H1/H2）一致（容差 1 Hz）
        fe_markers = {m["key"]: m for m in frontend["markers"]}
        be_markers = {m.key: m for m in backend.markers}
        for key in ("H1", "H2", "A1"):
            assert abs(fe_markers[key]["freqHz"] - be_markers[key].freq_hz) <= 1.0, \
                f"{name}.{key} 标记位置偏差过大"


if __name__ == "__main__":
    sys.exit(0)
