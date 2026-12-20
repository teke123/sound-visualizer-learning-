"""共振峰轨迹：整条录音逐帧 F1–F4（参考原型 dataprep/trajectory_api.py 的
Praat Burg 主线移植；原型的 FastTrackPy 候选轨迹平滑不移植，不引入
fasttrackpy 依赖）。

主线：parselmouth Sound → To Pitch（60–500 Hz，5 ms 帧移）定有声帧 → 按有
声帧基频中位数分档取默认上限 → 在默认上限 ±500 Hz 候选里按「F2 带宽可信性
+ 轨迹平滑度」选上限（与批处理线 select_ceiling 同一实现；结果页不携带目标
元音标签，塌缩解由 CEILING_MAX_B2_F2_RATIO 的带宽可信性拒绝排除，高前元音
不再选中 [i] 型 F2 塌缩解）→ 所选上限的 Burg F1–F4 → 无声帧与离群帧（偏离
5 帧中值 20%）置缺失。序列化保留真实时间戳，不做时间归一化（归一化由前端
做）；F3/F4 只在高于前一共振峰时给出，抑制跟踪串线。
"""
from __future__ import annotations

import numpy as np

from app.acoustics import formants as formant_core

ALGORITHM_VERSION = "trajectory-v2"


def _voiced_at(times: np.ndarray, pitch) -> np.ndarray:
    """共振峰帧网格上的有声标志（按最近基频帧取值）。"""
    pitch_hz = pitch.selected_array["frequency"]
    indices = np.rint((times - pitch.x1) / pitch.dx).astype(int)
    voiced = (indices >= 0) & (indices < pitch_hz.size)
    voiced[voiced] = pitch_hz[indices[voiced]] > 0
    return voiced


def _serialize(times: np.ndarray, frequencies: np.ndarray, voiced: np.ndarray) -> list[dict | None]:
    """帧序列化：有声且 F1<F2 的帧给出 f1Hz/f2Hz；f3Hz 须高于 f2Hz、f4Hz 须
    高于 max(f2, f3) 才给出（否则 None），无声/无效帧为 None。"""
    frames: list[dict | None] = []
    for t, values, is_voiced in zip(times, frequencies.T, voiced):
        f1, f2, f3, f4 = (float(v) for v in values)
        if not (is_voiced and np.isfinite(f2) and 0 < f1 < f2):
            frames.append(None)
            continue
        f3_hz = round(f3, 1) if np.isfinite(f3) and f3 > f2 else None
        f4_floor = max(f2, f3) if np.isfinite(f3) else f2
        frames.append({
            "t": round(float(t), 4),
            "f1Hz": round(f1, 1),
            "f2Hz": round(f2, 1),
            "f3Hz": f3_hz,
            "f4Hz": round(f4, 1) if np.isfinite(f4) and f4 > f4_floor else None,
        })
    return frames


def formant_trajectory(x: np.ndarray, sr: int) -> list[dict | None]:
    """整条录音的共振峰轨迹帧（含无声/无效帧的 None 占位）。"""
    import parselmouth

    from app.acoustics.imagery import common

    snd = common.to_sound(x, sr)
    pitch = snd.to_pitch(time_step=formant_core.TIME_STEP, pitch_floor=60, pitch_ceiling=500)
    pitch_hz = pitch.selected_array["frequency"]
    voiced_hz = pitch_hz[pitch_hz > 0]
    if not voiced_hz.size:
        return []

    base = formant_core.default_ceiling(float(np.median(voiced_hz)))
    burg = formant_core.burg_cache(snd)
    fm = formant_core.to_formant_burg(snd, base)
    times = np.asarray(fm.xs(), dtype=float)
    voiced = _voiced_at(times, pitch)
    ceiling, _, _, _ = formant_core.select_ceiling(burg, times, voiced, base, "本次录音")
    frequencies, _ = burg(ceiling)
    # 所选上限的帧网格与基础网格可能有 ±1 帧漂移：按最小公共宽度对齐
    width = min(frequencies.shape[1], len(voiced), len(times))
    times, voiced = times[:width], voiced[:width]
    frequencies = frequencies[:, :width].copy()
    for track in frequencies:
        track[~voiced] = np.nan
        track[formant_core.outlier_mask(track)] = np.nan
    return _serialize(times, frequencies, voiced)
