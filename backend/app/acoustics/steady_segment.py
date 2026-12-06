"""标定录音的自动最优稳态段选择与个人标定的条间统计（移植自参考原型）。

原型：references/vowel-space-prototype/app/src/realtime/calibSegment.ts 与
personalSpace.ts（个人标定算法与统计口径保持一致；后端用 Praat Burg 提取
共振峰，一致性阈值仍是后端自己的 15%/10%，不受原型 JS 口径影响）。

稳态段选择（select_steady_segment）：治理"自然发音波动"的取值层——不再取
固定稳态窗，而是把整条有声区间切成候选窗（1 s 滑动窗 / 0.25 s 步进），逐窗
打稳定分并自动选最高分窗作为该条录音的取值。同一锚点的多条录音各自独立选
最稳段，减少"努力发相同声音"带来的条间差。稳定分（0–1）为加权的四分量：
- 帧间漂移（权重 0.4）：窗内 F1/F2 的 p10–p90 相对散布（原始帧，含离群点，
  窗内跟踪毛刺应拉低该窗得分），越小越稳；
- 代表性（权重 0.3）：窗内中位数与整条有声区间中位数的相对差，越近越好。
  这是防止"各条各自飘"的对齐约束：锚住整条中位数后，选段只在"这条的整体
  目标附近"挑最平稳的一段；
- 覆盖完整（权重 0.15）：窗内过筛帧数 / 按全条中位帧距推算的期望帧数，窗
  落在发音边缘或中间掉帧时降低；
- 清晰度（权重 0.15）：窗内 clarity 中位数映射到 [0, 1]（clarity 为进入本
  模块前的带宽质量分，这里再做相对排序）。

帧输入结构：(t, f1, f2, f3, f4, clarity)，t 单位秒，频率单位 Hz。帧时间
拉伸不变性：漂移、覆盖与代表性都是相对量，把所有帧的 t 统一乘一个系数不改
变任何得分与取值。
"""
from __future__ import annotations

from typing import Iterable, Sequence

import numpy as np

# ---------------- 常量（与原型同名常量同值） ----------------

STABILITY_FLOOR = 0.4          # 有效条目的稳定分下限（全低时回退用全部）
MIN_TAKE_VOICED_SEC = 1.0      # 有效发音跨度下限（也 = 一个候选稳态窗的时长下限）
MIN_STEADY_FRAMES = 5          # 窗内过筛帧数下限
STEADY_WINDOW_SEC = 1.0        # 候选稳态窗时长（秒），与发音指导的 3–4 秒相配
STEADY_WINDOW_STEP_SEC = 0.25  # 候选窗滑动步长（75% 重叠）
DRIFT_NORM_REL = 0.15          # 漂移计分上限：F1/F2 p10–p90 相对散布达到该值漂移分为 0
REPR_NORM_REL = 0.05           # 代表性计分上限：窗中位数偏离整条中位数达到该值代表性分为 0
CLARITY_SCORE_LOW = 0.55       # clarity 计分下限（采集门限）
CLARITY_SCORE_HIGH = 0.85      # clarity 计分上限（达到即满分）
OUTLIER_REL = 0.2              # 滚动中值离群剔除阈值：F1/F2（及 F3/F4 二次剔除）偏离中值比例
WEIGHT_DRIFT = 0.4             # 稳定分四分量权重：漂移为主，代表性次之，覆盖/清晰度为辅
WEIGHT_REPR = 0.3
WEIGHT_COVERAGE = 0.15
WEIGHT_CLARITY = 0.15


# ---------------- 基础纯函数 ----------------

def relative_diff(a: float, b: float) -> float:
    """相对差（占较大值比例；两值同为 0 时记 0）。"""
    return abs(a - b) / max(abs(a), abs(b), 1e-9)


def bandwidth_quality(bandwidth_hz: float) -> float:
    """带宽质量分（0–1，Praat 口径带宽）：≤600 Hz 记满分（真实共振峰经
    Burg+高斯窗估计后的典型带宽），600–1400 线性衰减到 0.35（圆唇元音
    /u//o/ 的真 F2 估计带宽可宽达 0.8–1.2 kHz），>1400 记 0.2（间隙填充
    宽极点方向）；极窄（<40，疑似梳齿）轻度降分，<10 记 0.2。"""
    bw = bandwidth_hz
    if not bw >= 10:
        return 0.2
    if bw < 40:
        return 0.7
    if bw <= 600:
        return 1.0
    if bw <= 1400:
        return max(0.2, 1 - (bw - 600) / 800 * 0.65)
    return 0.2


