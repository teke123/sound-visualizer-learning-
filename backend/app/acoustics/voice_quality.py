"""发声质量声学指标测量：CPP / HNR / 校正谐波差 H1*−H2* / H1*−A1* / 谱倾斜。

五项指标全部为确定性信号处理（无模型依赖），算法出处：
  - 倒谱峰突出度 CPP：Hillenbrand (1994)
  - 谐噪比 HNR：Boersma (1993)，Hann 窗自相关归一
  - 共振峰校正谐波差：Iseli, Shue & Alwan (2007)
  - 谱倾斜：0.1–4.0 kHz 倒谱提升包络线性回归（dB/kHz）

共同前处理：F0 轨迹（统一 f0_pipeline）→ 仅有声帧叠加平均（LTO）窄带功率谱
→ 倒谱提升平滑包络 → 谐波标记 H1/H2/H4/A1/A2/A3 上的谐波差与 Iseli 校正。

本模块与前端 src/audio/voiceQuality.ts 为同一套公式与同一组常量（两侧同名
常量需同步修改）；测试断言两侧在同一合成音频上的指标偏差在容差内。
校正所需共振峰由调用方传入（产品线用 acoustics.formants 的实测值）。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# ---- 以下常量与 src/audio/voiceQuality.ts 逐一对应，改一侧必须同步另一侧 ----
VQ_WINDOW_SEC = 0.04          # 分析窗长（秒）：40ms Hann 窗
VQ_HOP_SEC = 0.025            # 逐帧指标（CPP/HNR）帧移（秒）
VQ_LIFTER_CUTOFF_SEC = 0.0011  # 倒谱包络提升截止 quefrency（秒）
CPP_REGRESSION_QUEF_SEC = (0.001, 0.022)   # CPP 回归 quefrency 范围
CPP_PEAK_F0_RANGE_HZ = (55.0, 520.0)       # CPP 峰值搜索的 F0 范围
TILT_BAND_HZ = (100.0, 4000.0)             # 谱倾斜回归频带
VQ_SILENCE_ENERGY = 1e-8                   # 帧静音门限（rms²）
HNR_PEAK_FLOOR = 0.3                       # 自相关峰下限
HNR_R_CLAMP = (0.01, 0.999)                # 峰值钳制范围
HNR_WINDOW_AC_FLOOR = 0.08                 # 窗自相关归一化下限
HARMONIC_TOL_REL = 0.14                    # 谐波标记容差：max(18, 0.14·f)
HARMONIC_TOL_ABS_HZ = 18.0
H4_TOL_MULT = 1.25                         # H4 容差放宽倍数
A_TOL_REL = 0.85                           # A1–A3 容差：max(0.85·f0, 95)
A_TOL_ABS_HZ = 95.0
ISELI_BW_FLOOR_BASE_HZ = 50.0              # Iseli 校正带宽下限 max(B, 50+0.05·F)
ISELI_BW_FLOOR_REL = 0.05


@dataclass
class VqFormants:
    """校正用共振峰口径（Hz）；None 项跳过对应校正。"""
    f1: float | None = None
    b1: float | None = None
    f2: float | None = None
    b2: float | None = None
    f3: float | None = None
    b3: float | None = None


@dataclass
class VqMarker:
    key: str
    freq_hz: float
    db: float


@dataclass
class VoiceQualityResult:
    """五项指标与口径回执。"""
    cpp_db: float | None
    hnr_db: float | None
    h1_star_minus_h2_star_db: float | None
    h1_star_minus_a1_star_db: float | None
    spectral_tilt_db_per_khz: float | None
    f0_median_hz: float | None
    evaluated_frames: int
    voiced_frames: int
    window_ms: float
    hop_ms: float
    nfft: int
    bin_hz: float
    start_sec: float
    end_sec: float
    markers: list[VqMarker]
    formants: VqFormants

    def to_dict(self) -> dict:
        f = self.formants
        return {
            "windowMs": round(self.window_ms, 1),
            "hopMs": round(self.hop_ms, 1),
            "nfft": self.nfft,
            "binHz": round(self.bin_hz, 4),
            "startSec": round(self.start_sec, 3),
            "endSec": round(self.end_sec, 3),
            "evaluatedFrames": self.evaluated_frames,
            "voicedFrames": self.voiced_frames,
            "f0MedianHz": _round(self.f0_median_hz, 1),
            "cppDb": _round(self.cpp_db, 2),
            "hnrDb": _round(self.hnr_db, 2),
            "h1StarMinusH2StarDb": _round(self.h1_star_minus_h2_star_db, 2),
            "h1StarMinusA1StarDb": _round(self.h1_star_minus_a1_star_db, 2),
            "spectralTiltDbPerKhz": _round(self.spectral_tilt_db_per_khz, 2),
            "markers": [
                {"key": m.key, "freqHz": round(m.freq_hz, 1), "db": round(m.db, 2)}
                for m in self.markers
            ],
            "formants": {
                "f1": _round(f.f1, 1), "b1": _round(f.b1, 1),
                "f2": _round(f.f2, 1), "b2": _round(f.b2, 1),
                "f3": _round(f.f3, 1), "b3": _round(f.b3, 1),
            },
        }


def _round(v: float | None, digits: int) -> float | None:
    return round(float(v), digits) if v is not None else None


def _hann(n: int) -> np.ndarray:
    i = np.arange(n, dtype=float)
    return 0.5 - 0.5 * np.cos(2 * np.pi * i / max(1, n - 1))


def _parabolic(ym1: float, y0: float, yp1: float) -> tuple[float, float]:
    denom = ym1 - 2 * y0 + yp1
    shift = float(np.clip(0.5 * (ym1 - yp1) / denom, -0.5, 0.5)) if abs(denom) > 1e-12 else 0.0
    return shift, float(y0 - 0.25 * (ym1 - yp1) * shift)


def _median(values: list[float]) -> float | None:
    finite = [v for v in values if np.isfinite(v)]
    if not finite:
        return None
    return float(np.median(finite))


def formant_gain_db_iseli2007(f_hz: float, formants: VqFormants, sample_rate: int) -> float:
    """Iseli (2007) 共振峰增益 L(f)：F1–F3 二阶谐振器组在 f 的传输幅度（dB）。"""
    omega = 2 * np.pi * f_hz / sample_rate
    gain_db = 0.0
    for fi, bi in ((formants.f1, formants.b1), (formants.f2, formants.b2),
                   (formants.f3, formants.b3)):
        if fi is None or not np.isfinite(fi) or fi <= 0:
            continue
        bw = max(bi if bi is not None else ISELI_BW_FLOOR_BASE_HZ,
                 ISELI_BW_FLOOR_BASE_HZ + ISELI_BW_FLOOR_REL * fi)
        r = np.exp(-np.pi * bw / sample_rate)
        omega_i = 2 * np.pi * fi / sample_rate
        num = (1 - 2 * r * np.cos(omega_i) + r ** 2) ** 2
        d1 = 1 - 2 * r * np.cos(omega - omega_i) + r ** 2
        d2 = 1 - 2 * r * np.cos(omega + omega_i) + r ** 2
        gain_db += 10 * np.log10(max(1e-8, num / max(1e-12, d1 * d2)))
    return gain_db


def _hann_window_autocorr(lag: int, n: int) -> float:
    u = lag / n
    if u >= 1:
        return 0.0
    return (1 - u) * (2 / 3 + (1 / 3) * np.cos(2 * np.pi * u)) + np.sin(2 * np.pi * u) / (2 * np.pi)


def _frame_cpp_db(db_spectrum: np.ndarray, sample_rate: int) -> float | None:
    """Hillenbrand (1994)：dB 谱实倒谱相对 quefrency 回归线的最大突出度。"""
    cepstrum = np.fft.ifft(db_spectrum)
    cep_db = 20 * np.log10(np.maximum(np.abs(cepstrum), 1e-6))

    q_min = max(2, int(np.floor(CPP_REGRESSION_QUEF_SEC[0] * sample_rate)))
    q_max = min(len(db_spectrum) // 2 - 2, int(np.ceil(CPP_REGRESSION_QUEF_SEC[1] * sample_rate)))
    if q_max <= q_min + 4:
        return None
    q = np.arange(q_min, q_max + 1, dtype=float)
    y = cep_db[q_min:q_max + 1]
    slope, intercept = np.polyfit(q, y, 1)

    p_min = max(q_min + 1, int(np.floor(sample_rate / CPP_PEAK_F0_RANGE_HZ[1])))
    p_max = min(q_max - 1, int(np.ceil(sample_rate / CPP_PEAK_F0_RANGE_HZ[0])))
    if p_max <= p_min:
        return None
    prominence = cep_db[p_min:p_max + 1] - (intercept + slope * np.arange(p_min, p_max + 1))
    return float(prominence.max())


def _frame_hnr_db(x_ext: np.ndarray, start: int, window: np.ndarray,
                  sample_rate: int, f0_hz: float) -> float | None:
    """Boersma (1993)：给定 F0 邻域内加窗自相关峰 → 窗自相关归一 → 10·log10(r/(1−r))。

    x_ext 为区间样本右侧补零延长的数组（索引 0 = 区间起点），start 为帧起点
    在该数组中的偏移。
    """
    window_len = len(window)
    windowed = x_ext[start:start + window_len] * window
    energy = float(np.sum(windowed ** 2))
    if energy < 1e-9:
        return None

    nfft2 = 1 << int(np.ceil(np.log2(window_len * 2)))
    spectrum = np.fft.fft(windowed, nfft2)
    autocorr = np.fft.ifft(np.abs(spectrum) ** 2).real
    r0 = autocorr[0]
    if r0 <= 1e-12:
        return None

    lo_lag = max(2, int(np.floor(sample_rate / (f0_hz * 1.35))))
    hi_lag = min(int(window_len * 0.72), int(np.ceil(sample_rate / (f0_hz * 0.7))))
    if hi_lag <= lo_lag + 2:
        return None

    def normalized(lag: int) -> float:
        norm = max(HNR_WINDOW_AC_FLOOR, _hann_window_autocorr(lag, window_len))
        return min(0.9995, (autocorr[lag] / r0) / norm)

    lags = np.arange(lo_lag, hi_lag + 1)
    values = np.array([normalized(int(lag)) for lag in lags])
    best = int(np.argmax(values))
    best_lag = int(lags[best])
    best_val = float(values[best])
    if best_val < HNR_PEAK_FLOOR:
        return None
    _, peak = _parabolic(normalized(best_lag - 1), best_val, normalized(best_lag + 1))
    r = min(HNR_R_CLAMP[1], max(HNR_R_CLAMP[0], peak))
    return float(10 * np.log10(r / (1 - r)))


def _peak_near_target_db(mag_db: np.ndarray, bin_hz: float, target_hz: float,
                         tolerance_hz: float) -> tuple[float, float] | None:
    min_bin = max(1, int(np.floor((target_hz - tolerance_hz) / bin_hz)))
    max_bin = min(len(mag_db) - 2, int(np.ceil((target_hz + tolerance_hz) / bin_hz)))
    if max_bin < min_bin:
        return None
    best_bin = min_bin + int(np.argmax(mag_db[min_bin:max_bin + 1]))
    shift, peak = _parabolic(mag_db[best_bin - 1], mag_db[best_bin], mag_db[best_bin + 1])
    return (best_bin + shift) * bin_hz, peak


def _cepstral_smooth_envelope(slice_db: np.ndarray, bin_hz: float) -> np.ndarray:
    """叠加平均 dB 谱的倒谱提升平滑包络（Hann 余弦截止提升窗）。

    dB 谱（偶对称镜像到全长）→ 实倒谱（IFFT）→ 低 quefrency 提升 → 正变换回谱域。
    """
    m = len(slice_db)
    nfft = 1 << int(np.ceil(np.log2(m * 2)))
    half = nfft // 2
    mirrored = np.zeros(nfft)
    mirrored[:m] = slice_db
    mirrored[m:half + 1] = slice_db[-1]
    mirrored[half + 1:] = mirrored[1:half][::-1]          # 偶对称镜像（half 为 self 对称点）

    cepstrum = np.fft.ifft(mirrored).real
    q_cut = max(4, int(round(VQ_LIFTER_CUTOFF_SEC * (nfft * bin_hz))))
    q = np.arange(1, half + 1)
    lifter = np.where(q < q_cut, 0.5 + 0.5 * np.cos(np.pi * q / q_cut), 0.0)
    cepstrum[1:half + 1] *= lifter                        # 含 q = half 的 self 对称点
    cepstrum[half + 1:] *= lifter[:-1][::-1]              # re[nfft−q] *= w(q)，q = 1..half−1
    envelope = np.fft.fft(cepstrum).real
    return envelope[:m]


def measure_voice_quality(
    samples: np.ndarray,
    sample_rate: int,
    f0_times: np.ndarray,
    f0_hz: np.ndarray,
    formants: VqFormants,
    *,
    start_sec: float | None = None,
    end_sec: float | None = None,
) -> VoiceQualityResult:
    """对给定 PCM 与 F0 轨迹计算五项发声质量指标。

    f0_times / f0_hz：F0 轨迹（无声帧 hz 为 NaN），时间轴与 samples 一致；
    formants：校正用共振峰口径（产品线为实测值）。
    """
    total_sec = len(samples) / max(1, sample_rate)
    s0 = max(0.0, min(total_sec, start_sec if start_sec is not None else 0.0))
    s1 = max(s0 + 0.03, min(total_sec, end_sec if end_sec is not None else total_sec))
    i0 = max(0, int(np.floor(s0 * sample_rate)))
    i1 = min(len(samples), int(np.ceil(s1 * sample_rate)))

    # 取整规则与前端一致（floor(x+0.5)，避免 44.1kHz 下 0.5 步长时 Python/JS 舍入分叉）
    window_len = max(1, int(np.floor(VQ_WINDOW_SEC * sample_rate + 0.5)))
    hop = max(1, int(np.floor(VQ_HOP_SEC * sample_rate + 0.5)))
    nfft = 1 << int(np.ceil(np.log2(max(window_len * 2, sample_rate * 0.12))))
    bin_hz = sample_rate / nfft
    bins = min(nfft // 2, int(np.floor((sample_rate / 2) / bin_hz)) + 1)
    window = _hann(window_len)

    # 区间样本 + 右侧补零（帧尾越出区间时按 0 处理，与前端一致）
    x_ext = np.zeros((i1 - i0) + window_len, dtype=float)
    x_ext[:i1 - i0] = samples[i0:i1]

    cpp_list: list[float] = []
    hnr_list: list[float] = []
    f0_list: list[float] = []
    accum_power = np.zeros(bins)
    evaluated = 0
    voiced = 0

    for start in range(i0, i1, hop):
        frame = x_ext[start - i0:start - i0 + window_len]
        if float(np.mean(frame ** 2)) < VQ_SILENCE_ENERGY:
            continue
        evaluated += 1

        center_t = (start + window_len / 2) / sample_rate
        f0 = None
        if len(f0_times) > 0:
            idx = int(np.argmin(np.abs(f0_times - center_t)))
            if np.isfinite(f0_hz[idx]):
                f0 = float(f0_hz[idx])

        windowed = frame * window
        spectrum = np.fft.fft(windowed, nfft)
        power_full = np.abs(spectrum) ** 2
        db_full = 10 * np.log10(np.maximum(power_full, 1e-14))

        cpp = _frame_cpp_db(db_full, sample_rate)
        if cpp is not None:
            cpp_list.append(cpp)

        if f0 is not None:
            voiced += 1
            f0_list.append(f0)
            hnr = _frame_hnr_db(x_ext, start - i0, window, sample_rate, f0)
            if hnr is not None:
                hnr_list.append(hnr)
            accum_power += power_full[:bins]

    f0_median = _median(f0_list)
    markers: list[VqMarker] = []
    h1_star_h2_star: float | None = None
    h1_star_a1_star: float | None = None
    tilt: float | None = None

    if voiced > 0:
        avg_power = accum_power / voiced
        peak_power = max(float(avg_power.max()), 1e-14)
        slice_db = 10 * np.log10(np.maximum(avg_power / peak_power, 1e-14))

        if f0_median is not None:
            tol = max(HARMONIC_TOL_ABS_HZ, HARMONIC_TOL_REL * f0_median)
            a_tol = max(A_TOL_ABS_HZ, A_TOL_REL * f0_median)
            for key, target, mult in (("H1", f0_median, 1.0), ("H2", 2 * f0_median, 1.0),
                                      ("H4", 4 * f0_median, H4_TOL_MULT)):
                found = _peak_near_target_db(slice_db, bin_hz, target, tol * mult)
                if found:
                    markers.append(VqMarker(key=key, freq_hz=found[0], db=found[1]))
            for key, fi in (("A1", formants.f1), ("A2", formants.f2), ("A3", formants.f3)):
                if fi is None or fi <= 0:
                    continue
                found = _peak_near_target_db(slice_db, bin_hz, fi, a_tol)
                if found:
                    markers.append(VqMarker(key=key, freq_hz=found[0], db=found[1]))

            h1 = next((m for m in markers if m.key == "H1"), None)
            h2 = next((m for m in markers if m.key == "H2"), None)
            a1 = next((m for m in markers if m.key == "A1"), None)
            if h1 is not None and h2 is not None:
                h1_star = h1.db - formant_gain_db_iseli2007(h1.freq_hz, formants, sample_rate)
                h2_star = h2.db - formant_gain_db_iseli2007(h2.freq_hz, formants, sample_rate)
                h1_star_h2_star = h1_star - h2_star
            if h1 is not None and a1 is not None:
                h1_star = h1.db - formant_gain_db_iseli2007(h1.freq_hz, formants, sample_rate)
                a1_star = a1.db - formant_gain_db_iseli2007(a1.freq_hz, formants, sample_rate)
                h1_star_a1_star = h1_star - a1_star

        envelope = _cepstral_smooth_envelope(slice_db, bin_hz)
        lo_bin = max(1, int(np.ceil(TILT_BAND_HZ[0] / bin_hz)))
        hi_bin = min(bins - 1, int(np.floor(TILT_BAND_HZ[1] / bin_hz)))
        if hi_bin > lo_bin + 6:
            freqs_khz = np.arange(lo_bin, hi_bin + 1) * bin_hz / 1000.0
            tilt = float(np.polyfit(freqs_khz, envelope[lo_bin:hi_bin + 1], 1)[0])

    return VoiceQualityResult(
        cpp_db=_median(cpp_list),
        hnr_db=_median(hnr_list),
        h1_star_minus_h2_star_db=h1_star_h2_star,
        h1_star_minus_a1_star_db=h1_star_a1_star,
        spectral_tilt_db_per_khz=tilt,
        f0_median_hz=f0_median,
        evaluated_frames=evaluated,
        voiced_frames=voiced,
        window_ms=VQ_WINDOW_SEC * 1000,
        hop_ms=VQ_HOP_SEC * 1000,
        nfft=nfft,
        bin_hz=bin_hz,
        start_sec=s0,
        end_sec=s1,
        markers=markers,
        formants=formants,
    )
