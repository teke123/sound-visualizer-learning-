"""SwiftF0 并行基频提取测试：合成谐波信号上的有声判定与频率准确性、
静音零误检、WAV 文件入口（48 kHz 规范化口径）与网格对齐。

直接运行：backend/.venv/Scripts/python.exe -I test_swift_f0.py（离线，无网络）。
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from app.acoustics import swift_f0, transcode  # noqa: E402

SR = transcode.SAMPLE_RATE
F0 = 220.0


def synth_tone() -> np.ndarray:
    """前后各 0.2 s 静音夹着的 220 Hz 三谐波信号（共 1.4 s）。"""
    t = np.arange(int(1.0 * SR)) / SR
    tone = (0.6 * np.sin(2 * np.pi * F0 * t)
            + 0.25 * np.sin(2 * np.pi * 2 * F0 * t)
            + 0.12 * np.sin(2 * np.pi * 3 * F0 * t))
    pad = int(0.2 * SR)
    return np.concatenate([np.zeros(pad), tone, np.zeros(pad)]).astype(np.float32)


def write_wav(path: Path, samples: np.ndarray, rate: int = SR) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def test_tone_voiced_frames_track_fundamental():
    track = swift_f0.extract_track_from_samples(synth_tone(), SR)
    assert track.duration == pytest.approx(1.4, abs=0.01)
    # 20 ms 网格：帧中心 (i+0.5)·0.02
    assert np.allclose(track.times, (np.arange(len(track.times)) + 0.5) * 0.02)
    voiced = track.f0[np.isfinite(track.f0)]
    assert len(voiced) >= 45                      # 1.0 s 有声段 → 约 50 帧
    assert np.median(voiced) == pytest.approx(F0, rel=0.03)
    assert (np.abs(voiced - F0) < F0 * 0.1).mean() > 0.9
    assert track.confidence.shape == track.f0.shape   # 置信度网格与 f0 同形
    assert track.range_hz == (swift_f0.FMIN_HZ, swift_f0.FMAX_HZ)


def test_silence_yields_no_voiced_frames():
    track = swift_f0.extract_track_from_samples(np.zeros(SR, dtype=np.float32), SR)
    assert not np.isfinite(track.f0).any()


def test_extract_track_reads_normalized_wav(tmp_path):
    path = tmp_path / "tone.wav"
    write_wav(path, synth_tone())
    track = swift_f0.extract_track(path)
    voiced = track.f0[np.isfinite(track.f0)]
    assert voiced.size >= 45
    assert np.median(voiced) == pytest.approx(F0, rel=0.03)


def test_result_view_from_track_via_analysis_helper():
    """SwiftF0 轨迹可复用 f0_result_from_track 得到与 Praat 路径同构的视图。"""
    from app.acoustics import analysis

    track = swift_f0.extract_track_from_samples(synth_tone(), SR)
    res = analysis.f0_result_from_track(track)
    assert res.reliable
    assert res.voiced_ratio > 0.6
    assert res.frames and all("t" in fr for fr in res.frames)
    hz_values = [fr["hz"] for fr in res.frames if "hz" in fr]
    assert hz_values and np.median(hz_values) == pytest.approx(F0, rel=0.03)


def test_native_16k_input_passthrough():
    """16 kHz 输入不重采样直接进模型，结果与 48 kHz 输入一致（同信号）。"""
    x48 = synth_tone()
    track48 = swift_f0.extract_track_from_samples(x48, SR)
    from scipy.signal import resample_poly

    x16 = resample_poly(x48.astype(np.float64), 1, 3).astype(np.float32)
    track16 = swift_f0.extract_track_from_samples(x16, 16000)
    voiced48 = track48.f0[np.isfinite(track48.f0)]
    voiced16 = track16.f0[np.isfinite(track16.f0)]
    assert voiced16.size >= 45
    assert abs(np.median(voiced48) - np.median(voiced16)) < 2.0


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
