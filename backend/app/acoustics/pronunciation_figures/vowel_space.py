"""从同一发音人的元音录音建立个人元音空间（参考原型 personalSpace 移植）。

两种输入口径共用同一套帧组装与统计构建：

- 独立元音录音（无对齐，标定会话用）：measure_vowel_take 对每条录音取
  f0 管线有声区间，整条 Burg F1–F4 与带宽 → 自动最优稳态段
  （app.acoustics.steady_segment.select_steady_segment）得到一条测量；
- 对齐语料（calibrate_vowel_space，参考发音人登记验证与 CLI 用）：Recording
  的整条帧按对齐韵母区间裁剪后走同一稳态段选择，每条 Recording 一条测量。

共振峰上限：有声 F0 中位数分档的性别默认为基础上限，在 ±500 Hz 候选里按
「元音期望范围门控（锚点元音已知，formants.EXPECTED_FORMANT_HZ，与参考语料
speakers.json 同一口径）+ 轨迹平滑度」寻优（formants.select_ceiling）；
锚点元音未知时不做范围门控，F2 带宽可信性仍排除高前元音 [i] 型 F2 塌缩解
（女声 [i] 在上限 ≤5500 Hz 时 F2 塌缩至 1900–2300）。

统计构建（calibrate_personal_vowel_space，原型 buildPersonalStats 口径）：
每锚点只用有效条目（稳定分 ≥ 0.4；全部低于下限时回退用全部）取跨条
F1–F4 中位数，并附条间离散度（两两相对差的 p50/max）；四个一声锚点等权
计算各共振峰的全局 μ/σ（总体标准差）。参考发音人表仍按 v2 结构存储
（seed._compute_speaker_baseline 形状），换算只发生在登记边界的纯函数
reference_speaker_v2 里。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from app import config
from app.acoustics import f0_pipeline, formants as formant_core, transcode
from app.acoustics.imagery import common
from app.acoustics.steady_segment import (
    anchor_dispersion, bandwidth_quality, effective_takes, select_steady_segment,
)
from .measure import Recording, SR

ANCHORS = ("i", "u", "a", "ü")
MIN_VOICED_SEC = 0.25               # 独立录音最小可用发音时长（"发音太短"判定）

# personal-anchors-v4：共振峰上限改为期望范围门控寻优口径（formants.select_ceiling，
# 与参考语料 speakers.json 一致）。破坏性变更：v3 及更早的个人标定统计是塌缩
# 口径（女声 /i/ 的 F2 低估约 30%），已标定用户需重新标定
PERSONAL_STATS_VERSION = "personal-anchors-v4"

REASON_TOO_SHORT = "没有检测到足够的持续发音，请自然、平稳地延长元音后重录"
REASON_UNMEASURABLE = "元音共振峰不可测，请用正常说话的音量重录"


# ---------------- 帧组装与单条测量 ----------------

def _take_frames(track: f0_pipeline.PitchTrack, fm: formant_core.FormantTrack,
                 t_lo: float | None = None, t_hi: float | None = None) -> np.ndarray:
    """稳态段选择的输入帧 (t, f1, f2, f3, f4, clarity)：只取基频有声且
    F1–F4 均有限的帧，clarity = min(B1、B2 的带宽质量分)；可选按对齐韵母
    区间裁剪帧时间范围。"""
    f0_at = formant_core.f0_nearest(track.times, track.f0, fm.times)
    mask = np.isfinite(f0_at) & np.isfinite(fm.freqs).all(axis=0)
    if t_lo is not None:
        mask &= fm.times >= t_lo
    if t_hi is not None:
        mask &= fm.times <= t_hi
    clarity = np.asarray(
        [min(bandwidth_quality(b1), bandwidth_quality(b2))
         for b1, b2 in zip(fm.bandwidths[0], fm.bandwidths[1])], dtype=float)
    return np.column_stack([fm.times[mask], fm.freqs[:, mask].T, clarity[mask]])


def _steady_measurement(track: f0_pipeline.PitchTrack, fm: formant_core.FormantTrack,
                        t_lo: float | None = None,
                        t_hi: float | None = None) -> dict | None:
    """一条录音（或韵母区间）的稳态段测量；无可选稳态段时返回 None。"""
    return select_steady_segment(_take_frames(track, fm, t_lo, t_hi))


def _measure_sound(snd, track: f0_pipeline.PitchTrack, t_lo: float | None, t_hi: float | None,
                   vowel: str | None = None) -> tuple[float, dict | None, float]:
    """内存音频的测量共用件：返回 (共振峰上限, 稳态段测量或 None, 最长有声段秒)。

    上限在有声音 F0 中位数分档的基础上限 ±500 Hz 内按 formants.select_ceiling
    寻优；vowel 给出锚点元音标签时按该元音期望范围门控，未知时带宽可信性
    仍排除塌缩解。"""
    runs = f0_pipeline._runs(np.isfinite(track.f0))
    voiced_sec = 0.0
    if runs:
        a, b = max(runs, key=lambda r: track.times[r[1]] - track.times[r[0]])
        voiced_sec = float(track.times[b] - track.times[a])
    voiced_f0 = track.f0[np.isfinite(track.f0)]
    base = (formant_core.default_ceiling(float(np.median(voiced_f0)))
            if voiced_f0.size else formant_core.CEILING_FEMALE_HZ)
    fm = formant_core.extract(snd, base)
    times = fm.times
    frames = np.isfinite(formant_core.f0_nearest(track.times, track.f0, times))
    ceiling, _, _, _ = formant_core.select_ceiling(
        formant_core.burg_cache(snd), times, frames, base, vowel or "元音录音",
        vowel_window=formant_core.vowel_expected_window(
            "M" if base == formant_core.CEILING_MALE_HZ else "F", vowel))
    if ceiling != base:
        fm = formant_core.extract(snd, ceiling)
    take = _steady_measurement(track, fm, t_lo, t_hi)
    return ceiling, take, voiced_sec


def _pitch_track(x: np.ndarray, sr: int) -> f0_pipeline.PitchTrack:
    return f0_pipeline.extract_track_from_sound(common.to_sound(x, sr))


def measure_vowel_take(wav_path: str | Path, vowel: str | None = None) -> dict:
    """独立元音单条录音的验收测量（无对齐）：f0 管线有声区间太短判"发音
    太短"；否则整条 Burg F1–F4 与带宽经自动最优稳态段取值，返回 f1–f4
    中位数、帧数、稳定分与选中窗时间范围。上限寻优见 _measure_sound；
    vowel 给出锚点元音标签（i/u/a/ü）时按期望范围门控。"""
    track = f0_pipeline.extract_track(wav_path)
    runs = f0_pipeline._runs(np.isfinite(track.f0))
    voiced_sec = 0.0
    if runs:
        a, b = max(runs, key=lambda r: track.times[r[1]] - track.times[r[0]])
        voiced_sec = float(track.times[b] - track.times[a])
    if voiced_sec < MIN_VOICED_SEC:
        return {"ok": False, "reason": REASON_TOO_SHORT,
                "voicedSec": round(voiced_sec, 2)}

    x = transcode.read_pcm_samples(Path(wav_path))
    ceiling, take, _ = _measure_sound(common.to_sound(x, SR), track, None, None, vowel=vowel)
    if take is None:
        return {"ok": False, "reason": REASON_UNMEASURABLE,
                "voicedSec": round(voiced_sec, 2)}
    return _take_result(take, ceiling)


def _take_result(take: dict, ceiling: float) -> dict:
    """稳态段测量 → 验收测量结果（f1–f4 与 Hz 保留 1 位小数，稳定分 3 位）。"""
    return {"ok": True,
            "f1": round(take["f1"], 1), "f2": round(take["f2"], 1),
            "f3": round(take["f3"], 1), "f4": round(take["f4"], 1),
            "nFrames": int(take["nFrames"]),
            "voicedSec": round(take["voicedSec"], 2),
            "stability": round(take["stability"], 3),
            "ceiling": ceiling,
            "windowStartT": round(take["windowStartT"], 3),
            "windowEndT": round(take["windowEndT"], 3)}


# ---------------- 统计构建（原型 buildPersonalStats 口径） ----------------

def calibrate_personal_vowel_space(takes: dict[str, list[dict]]) -> dict:
    """个人标定：各锚点的参与条目测量（measure_vowel_take 的成功输出）构建
    个人统计量。每锚点跨条中位数与标准差按有效条目计算（稳定分过滤）并附
    条间离散度；四个锚点等权得到各共振峰的全局 μ/σ（总体标准差，σ 为 0 时
    统计量不可用）；speaker_max_formant 为各条上限的中位数取整。"""
    insufficient = [v for v in ANCHORS if len(takes.get(v) or []) < 2]
    if insufficient:
        raise ValueError(f"锚点 {'、'.join(insufficient)} 的参与条目不足 2 条")

    anchors: dict = {}
    medians: dict[str, dict[str, float]] = {}
    for vowel in ANCHORS:
        items = takes[vowel]
        effective = effective_takes(items)
        med = {k: float(np.median([t[k] for t in effective])) for k in ("f1", "f2", "f3", "f4")}
        medians[vowel] = med
        dispersion = {k: (round(v, 4) if isinstance(v, float) else v)
                      for k, v in anchor_dispersion(items).items()}
        anchors[vowel] = {
            "f1Median": round(med["f1"], 1), "f2Median": round(med["f2"], 1),
            "f3Median": round(med["f3"], 1), "f4Median": round(med["f4"], 1),
            "f1Std": round(float(np.std([t["f1"] for t in effective])), 1),
            "f2Std": round(float(np.std([t["f2"] for t in effective])), 1),
            "f3Std": round(float(np.std([t["f3"] for t in effective])), 1),
            "f4Std": round(float(np.std([t["f4"] for t in effective])), 1),
            "dispersion": dispersion,
            "takes": [dict(t) for t in items],
            "nSamples": len(items),
        }

    global_stats: dict = {}
    for k in (1, 2, 3, 4):
        values = np.asarray([medians[v][f"f{k}"] for v in ANCHORS])
        std = float(values.std())
        if not std > 1e-9:
            raise ValueError("锚点共振峰标准差为零，统计量不可用")
        global_stats[f"mean{k}"] = round(float(values.mean()), 1)
        global_stats[f"std{k}"] = round(std, 1)

    ceilings = [t["ceiling"] for v in ANCHORS for t in takes[v] if "ceiling" in t]
    if not ceilings:
        raise ValueError("锚点测量缺少共振峰上限")
    return {
        "algorithmVersion": PERSONAL_STATS_VERSION,
        "anchors": anchors,
        "global": global_stats,
        "speaker_max_formant": int(round(float(np.median(ceilings)))),
    }


# ---------------- 对齐语料入口 ----------------

def calibrate_vowel_space(recordings: dict[str, Recording | list[Recording]]) -> dict:
    """对齐语料入口：每元音一条或多条 Recording。整条帧按对齐韵母区间裁剪
    后走与 measure_vowel_take 相同的稳态段选择，得到每条测量再复用同一统计
    构建（每元音至少 2 条）。"""
    takes: dict[str, list[dict]] = {}
    for vowel, recs in recordings.items():
        entries: list[dict] = []
        for rec in (recs if isinstance(recs, list) else [recs]):
            snd = common.to_sound(rec.x, SR)
            track = _pitch_track(rec.x, SR)
            final = rec.aln.syllables[0].final if rec.aln.syllables else None
            ceiling, take, voiced_sec = _measure_sound(snd, track,
                                                       final.t0 if final else None,
                                                       final.t1 if final else None,
                                                       vowel=vowel)
            if take is None:
                raise ValueError(f"元音 {vowel} 录音测量失败："
                                 + (REASON_TOO_SHORT if voiced_sec < MIN_VOICED_SEC else REASON_UNMEASURABLE))
            entries.append(_take_result(take, ceiling))
        takes[vowel] = entries
    return calibrate_personal_vowel_space(takes)


# ---------------- 登记边界换算（参考发音人 v2） ----------------

def reference_speaker_v2(source: dict) -> dict:
    """登记边界纯函数：换算为参考发音人 v2 存储结构（seed
    _compute_speaker_baseline 产出的形状），参考发音人表的存储结构保持 v2。

    输入两种口径：
    - 按元音分组的逐条测量 dict[vowel, list[{f1, f2}]]（标定文本逐音节测量，
      calibrate_path 使用）：每元音 F1/F2 取跨条中位数与跨条标准差（总体
      标准差），nSamples 为条目数；
    - 个人锚点结构（personal-anchors-v4，含 anchors 与 global）：每元音
      f1Median→f1Mean、f2Median→f2Mean 直取，overall = global 的
      mean1/std1/mean2/std2 换名。

    overall 的标准差为 0 时按 seed 语义记 1.0（避免参考区 z 换算除零）。
    """
    if isinstance(source, dict) and "anchors" in source:
        vowel_space: dict = {}
        for vowel, entry in source["anchors"].items():
            vowel_space[vowel] = {
                "f1Mean": entry["f1Median"], "f2Mean": entry["f2Median"],
                "f1Std": entry["f1Std"], "f2Std": entry["f2Std"],
                "nSamples": entry["nSamples"],
            }
        overall = {"f1Mean": source["global"]["mean1"], "f2Mean": source["global"]["mean2"],
                   "f1Std": source["global"]["std1"] or 1.0, "f2Std": source["global"]["std2"] or 1.0}
    else:
        vowel_space = {}
        overall_medians: list[tuple[float, float]] = []
        for vowel, items in source.items():
            if not items:
                continue
            f1 = float(np.median([t["f1"] for t in items]))
            f2 = float(np.median([t["f2"] for t in items]))
            overall_medians.append((f1, f2))
            vowel_space[vowel] = {
                "f1Mean": round(f1, 1), "f2Mean": round(f2, 1),
                "f1Std": round(float(np.std([t["f1"] for t in items])), 1),
                "f2Std": round(float(np.std([t["f2"] for t in items])), 1),
                "nSamples": len(items),
            }
        if not overall_medians:
            raise ValueError("没有可用的元音测量")
        f1_all = np.asarray([m[0] for m in overall_medians])
        f2_all = np.asarray([m[1] for m in overall_medians])
        overall = {"f1Mean": round(float(f1_all.mean()), 1),
                   "f2Mean": round(float(f2_all.mean()), 1),
                   "f1Std": round(float(f1_all.std()), 1) or 1.0,
                   "f2Std": round(float(f2_all.std()), 1) or 1.0}
    vowel_space["overall"] = overall
    vowel_space["algorithmVersion"] = config.ALGORITHM_VERSION
    return vowel_space