def _percentile(sorted_values: np.ndarray, p: float) -> float:
    """最近秩百分位（与原型 percentileOf 同式）。"""
    idx = int(round(p * (len(sorted_values) - 1)))
    return float(sorted_values[max(0, min(len(sorted_values) - 1, idx))])


def _clamp01(value: float) -> float:
    return float(min(1.0, max(0.0, value)))


# ---------------- 稳态段选择 ----------------

def rolling_median_filter(sorted_frames: np.ndarray) -> np.ndarray:
    """5 帧滚动中值离群剔除：F1 或 F2 偏离滚动中值超过 20% 即剔除
    （首尾窗不满 5 帧时用现有邻域）。输入按 t 升序，形状 (n, 6)。"""
    kept = []
    for i in range(len(sorted_frames)):
        window = sorted_frames[max(0, i - 2):i + 3]
        med_f1 = float(np.median(window[:, 1]))
        med_f2 = float(np.median(window[:, 2]))
        if (abs(sorted_frames[i, 1] - med_f1) <= OUTLIER_REL * abs(med_f1)
                and abs(sorted_frames[i, 2] - med_f2) <= OUTLIER_REL * abs(med_f2)):
            kept.append(sorted_frames[i])
    return np.asarray(kept, dtype=float).reshape(0, 6) if not kept else np.asarray(kept, dtype=float)


def _f3f4_outlier_filter(kept: np.ndarray) -> np.ndarray:
    """二次剔除：F3/F4 偏离各自 5 邻域中值超过 20% 的帧剔除。"""
    out = []
    for i in range(len(kept)):
        nearby = kept[max(0, i - 2):i + 3]
        med_f3 = float(np.median(nearby[:, 3]))
        med_f4 = float(np.median(nearby[:, 4]))
        if relative_diff(kept[i, 3], med_f3) <= OUTLIER_REL and relative_diff(kept[i, 4], med_f4) <= OUTLIER_REL:
            out.append(kept[i])
    return np.asarray(out, dtype=float).reshape(0, 6) if not out else np.asarray(out, dtype=float)


def select_steady_segment(frames: Sequence[Iterable[float]] | np.ndarray | None) -> dict | None:
    """自动最优稳态段选择：有效帧 → 候选窗（1 s 全窗、0.25 s 步进、完整落在
    有声区间内）逐窗打稳定分 → 选最高分窗 → 窗内滚动中值离群剔除 → 中位数。

    发音跨度不足（< MIN_TAKE_VOICED_SEC）或没有任何窗的稳态帧数达标时返回
    None（采集侧据提示重录）。返回 f1/f2/f3/f4 中位数、nFrames、voicedSec、
    stability 与选中窗时间范围 windowStartT/windowEndT。
    """
    if frames is None or len(frames) == 0:
        return None
    arr = np.asarray(frames, dtype=float)
    order = np.argsort(arr[:, 0], kind="stable")
    arr = arr[order]
    voiced_sec = float(arr[-1, 0] - arr[0, 0])
    if voiced_sec < MIN_TAKE_VOICED_SEC:
        return None

    # 整条有声区间的中位数（代表性分量比对基准：锚住"这条的整体目标"）
    take_med_f1 = float(np.median(arr[:, 1]))
    take_med_f2 = float(np.median(arr[:, 2]))

    gaps = np.diff(arr[:, 0])
    median_gap = float(np.median(gaps)) if len(gaps) else 0.01
    expected_frames = STEADY_WINDOW_SEC / median_gap if median_gap > 0 else 0.0

    eps = 1e-6
    best: dict | None = None
    start = float(arr[0, 0])
    while start + STEADY_WINDOW_SEC <= arr[-1, 0] + eps:
        end = start + STEADY_WINDOW_SEC
        in_window = (arr[:, 0] >= start - eps) & (arr[:, 0] <= end + eps)
        window = arr[in_window]
        kept = _f3f4_outlier_filter(rolling_median_filter(window))
        if len(kept) < MIN_STEADY_FRAMES or len(kept) < expected_frames * 0.5:
            start += STEADY_WINDOW_STEP_SEC
            continue

        # 漂移分：窗内 F1/F2 的 p10–p90 相对散布（原始帧，含离群点）
        f1s = np.sort(window[:, 1])
        f2s = np.sort(window[:, 2])
        drift1 = (_percentile(f1s, 0.9) - _percentile(f1s, 0.1)) / abs(_percentile(f1s, 0.5))
        drift2 = (_percentile(f2s, 0.9) - _percentile(f2s, 0.1)) / abs(_percentile(f2s, 0.5))
        drift_score = 1 - _clamp01(((drift1 + drift2) / 2) / DRIFT_NORM_REL)

        # 代表性分：窗内中位数与整条中位数的相对差（防止各条各自飘到发音
        # 轨迹的不同相位上）
        repr_score = 1 - _clamp01(
            ((relative_diff(_percentile(f1s, 0.5), take_med_f1)
              + relative_diff(_percentile(f2s, 0.5), take_med_f2)) / 2) / REPR_NORM_REL)

        # 覆盖分：过筛帧数 / 期望帧数
        coverage_score = _clamp01(len(kept) / expected_frames) if expected_frames > 0 else 0.0

        # 清晰度分：窗内 clarity 中位数映射到 [0, 1]（缺失时取中性 0.5）
        clarities = window[:, 5][np.isfinite(window[:, 5])]
        clarity_score = (_clamp01((float(np.median(clarities)) - CLARITY_SCORE_LOW)
                                  / (CLARITY_SCORE_HIGH - CLARITY_SCORE_LOW))
                         if len(clarities) else 0.5)

        score = (WEIGHT_DRIFT * drift_score + WEIGHT_REPR * repr_score
                 + WEIGHT_COVERAGE * coverage_score + WEIGHT_CLARITY * clarity_score)
        if best is None or score > best["score"]:
            best = {"score": score, "window": kept,
                    "windowStartT": start, "windowEndT": end}
        start += STEADY_WINDOW_STEP_SEC
    if best is None:
        return None

    kept = best["window"]
    return {
        "f1": float(np.median(kept[:, 1])),
        "f2": float(np.median(kept[:, 2])),
        "f3": float(np.median(kept[:, 3])),
        "f4": float(np.median(kept[:, 4])),
        "nFrames": int(len(kept)),
        "voicedSec": voiced_sec,
        "stability": float(best["score"]),
        "windowStartT": float(best["windowStartT"]),
        "windowEndT": float(best["windowEndT"]),
    }


