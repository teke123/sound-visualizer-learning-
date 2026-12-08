"""共振峰轨迹（trajectory 模块）的合成元音测试。

运行：backend/ 目录下 pytest。合成持续元音（声门脉冲串过谐振器组）直接以
样本输入，不依赖外部语料目录。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.signal import lfilter

sys.path.insert(0, str(Path(__file__).parent))
from app.acoustics import transcode  # noqa: E402
from app.acoustics.trajectory import ALGORITHM_VERSION, formant_trajectory  # noqa: E402

SR = transcode.SAMPLE_RATE


def synth_vowel(formants=(300.0, 2300.0, 3000.0, 3800.0), f0: float = 130.0,
                seconds: float = 2.0, sr: int = SR) -> np.ndarray:
    """合成持续元音：声门脉冲串（基频 f0）过四组二阶谐振器（Klatt 源-滤波）。"""
    n = int(seconds * sr)
    src = np.zeros(n)
    src[::int(round(sr / f0))] = 1.0
    out = np.zeros(n)
    for freq, bw in zip(formants, (70.0, 90.0, 120.0, 150.0)):
        r = np.exp(-np.pi * bw / sr)
        theta = 2 * np.pi * freq / sr
        out += lfilter([1 - r], [1, -2 * r * np.cos(theta), r * r], src)
    return 0.3 * out / np.max(np.abs(out))


def test_formant_trajectory_frame_shapes():
    frames = formant_trajectory(synth_vowel(), SR)
    assert frames
    valid = [fr for fr in frames if fr is not None]
    assert len(valid) >= 10   # 持续元音的大多数帧可测
    times = [fr["t"] for fr in valid]
    assert times == sorted(times)              # t 升序（保留真实时间戳）
    assert times[0] >= 0.0
    for fr in valid:
        assert 0 < fr["f1Hz"] < fr["f2Hz"]
        assert fr["f3Hz"] is None or fr["f3Hz"] > fr["f2Hz"]
        assert fr["f4Hz"] is None or fr["f4Hz"] > max(fr["f2Hz"],
                                                      fr["f3Hz"] or fr["f2Hz"])
    # 靶点附近应有帧落点（谐振器组合成，Burg 估计误差在宽容范围内）
    f1s = [fr["f1Hz"] for fr in valid]
    f2s = [fr["f2Hz"] for fr in valid]
    assert any(abs(f1 - 300) < 120 for f1 in f1s)
    assert any(abs(f2 - 2300) < 250 for f2 in f2s)


def test_formant_trajectory_silence_has_no_frames():
    assert formant_trajectory(np.zeros(SR * 2), SR) == []


def test_formant_trajectory_unvoiced_frames_are_none():
    """元音前后的静音段为 None 占位帧（保留真实时间轴）。"""
    x = np.concatenate([np.zeros(int(0.3 * SR)), synth_vowel(), np.zeros(int(0.3 * SR))])
    frames = formant_trajectory(x, SR)
    assert frames
    voiced = [i for i, fr in enumerate(frames) if fr is not None]
    assert voiced
    assert frames[0] is None and frames[-1] is None   # 首尾静音为 None 占位
    first, last = frames[voiced[0]], frames[voiced[-1]]
    assert first["t"] > 0.25   # 有声帧起点在静音段之后（时间戳不重排）
    assert last["t"] < 2.35


def test_algorithm_version_tagged():
    assert ALGORITHM_VERSION.startswith("trajectory-")


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
