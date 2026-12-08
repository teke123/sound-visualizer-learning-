"""SwiftF0 基频提取（与 Praat filtered AC 管线并行的第二提取器）。

模型与后处理口径均对齐 VoxFigura 的录音基频分析（references/VoxFigura 研究
分篇 06 §1，engine/swift_pitch.py 与 engine/onnx_inference.extract_swift_f0_50hz）：
- 模型：SwiftF0 0.3.0 ONNX（MIT 许可，PyPI 包 swift-f0 自带 model.onnx，与
  VoxFigura 使用的 swift-f0-0.3.0.onnx 哈希一致）；输入 16 kHz 单声道，
  原生帧移 16 ms（256 样本），频率范围 46.875–2093.75 Hz，置信度 ≥ 0.5 判有声；
- 输出：按 VoxFigura /models/swift-f0 路由的口径重排到 20 ms 网格（50 Hz 帧率，
  帧中心 (i+0.5)·20 ms），未置信帧无声（Hz 记 NaN）；
- 后处理（extract_swift_f0_50hz 同款）：逐帧 RMS 门控（帧中心 ±10 ms 窗，
  下限 max(0.004, 峰值 RMS×0.035)）剔除静音段误检；剔除被无声段包围的
  1–2 帧倍频/半频毛刺（偏离有效帧中位数 2.4 倍以上）；有效帧线性内插到
  20 ms 网格并限幅到模型范围。

与本项目 Praat 管线（f0_pipeline，filtered AC + 四步清洗）的关系：两条管线
并行存在，评测与标定评分继续走 f0_pipeline（需要候选强度与清洗语义），
SwiftF0 经特征读取接口独立输出，供对比与研究。
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

import numpy as np

from app.acoustics import transcode

TARGET_RATE_HZ = 16000          # SwiftF0 输入采样率（模型口径）
STEP_SEC = 0.020                # 输出帧移：50 Hz 帧率（VoxFigura step_ms: 20）
FMIN_HZ = 46.875                # 模型原生范围下限
FMAX_HZ = 2093.75               # 模型原生范围上限
VOICED_CONFIDENCE = 0.5         # 有声判定的置信度下限
SILENCE_RMS_FLOOR = 0.004       # RMS 门控下限
SILENCE_RMS_PEAK_RATIO = 0.035  # RMS 门控相对峰值比例
RMS_WINDOW_SEC = 0.010          # 逐帧 RMS 的半窗长（帧中心 ±10 ms）
GLITCH_MAX_FRAMES = 2           # 视为毛刺的最大连续帧数
GLITCH_OCTAVE_RATIO = 2.4       # 毛刺判定：偏离中位数该倍数以上

MODEL_NAME = "SwiftF0"

_lock = threading.Lock()
_detector = None


@dataclass
class SwiftF0Track:
    """一次 SwiftF0 提取的结果（20 ms 输出网格）。"""
    times: np.ndarray              # (n,) 秒，帧中心 (i+0.5)·STEP_SEC
    f0: np.ndarray                 # (n,) Hz，NaN＝无声
    confidence: np.ndarray         # (n,) 模型置信度，无声帧 0
    duration: float                # 音频时长（秒）
    range_hz: tuple[float, float] = field(default=(FMIN_HZ, FMAX_HZ))


def _get_detector():
    global _detector
    if _detector is None:
        with _lock:
            if _detector is None:
                from swift_f0 import SwiftF0

                # spin=False：线程池在调用间隙休眠，适合与评分管线共享的服务进程
                _detector = SwiftF0(spin=False)
    return _detector


def _to_16k(samples: np.ndarray, sample_rate: int) -> np.ndarray:
    if sample_rate == TARGET_RATE_HZ:
        return np.asarray(samples, dtype=np.float32)
    from math import gcd
    from scipy.signal import resample_poly

    divisor = gcd(sample_rate, TARGET_RATE_HZ)
    return resample_poly(np.asarray(samples, dtype=float),
                         TARGET_RATE_HZ // divisor, sample_rate // divisor).astype(np.float32)


def _drop_silence_false_hits(x16: np.ndarray, times: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """RMS 门控：响度接近峰值的语音帧之外的低能量误检置为无效（无有效帧时保持原判）。"""
    if len(x16) < 160 or not valid.any():
        return valid
    half = 160  # ±10 ms @ 16 kHz
    centers = np.round(times * TARGET_RATE_HZ).astype(int)
    frame_rms = np.array([
        float(np.sqrt(np.mean(x16[max(0, c - half):min(len(x16), c + half)] ** 2)))
        for c in centers
    ])
    peak = float(frame_rms.max())
    if peak <= 1e-4:
        return valid
    floor = max(SILENCE_RMS_FLOOR, peak * SILENCE_RMS_PEAK_RATIO)
    gated = valid & (frame_rms >= floor)
    return gated if gated.any() else valid


def _drop_isolated_octave_glitches(values: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """剔除被无声段包围的 1–2 帧极端倍频/半频毛刺（全部帧偏离中位 2.4 倍以上）。"""
    if int(valid.sum()) < 4:
        return valid
    median_f0 = float(np.median(values[valid]))
    cleaned = valid.copy()
    n = len(valid)
    i = 0
    while i < n:
        if not valid[i]:
            i += 1
            continue
        end = i
        while end < n and valid[end]:
            end += 1
        if end - i <= GLITCH_MAX_FRAMES:
            segment = values[i:end]
            if np.all((segment > median_f0 * GLITCH_OCTAVE_RATIO)
                      | (segment < median_f0 / GLITCH_OCTAVE_RATIO)):
                cleaned[i:end] = False
        i = end
    return cleaned if cleaned.any() else valid


def extract_track_from_samples(samples: np.ndarray, sample_rate: int) -> SwiftF0Track:
    """PCM 样本 → SwiftF0 20 ms 网格轨迹。"""
    x16 = _to_16k(samples, sample_rate)
    result = _get_detector().detect(x16, TARGET_RATE_HZ, fmin=FMIN_HZ, fmax=FMAX_HZ)
    native_times = np.asarray(result.timestamps, dtype=float)
    pitch = np.asarray(result.pitch_hz, dtype=float)
    confidence = np.asarray(result.confidence, dtype=float)

    valid = (confidence >= VOICED_CONFIDENCE) & np.isfinite(pitch) & (pitch > 0)
    valid = _drop_silence_false_hits(x16, native_times, valid)
    valid = _drop_isolated_octave_glitches(pitch, valid)

    n_frames = max(1, int(np.ceil(len(x16) / TARGET_RATE_HZ / STEP_SEC)))
    target_times = (np.arange(n_frames) + 0.5) * STEP_SEC
    voiced_prob = np.interp(target_times, native_times, valid.astype(float))
    voiced = voiced_prob >= VOICED_CONFIDENCE
    f0 = np.interp(target_times, native_times[valid], pitch[valid]) if valid.any() \
        else np.zeros(n_frames)
    f0 = np.where(voiced, np.clip(f0, FMIN_HZ, FMAX_HZ), np.nan)
    confidence_grid = np.where(
        voiced,
        np.interp(target_times, native_times, confidence, left=0.0, right=0.0),
        0.0,
    )
    return SwiftF0Track(times=target_times, f0=f0, confidence=confidence_grid,
                        duration=len(x16) / TARGET_RATE_HZ)


def extract_track(wav_path) -> SwiftF0Track:
    """规范化 WAV → SwiftF0 20 ms 网格轨迹。"""
    samples = transcode.read_pcm_samples(wav_path)
    return extract_track_from_samples(samples, transcode.SAMPLE_RATE)
