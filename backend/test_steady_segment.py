"""自动最优稳态段选择与条间统计纯函数（steady_segment 模块）的合成帧测试。

运行：backend/ 目录下 pytest。帧结构 (t, f1, f2, f3, f4, clarity)，时间单位
秒，频率单位 Hz；合成帧不依赖外部语料。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from app.acoustics.steady_segment import (  # noqa: E402
    STABILITY_FLOOR, anchor_dispersion, bandwidth_quality, check_against_median,
    effective_takes, relative_diff, rolling_median_filter, select_steady_segment,
)


def make_frames(t: np.ndarray, f1: np.ndarray, f2: np.ndarray,
                f3: np.ndarray | float = 3000.0, f4: np.ndarray | float = 3800.0,
                clarity: np.ndarray | float = 0.9) -> np.ndarray:
    return np.column_stack([
        np.broadcast_to(t, np.broadcast(t, f1).shape),
        np.broadcast_to(np.asarray(f1, dtype=float), np.broadcast(t, f1).shape),
        np.broadcast_to(np.asarray(f2, dtype=float), np.broadcast(t, f1).shape),
        np.broadcast_to(np.asarray(f3, dtype=float), np.broadcast(t, f1).shape),
        np.broadcast_to(np.asarray(f4, dtype=float), np.broadcast(t, f1).shape),
        np.broadcast_to(np.asarray(clarity, dtype=float), np.broadcast(t, f1).shape),
    ])


# ---------------- 带宽质量分 ----------------

def test_bandwidth_quality_boundaries():
    assert bandwidth_quality(600) == 1.0
    assert bandwidth_quality(1000) == pytest.approx(1 - (1000 - 600) / 800 * 0.65)
    assert bandwidth_quality(1400) == pytest.approx(0.35)
    assert bandwidth_quality(1401) == 0.2
    assert bandwidth_quality(40) == 1.0
    assert bandwidth_quality(39.9) == 0.7
    assert bandwidth_quality(10) == 0.7
    assert bandwidth_quality(9.9) == 0.2
    assert bandwidth_quality(0) == 0.2


# ---------------- 滚动中值离群剔除 ----------------

def test_rolling_median_filter_removes_spike():
    t = np.arange(0, 1.0, 0.02)
    f1 = np.full(t.shape, 300.0)
    f1[20] = 800.0     # 单帧毛刺：偏离 5 帧滚动中值超过 20%
    frames = make_frames(t, f1, np.full(t.shape, 2300.0))
    kept = rolling_median_filter(frames)
    assert len(kept) == len(frames) - 1
    assert np.all(np.isclose(kept[:, 1], 300.0))


def test_rolling_median_filter_keeps_steady_frames():
    t = np.arange(0, 1.0, 0.02)
    frames = make_frames(t, np.full(t.shape, 300.0), np.full(t.shape, 2300.0))
    assert len(rolling_median_filter(frames)) == len(frames)


# ---------------- 稳态段选择 ----------------

def test_select_steady_segment_prefers_stable_window():
    """含漂移段的序列应选中稳定窗（漂移段不入选）。"""
    t = np.arange(0.0, 4.0, 0.02)
    f1 = np.where(t < 1.5, 300.0, np.where(t < 2.5, 300.0 + (t - 1.5) * 500.0, 300.0))
    f2 = np.where(t < 1.5, 2300.0, np.where(t < 2.5, 2300.0 - (t - 1.5) * 1100.0, 2300.0))
    result = select_steady_segment(make_frames(t, f1, f2))
    assert result is not None
    # 并列最高分取最先出现的候选窗：[0, 1.0] 完全落在起始稳定区
    assert result["windowStartT"] == pytest.approx(0.0, abs=1e-6)
    assert result["windowEndT"] == pytest.approx(1.0, abs=1e-6)
    assert result["f1"] == pytest.approx(300.0, abs=1.0)
    assert result["f2"] == pytest.approx(2300.0, abs=5.0)
    assert result["f3"] == pytest.approx(3000.0, abs=1.0)
    assert result["f4"] == pytest.approx(3800.0, abs=1.0)
    assert result["nFrames"] == 51   # 帧网格 0.02 s，全窗 [0, 1.0] 含 0..1.00 共 51 帧
    assert result["voicedSec"] == pytest.approx(3.98, abs=0.03)
    assert result["stability"] > 0.9


def test_select_steady_segment_drops_outlier_frames():
    """选中窗内的离群帧被剔除，不进入中位数。"""
    t = np.arange(0.0, 2.0, 0.02)
    f1 = np.full(t.shape, 300.0)
    f1[30] = 900.0
    result = select_steady_segment(make_frames(t, f1, np.full(t.shape, 2300.0)))
    assert result is not None
    assert result["f1"] == pytest.approx(300.0, abs=1.0)
    assert result["nFrames"] == 51 - 1   # 选中窗 51 帧，毛刺帧不在过筛帧里


def test_select_steady_segment_too_short_returns_none():
    t = np.arange(0.0, 0.5, 0.02)
    result = select_steady_segment(make_frames(t, np.full(t.shape, 300.0),
                                               np.full(t.shape, 2300.0)))
    assert result is None
    assert select_steady_segment(np.zeros((0, 6))) is None
    assert select_steady_segment(None) is None


def test_select_steady_segment_sparse_frames_returns_none():
    """跨度足够但帧太稀（任何候选窗都不足最少帧数）→ None。"""
    t = np.arange(0.0, 2.2, 0.44)
    result = select_steady_segment(make_frames(t, np.full(t.shape, 300.0),
                                               np.full(t.shape, 2300.0)))
    assert result is None


# ---------------- 有效条目与离散度 ----------------

def _take(f1: float, f2: float, stability: float = 0.8) -> dict:
    return {"f1": f1, "f2": f2, "f3": 3000.0, "f4": 3800.0, "stability": stability}


def test_effective_takes_filters_low_stability_with_fallback():
    takes = [_take(300, 2300, 0.8), _take(320, 2330, 0.2), _take(310, 2310, 0.9)]
    effective = effective_takes(takes)
    assert len(effective) == 2
    assert all(t["stability"] >= STABILITY_FLOOR for t in effective)
    # 全部低于下限时回退用全部
    low = [_take(300, 2300, 0.2), _take(320, 2330, 0.1)]
    assert len(effective_takes(low)) == 2


def test_anchor_dispersion_pairwise_relative_diffs():
    takes = [_take(300.0, 2300.0), _take(330.0, 2530.0)]
    d = anchor_dispersion(takes)
    assert d["nEffective"] == 2
    assert d["f1P50"] == pytest.approx(30.0 / 330.0)
    assert d["f1Max"] == d["f1P50"]
    assert d["f2P50"] == pytest.approx(230.0 / 2530.0)
    assert d["f2Max"] == d["f2P50"]
    assert anchor_dispersion([_take(300, 2300)]) == {
        "nEffective": 1, "f1P50": 0.0, "f1Max": 0.0, "f2P50": 0.0, "f2Max": 0.0}


def test_relative_diff():
    # 相对差占较大值比例
    assert relative_diff(300.0, 330.0) == pytest.approx(30.0 / 330.0)
    assert relative_diff(330.0, 300.0) == pytest.approx(30.0 / 330.0)
    assert relative_diff(300.0, 300.0) == 0.0
    assert relative_diff(0.0, 0.0) == 0.0


# ---------------- 中位数比对 ----------------

def test_check_against_median_pass_and_fail():
    adopted = [_take(300.0, 2300.0), _take(320.0, 2330.0)]
    # F1 差 10%、F2 差 5% → 通过（阈值 15%/10%）
    check = check_against_median(adopted, _take(310.0, 2420.0), 0.15, 0.10)
    assert check["pass"] is True
    assert check["medianF1"] == pytest.approx(310.0)
    assert check["medianF2"] == pytest.approx(2315.0)
    assert check["f1Diff"] < 0.15 and check["f2Diff"] < 0.10
    # F1 差 20% > 15% → 不通过
    check = check_against_median(adopted, _take(390.0, 2350.0), 0.15, 0.10)
    assert check["pass"] is False
    assert check["f1Diff"] == pytest.approx(abs(390 - 310) / 390)
    # F2 差 12% > 10% → 不通过
    check = check_against_median(adopted, _take(312.0, 2600.0), 0.15, 0.10)
    assert check["pass"] is False


def test_check_against_median_ignores_low_stability():
    """比对基准只用有效条目；低稳定分条目不拉偏中位数。"""
    adopted = [_take(300.0, 2300.0, 0.9), _take(800.0, 1200.0, 0.2)]
    check = check_against_median(adopted, _take(305.0, 2320.0), 0.15, 0.10)
    assert check["pass"] is True
    assert check["medianF1"] == pytest.approx(300.0)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
