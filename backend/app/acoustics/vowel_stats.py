"""元音空间统计服务：说话人归一化、置信椭圆与马氏距离。

归一化方法按公开发表的文献公式自行实现（Lobanov 1971、Nearey 1978、
Traunmüller 1990），本项目现行「个人元音空间 z-score」即 Lobanov 变体：
各说话人用自己的 overall 统计换到 z 空间后，比较发生在 z 空间。
置信椭圆用卡方分布定标（默认覆盖率 0.67，样本少于 3 个不画椭圆）；
马氏距离供偏差打分与「学习者点是否落入参考椭圆」的判断。
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TypeVar

import numpy as np
from scipy.stats import chi2

ELLIPSE_COVERAGE = 0.67     # 置信椭圆默认覆盖率
ELLIPSE_POINTS = 100        # 椭圆离散顶点数
MIN_ELLIPSE_SAMPLES = 3     # 样本少于该数不下发椭圆

K = TypeVar("K")


def hz_to_bark(frequency):
    """Hz → Bark 换算（Traunmüller 1990：Z = 26.81 / (1 + 1960/f) − 0.53）。"""
    f = np.asarray(frequency, dtype=float)
    return 26.81 / (1.0 + 1960.0 / f) - 0.53


def z_score(values, mean, std) -> np.ndarray:
    """逐共振峰 z-score（Lobanov 1971：Fn' = (Fn − MEANn) / Sn）。

    统计量由调用方提供（说话人的 overall 均值/标准差），与逐数据现算的
    lobanov() 同一公式。
    """
    values = np.asarray(values, dtype=float)
    return (values - np.asarray(mean, dtype=float)) / np.asarray(std, dtype=float)


def lobanov(values_by_speaker: Mapping[K, Sequence[Sequence[float]]]) -> dict[K, np.ndarray]:
    """Lobanov 1971：按说话人逐共振峰 z-score（Fn' = (Fn − MEANn) / Sn）。

    输入为说话人 → (token 数 × 共振峰数) 数值表；输出同形状的归一化值，
    每说话人每共振峰均值归零、标准差归一。
    """
    out: dict[K, np.ndarray] = {}
    for speaker, values in values_by_speaker.items():
        table = np.asarray(values, dtype=float)
        out[speaker] = (table - table.mean(axis=0)) / table.std(axis=0)
    return out


def nearey1(values_by_speaker: Mapping[K, Sequence[Sequence[float]]]) -> dict[K, np.ndarray]:
    """Nearey 1978（formant-intrinsic）：对数域逐说话人逐共振峰减去该共振峰的对数均值。

    输出为对数域归一化值（每说话人每共振峰均值归零）。
    """
    out: dict[K, np.ndarray] = {}
    for speaker, values in values_by_speaker.items():
        logs = np.log(np.asarray(values, dtype=float))
        out[speaker] = logs - logs.mean(axis=0)
    return out


def nearey2(values_by_speaker: Mapping[K, Sequence[Sequence[float]]]) -> dict[K, np.ndarray]:
    """Nearey 1978（formant-extrinsic）：对数域逐说话人减去全部共振峰共享的对数均值。

    输出为对数域归一化值（每说话人整体均值归零）。
    """
    out: dict[K, np.ndarray] = {}
    for speaker, values in values_by_speaker.items():
        logs = np.log(np.asarray(values, dtype=float))
        out[speaker] = logs - logs.mean()
    return out


def bark_difference(f1, f2, f3) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bark 差值（Traunmüller 1990 换算）：返回 (Z2−Z1, Z3−Z2, Z3−Z1)。"""
    z1, z2, z3 = hz_to_bark(f1), hz_to_bark(f2), hz_to_bark(f3)
    return z2 - z1, z3 - z2, z3 - z1


def confidence_ellipse(mean, cov, n_samples: int,
                       coverage: float = ELLIPSE_COVERAGE) -> np.ndarray | None:
    """均值与协方差确定的置信椭圆顶点（n_samples 行 × 2 列，覆盖率 coverage）。

    协方差特征分解后按 sqrt(chi2.ppf(coverage, df=2)) 缩放；样本少于
    MIN_ELLIPSE_SAMPLES 时返回 None。退化协方差（样本共线）按半轴 0 处理。
    """
    if n_samples < MIN_ELLIPSE_SAMPLES:
        return None
    mean = np.asarray(mean, dtype=float)
    cov = np.asarray(cov, dtype=float)
    scale = float(np.sqrt(chi2.ppf(coverage, df=2)))
    eigenvalues, eigenvectors = np.linalg.eigh(cov)
    half_axes = eigenvectors * np.sqrt(np.maximum(eigenvalues, 0.0)) * scale
    angles = np.linspace(0.0, 2.0 * np.pi, ELLIPSE_POINTS, endpoint=False)
    return mean + np.column_stack([np.cos(angles), np.sin(angles)]) @ half_axes.T


def mahalanobis_distance(point, mean, cov) -> float:
    """马氏距离 sqrt((x−μ)ᵀ Σ⁻¹ (x−μ))。"""
    delta = np.asarray(point, dtype=float) - np.asarray(mean, dtype=float)
    cov = np.asarray(cov, dtype=float)
    return float(np.sqrt(delta @ np.linalg.solve(cov, delta)))
