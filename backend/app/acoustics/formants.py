"""共振峰测量核心：产品线（发音证据、特征读取接口、个人标定）与批处理线（声学图像）
共用的 Praat Burg 共振峰提取实现，各处不再自行调用 Praat。

- 提取（extract）：Praat "To Formant (burg)"，5 ms 帧移、最多 5 个共振峰、25 ms 分析窗、
  50 Hz 预加重，一次读出 F1–F4 与带宽 B1–B4；未定义的共振峰与带宽记 NaN；
- 共振峰上限（maximum formant）：未取得个人标定值时按有声帧基频中位数分档（default_ceiling）；
- 带宽（bandwidth_plausible）：取值范围外的带宽视为该共振峰不可信，发声态模块的幅度修正
  也用同一范围；
- 离群点（outlier_mask）：偏离 5 帧中值超过 20% 的帧；
- 逐韵母的上限选择（select_ceiling）与 vowel_formants()：批处理线在每个韵母上重新选择上限，
  发声态等模块与出图共用同一份结果；已知目标元音时按元音期望范围门控
  （EXPECTED_FORMANT_HZ，与参考语料 speakers.json 同一口径），目标元音未知时
  按 F2 带宽可信性拒绝（CEILING_MAX_B2_F2_RATIO，排除 [i] 型 F2 塌缩解）。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.acoustics.imagery import common

N_FORMANTS = 4                       # 提取 F1–F4 与带宽 B1–B4
TIME_STEP = 0.005                    # Burg 时间步长（秒）
MAX_NUMBER_OF_FORMANTS = 5           # 最大共振峰数目
WINDOW_LENGTH = 0.025                # 分析窗长度（秒）
PRE_EMPHASIS_FROM = 50.0             # 预加重起始频率（Hz）
BANDWIDTH_RANGE_HZ = (30.0, 600.0)   # 带宽的合理取值范围（Hz）

MALE_F0_MEDIAN = 165.0               # 有声帧基频中位数低于该值按男声选择共振峰上限
CEILING_MALE_HZ, CEILING_FEMALE_HZ = 5000.0, 5500.0

CEILING_STEP = 250.0                 # 逐韵母选择上限的候选步长（Hz）
CEILING_SEARCH_RANGE = 500.0         # 候选范围：发音人初始值 ±（Hz），只做窄范围修正
MIN_VALID_FRAMES = 5                 # 候选有效性要求的最少有效帧数
OUTLIER_FILTER_FRAMES = 5            # 离群点判定的中值滤波窗长（帧）
OUTLIER_DEVIATION = 0.2              # 偏离中值超过该比例的帧为离群点

# 目标元音未知时的上限候选可信性拒绝：F2 带宽中位数 / F2 中位数超过该比值
# 视为极点合并的塌缩解。轨迹平滑度标准反而偏好塌缩解（女声 [i] 在上限
# ≤5500 Hz 时 F2 滑落至 1900–2300 Hz、6000 Hz 才锁定真实 F2），带宽是
# vowel-agnostic 的判据：六人参考语料实测塌缩候选 B2/F2 ≥ 0.43（最高 1.7），
# 真实解 ≤ 0.31，0.35 居中（Fast Track 的可信性拒绝启发，Barreda 2021）。
# 已知目标元音的测量不走此判据——期望范围门控（EXPECTED_FORMANT_HZ）本身
# 即校准过的可信范围，且四声尾巴的带宽天然偏宽（如 yi4 真实解 B2/F2≈0.7）。
CEILING_MAX_B2_F2_RATIO = 0.35

# 单韵母期望范围 (F1lo, F1hi, F2lo, F2hi)，Hz。普通话单元音文献常见范围
# （Peterson & Barney 1952；林焘、王理嘉《语音学教程》；石锋 2002），并按
# 六位参考发音人语料实测（上限 4500–6000 Hz 扫描）校准，与参考语料
# public/data/speakers.json（references/vowel-space-prototype/dataprep/
# build_speakers_json.py 的 EXPECTED_F）同一来源同一口径：女声 [i] 真实
# F2 2400–3070（上限 <6000 时塌缩至 1900–2300），男声 [i] 1870–2600；
# 女声 [y] 2080–2480，男声 [y] 1680–2076。改这张表须同步重算 speakers.json
# 与参考发音人基线（seed.py _compute_speaker_baseline）。
EXPECTED_FORMANT_HZ = {
    "F": {"a": (700, 1200, 1250, 1800), "o": (350, 800, 550, 1050), "e": (350, 800, 1000, 1500),
          "er": (450, 1000, 1000, 1800), "i": (200, 450, 2300, 3400), "u": (250, 600, 550, 1300),
          "v": (200, 450, 1800, 2600)},
    "M": {"a": (600, 1000, 950, 1450), "o": (300, 700, 450, 1000), "e": (300, 700, 850, 1350),
          "er": (350, 850, 900, 1700), "i": (200, 400, 1700, 2800), "u": (200, 500, 450, 1200),
          "v": (200, 400, 1400, 2300)},
}


def vowel_expected_window(gender: str, final_label: str | None,
                          ) -> tuple[float, float, float, float] | None:
    """韵母标签 → 该性别此单元音的期望共振峰范围 (F1lo, F1hi, F2lo, F2hi)。

    gender 取 "male"/"female"（测量层 sex）或 "M"/"F"（语料库性别代号）；
    非单韵母（复合韵母、鼻韵尾、舌尖元音 ii/iii 等）与未知性别返回 None，
    即上限选择退化为带宽可信性 + 轨迹平滑度。
    """
    key = {"male": "M", "female": "F"}.get(gender, gender)
    label = {"ü": "v"}.get(final_label or "", final_label)
    return EXPECTED_FORMANT_HZ.get(key, {}).get(label or "")


# ---------------- 提取 ----------------

@dataclass
class FormantTrack:
    """整条录音的一次 Burg 提取结果。"""
    times: np.ndarray          # 帧中心时间（秒）
    freqs: np.ndarray          # F1–F4 频率（4 × n，Hz；未定义帧为 NaN）
    bandwidths: np.ndarray     # B1–B4 带宽（4 × n，Hz；未定义帧为 NaN）
    time_step: float           # 实际帧步长（秒）
    first_time: float          # 首帧中心时间（秒）


def default_ceiling(median_f0_hz: float) -> float:
    """未取得个人标定值时的共振峰上限：按有声帧基频中位数分档。"""
    return CEILING_MALE_HZ if median_f0_hz < MALE_F0_MEDIAN else CEILING_FEMALE_HZ


def to_formant_burg(snd, ceiling: float, *, time_step: float = TIME_STEP,
                    window_length: float = WINDOW_LENGTH):
    """Praat "To Formant (burg)"；除共振峰上限、时间步长与窗长外用固定参数。"""
    return snd.to_formant_burg(time_step=time_step, max_number_of_formants=MAX_NUMBER_OF_FORMANTS,
                               maximum_formant=ceiling, window_length=window_length,
                               pre_emphasis_from=PRE_EMPHASIS_FROM)


def formant_arrays(fm, n_formants: int = N_FORMANTS) -> tuple[np.ndarray, np.ndarray]:
    """Formant 对象 → (频率, 带宽)，形状均为 n_formants × 帧数；未定义的共振峰与带宽记 NaN。"""
    times = np.asarray(fm.xs(), dtype=float)
    freqs = np.full((n_formants, len(times)), np.nan)
    bandwidths = np.full((n_formants, len(times)), np.nan)
    for i, t in enumerate(times):
        for k in range(n_formants):
            f = fm.get_value_at_time(k + 1, t)
            if f is not None and np.isfinite(f) and f > 0:
                freqs[k, i] = f
                b = fm.get_bandwidth_at_time(k + 1, t)
                if b is not None and np.isfinite(b):
                    bandwidths[k, i] = b
    return freqs, bandwidths


def extract(snd, ceiling: float, *, time_step: float = TIME_STEP,
            window_length: float = WINDOW_LENGTH) -> FormantTrack:
    """整条录音的 F1–F4 与带宽 B1–B4。"""
    fm = to_formant_burg(snd, ceiling, time_step=time_step, window_length=window_length)
    freqs, bandwidths = formant_arrays(fm)
    return FormantTrack(times=np.asarray(fm.xs(), dtype=float), freqs=freqs, bandwidths=bandwidths,
                        time_step=float(fm.dx), first_time=float(fm.x1))


def bandwidth_plausible(bandwidths: np.ndarray) -> np.ndarray:
    """带宽取值在 BANDWIDTH_RANGE_HZ 内的帧（NaN 视为不可信）。"""
    low, high = BANDWIDTH_RANGE_HZ
    bandwidths = np.asarray(bandwidths, dtype=float)
    return np.isfinite(bandwidths) & (bandwidths >= low) & (bandwidths <= high)


# ---------------- 有效帧与上限选择 ----------------

def outlier_mask(track: np.ndarray, window: int = OUTLIER_FILTER_FRAMES,
                 deviation: float = OUTLIER_DEVIATION) -> np.ndarray:
    """离群点：偏离 5 帧中值滤波超过 20% 的帧（NaN 帧不参与也不判为离群）。"""
    n = len(track)
    half = window // 2
    mask = np.zeros(n, dtype=bool)
    for i in range(n):
        if not np.isfinite(track[i]):
            continue
        neighborhood = track[max(0, i - half):i + half + 1]
        median = float(np.median(neighborhood[np.isfinite(neighborhood)]))
        if np.isfinite(median) and abs(track[i] - median) > deviation * median:
            mask[i] = True
    return mask


def align_frame_mask(mask: np.ndarray, width: int) -> np.ndarray:
    """把打分帧掩码对齐到候选上限自己的 Formant 帧网格宽度。

    Praat 的 Formant 帧网格随上限有 ±1 帧与 x1 漂移（短音频上可见），尾部
    多出的帧丢弃、缺少的帧按无效帧补齐，掩码只作打分帧筛选，不影响网格语义。
    """
    if width == len(mask):
        return mask
    if width < len(mask):
        return mask[:width]
    return np.pad(mask, (0, width - len(mask)), constant_values=False)


def trajectory_score(t: np.ndarray, formants: np.ndarray) -> float:
    """候选打分：每个共振峰对时间做三次多项式拟合，残差均方根 ÷ 该共振峰中位数，三个相加。

    得分越低轨迹越平滑；用于在 ceiling 候选中挑选共振峰轨迹最一致的分析结果。
    """
    total = 0.0
    for k in range(formants.shape[0]):
        y = formants[k]
        coefficients = np.polyfit(t, y, 3)
        residuals = np.polyval(coefficients, t) - y
        total += float(np.sqrt(np.mean(residuals ** 2))) / float(np.median(y))
    return total


def f3f4_score(formants: np.ndarray) -> float:
    """候选打分（第二标准）：各帧 20·log10(F3) 与 20·log10(F4) 的方差和。

    得分越低 F3/F4 追踪越稳定（Feinberg 2019）；与轨迹平滑度独立，
    用于交叉校验 ceiling 选择。
    """
    decibels = 20.0 * np.log10(formants[2:4])
    return float(np.var(decibels, axis=1).sum())


def burg_cache(snd):
    """按 ceiling 缓存 Burg 的 (F1–F4, B1–B4)；帧网格与 ceiling 无关，各候选完全对齐。"""
    cache: dict[float, tuple[np.ndarray, np.ndarray]] = {}

    def get(ceiling: float) -> tuple[np.ndarray, np.ndarray]:
        key = round(float(ceiling), 6)
        if key not in cache:
            cache[key] = formant_arrays(to_formant_burg(snd, key))
        return cache[key]

    return get


def select_ceiling(burg, times: np.ndarray, frames: np.ndarray, default: float,
                   label: str, vowel_window: tuple[float, float, float, float] | None = None
                   ) -> tuple[float, dict[float, float | None], str | None, str]:
    """在默认 ceiling ±500 Hz 的候选中打分选值。

    返回 (所选 ceiling, 各候选轨迹平滑度得分, 告警文字或 None, ceilingCriteria)。
    打分帧由 frames 给出（元音区间内且非低能量）。候选合格条件：有效帧 ≥
    MIN_VALID_FRAMES、逐帧 F1<F2<F3；vowel_window 给定时（单韵母测量已知
    目标元音，窗口取 vowel_expected_window）要求有效帧 F1/F2 中位数落在该
    元音的期望范围（校准过的可信范围本身即排除塌缩解）；未给定时（目标
    元音未知，如整条录音的轨迹端点、复合韵母）改用 F2 带宽可信性拒绝
    （B2/F2 中位数之比不超过 CEILING_MAX_B2_F2_RATIO，见该常量注释）。
    合格候选取轨迹平滑度最优；无合格候选时回退默认值并给出告警。
    ceilingCriteria 记录 f3f4 稳定性第二标准（f3f4_score）与轨迹平滑度是否选中同一候选：
    一致为 "f3f4_agree"，不一致保留平滑度结果并标注 "topology"，回退默认值为 "default"。
    """
    candidates = [default + k * CEILING_STEP
                  for k in range(int(-CEILING_SEARCH_RANGE / CEILING_STEP),
                                 int(CEILING_SEARCH_RANGE / CEILING_STEP) + 1)]
    scores: dict[float, float | None] = {}
    f3f4_scores: dict[float, float | None] = {}
    for candidate in candidates:
        frequencies_all, bandwidths_all = burg(candidate)
        candidate_frames = align_frame_mask(frames, frequencies_all.shape[1])
        formant4 = frequencies_all[:4, candidate_frames]
        valid = np.isfinite(formant4[:3]).all(axis=0)
        if int(valid.sum()) < MIN_VALID_FRAMES:
            scores[candidate] = None
            f3f4_scores[candidate] = None
            continue
        values = formant4[:, valid]
        if not np.all((values[0] < values[1]) & (values[1] < values[2])):
            scores[candidate] = None
            f3f4_scores[candidate] = None
            continue
        f2_median = float(np.median(values[1]))
        f1_median = float(np.median(values[0]))
        if vowel_window is not None:
            if not (vowel_window[0] <= f1_median <= vowel_window[1]
                    and vowel_window[2] <= f2_median <= vowel_window[3]):
                scores[candidate] = None
                f3f4_scores[candidate] = None
                continue
        else:
            b2_median = float(np.nanmedian(bandwidths_all[1, candidate_frames][valid]))
            if not (np.isfinite(b2_median) and b2_median <= CEILING_MAX_B2_F2_RATIO * f2_median):
                scores[candidate] = None
                f3f4_scores[candidate] = None
                continue
        candidate_times = align_frame_mask(times, frequencies_all.shape[1])
        scores[candidate] = trajectory_score(candidate_times[candidate_frames][valid], values[:3])
        f3f4_scores[candidate] = f3f4_score(values) if np.isfinite(values[2:]).all() else None
    qualified = {c: s for c, s in scores.items() if s is not None}
    if qualified:
        chosen = min(qualified, key=qualified.get)
        f3f4_qualified = {c: s for c, s in f3f4_scores.items() if s is not None}
        agree = bool(f3f4_qualified) and min(f3f4_qualified, key=f3f4_qualified.get) == chosen
        return chosen, scores, None, ("f3f4_agree" if agree else "topology")
    if vowel_window is not None:
        warning = (f"韵母 {label} 没有满足元音期望范围与 F1<F2<F3 的 "
                   f"ceiling 候选，回退默认 {default:.0f} Hz")
    else:
        warning = (f"韵母 {label} 没有满足带宽可信、F1<F2<F3 且有效帧 ≥ {MIN_VALID_FRAMES} 的 "
                   f"ceiling 候选，回退默认 {default:.0f} Hz")
    return default, scores, warning, "default"


def low_level_frames(x: np.ndarray, sr: int, aln: common.Alignment,
                     times: np.ndarray) -> np.ndarray:
    """低能量帧（common.short_time_level_db + low_level_mask）：电平比所在音节最大电平
    低 30 dB 以上；不在任何音节内的帧按全录音最大电平比较。"""
    level = common.short_time_level_db(x, sr, times)
    mask = common.low_level_mask(level, times, 0.0, aln.duration)
    for si, syllable in enumerate(aln.syllables):
        limit = aln.syllables[si + 1].t0 if si + 1 < len(aln.syllables) else aln.duration
        inside = (times >= syllable.t0) & (times < limit)
        if inside.any():
            mask[inside] = common.low_level_mask(level, times, syllable.t0, limit)[inside]
    return mask


def f0_nearest(f0_times: np.ndarray, f0: np.ndarray, t_query: np.ndarray) -> np.ndarray:
    """每个查询时刻取最近 F0 帧的值（无声帧为 NaN，不当作 0）。"""
    idx = np.abs(f0_times[:, None] - np.asarray(t_query)[None, :]).argmin(axis=0)
    return f0[idx]


# ---------------- 单个韵母 ----------------

@dataclass
class VowelFormants:
    """单个韵母的共振峰分析结果（vowel_formants 的返回值，供发声态等模块复用）。

    所有数组只含元音区间（common.vowel_interval）内的 Burg 帧，按时间升序。
    """
    label: str              # 韵母标签（无韵母段时为音节拼音）
    ceiling_hz: float       # 该韵母自动选中的 formant ceiling（Hz）
    t0: float               # 元音区间起点（秒，可能后移到首个有声帧）
    t1: float               # 元音区间终点（秒，可能沿有效帧延伸）
    start_source: str       # 起点来源："first_voiced" | "alignment"
    end_source: str         # 终点来源："voicing_extended" | "alignment"
    times: np.ndarray       # 帧中心时间（秒）
    freqs: np.ndarray       # F1–F4 频率（4×n，Hz；Burg 缺失的峰为 NaN）
    bands: np.ndarray       # B1–B4 带宽（4×n，Hz；缺失为 NaN）
    valid: np.ndarray       # 有效帧标志（n）：非低能量且 F1–F3 均非离群点，
                            # 与 07 图的有效帧同一规则；无效帧的值仅供参考
    f0: np.ndarray          # 每帧 F0（Hz，最近 F0 帧取值；无声/嘎裂帧为 NaN）


def vowel_formants(x: np.ndarray, sr: int, aln: common.Alignment, syll_index: int,
                   profile: common.SpeakerProfile) -> VowelFormants:
    """第 syll_index 个音节韵母的共振峰（发声态等模块与本模块 generate 共用的同一份计算）。

    区间用 common.vowel_interval，ceiling 在 profile.formant_ceiling ±500 Hz 内自动选择，
    有效帧 = 区间内 且 非低能量 且 非离群点（与 07 图同一规则）。
    """
    syllable = aln.syllables[syll_index]
    final = syllable.final
    interval = common.vowel_interval(aln, syll_index, x, sr, profile)
    snd = common.to_sound(x, sr)
    pitch = common.pitch_filtered_ac(snd, profile)
    f0_times, f0 = common.pitch_arrays(pitch)
    times = np.asarray(to_formant_burg(snd, profile.formant_ceiling).xs(), dtype=float)
    burg = burg_cache(snd)
    low_level = low_level_frames(x, sr, aln, times)
    label = final.label if final else syllable.symbol
    in_span = (times >= interval.t0) & (times <= interval.t1)
    chosen, _, _, _ = select_ceiling(burg, times, in_span & ~low_level,
                                     profile.formant_ceiling, label)
    grid = burg(chosen)
    # 候选上限的帧网格与基础网格可能有 ±1 帧漂移：按两者较小宽度对齐后切片
    width = min(grid[0].shape[1], len(in_span))
    mask = in_span[:width]
    freqs, bands = (a[:, :width][:, mask].copy() for a in grid)
    outliers = np.vstack([outlier_mask(freqs[k]) for k in range(3)])
    valid = ~low_level[:width][mask] & ~outliers.any(axis=0)
    span_times = times[:width][mask]
    return VowelFormants(label=label, ceiling_hz=chosen,
                         t0=interval.t0, t1=interval.t1,
                         start_source=interval.start_source, end_source=interval.end_source,
                         times=span_times, freqs=freqs, bands=bands, valid=valid,
                         f0=f0_nearest(f0_times, f0, span_times))