# ---------------- 条间统计（personalSpace 移植） ----------------

def effective_takes(takes: Sequence[dict]) -> list[dict]:
    """有效条目 = 稳定分 ≥ STABILITY_FLOOR 的条目；没有条目达到下限时回退用
    全部（无更好可用）。被过滤条目仍保留在 takes 明细里，只是不参与中位数
    与全局统计。"""
    stable = [t for t in takes if t.get("stability", 0.0) >= STABILITY_FLOOR]
    return stable if stable else list(takes)


def anchor_dispersion(takes: Sequence[dict]) -> dict:
    """锚点条间离散度：有效条目两两 F1/F2 相对差的 p50 与 max（条目 <2 时各项为 0）。
    把"自然波动"量化为可见量而非二元通过/失败。"""
    effective = effective_takes(takes)
    f1_diffs: list[float] = []
    f2_diffs: list[float] = []
    for i in range(len(effective)):
        for j in range(i + 1, len(effective)):
            f1_diffs.append(relative_diff(effective[i]["f1"], effective[j]["f1"]))
            f2_diffs.append(relative_diff(effective[i]["f2"], effective[j]["f2"]))

    def pct(values: list[float], p: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        return ordered[min(len(ordered) - 1, round(p * (len(ordered) - 1)))]

    return {"nEffective": len(effective),
            "f1P50": pct(f1_diffs, 0.5), "f1Max": pct(f1_diffs, 1.0),
            "f2P50": pct(f2_diffs, 0.5), "f2Max": pct(f2_diffs, 1.0)}


def check_against_median(adopted: Sequence[dict], candidate: dict,
                         f1_rel: float, f2_rel: float) -> dict:
    """候选条与已采纳条目跨条中位数的一致性比对。基准是中位数而非第 1 条，
    第 1 条不准时仍可被后续条目拉回（第 1 条仅作临时基准直接采纳）；中位数
    只按有效条目（稳定分过滤，见 effective_takes）计算。返回 pass 与比对
    数值（medianF1/medianF2/f1Diff/f2Diff），供决断界面呈现。"""
    effective = effective_takes(adopted)
    median_f1 = float(np.median([t["f1"] for t in effective]))
    median_f2 = float(np.median([t["f2"] for t in effective]))
    f1_diff = relative_diff(candidate["f1"], median_f1)
    f2_diff = relative_diff(candidate["f2"], median_f2)
    return {"pass": f1_diff <= f1_rel and f2_diff <= f2_rel,
            "medianF1": median_f1, "medianF2": median_f2,
            "f1Diff": f1_diff, "f2Diff": f2_diff}
