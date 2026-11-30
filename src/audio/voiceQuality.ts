/**
 * 发声质量声学指标计算（纯 TypeScript，无模型依赖，可在主线程或 Web Worker 运行）。
 *
 * 五项指标（公开文献方法，参照思路自行实现；实现对照
 * references/VoxFigura/src/components/research/voice-quality-acoustics.ts，未逐行复制）：
 *   1. 倒谱峰突出度 CPP（Hillenbrand 1994）
 *   2. 谐噪比 HNR（Boersma 1993，Hann 窗自相关归一）
 *   3. 共振峰校正谐波差 H1*−H2*（Iseli, Shue & Alwan 2007）
 *   4. 共振峰校正谐波差 H1*−A1*（同上）
 *   5. 谱倾斜（0.1–4.0 kHz 包络线性回归斜率，dB/kHz）
 *
 * 共同前处理：F0 轨迹（由调用方提供：实时 pitchy / 后端 Praat 管线）→
 * 仅有声帧的叠加平均（LTO）窄带功率谱 + 倒谱提升平滑包络 → 谐波标记
 * H1/H2/H4/A1/A2/A3 上的谐波差与校正。
 *
 * 常量与算法口径与后端 app/acoustics/voice_quality.py 完全一致（两侧同名常量
 * 需同步修改）；单元测试断言两侧在同一合成音频上的指标偏差在容差内。
 * 本模块只用可擦除 TS 语法（node --experimental-strip-types 可直接运行，
 * 供后端一致性测试调用）。
 */

/** 分析窗长（秒）：40ms Hann 窗，覆盖 ≥55Hz 基频约 2 个周期 */
export const VQ_WINDOW_SEC = 0.04
/** 逐帧指标（CPP / HNR）帧移（秒） */
export const VQ_HOP_SEC = 0.025
/** 倒谱包络提升截止 quefrency（秒）：保留慢变谱包络，剔除谐波纹波（1/f0 ≈ 5ms） */
export const VQ_LIFTER_CUTOFF_SEC = 0.0011
/** CPP 回归 quefrency 范围（秒）与峰值搜索 F0 范围（Hz） */
export const CPP_REGRESSION_QUEF_SEC = [0.001, 0.022] as const
export const CPP_PEAK_F0_RANGE_HZ = [55, 520] as const
/** 谱倾斜回归频带（Hz） */
export const TILT_BAND_HZ = [100, 4000] as const
/** 帧静音门限（能量）：windowed rms² 低于该值跳过 */
export const VQ_SILENCE_ENERGY = 1e-8
/** HNR 自相关峰下限与归一化钳制范围 */
export const HNR_PEAK_FLOOR = 0.3
export const HNR_R_CLAMP = [0.01, 0.999] as const
/** Hann 窗自相关归一化下限（防止 lag 接近窗长时除小数放大） */
export const HNR_WINDOW_AC_FLOOR = 0.08
/** 谐波标记频率容差：max(18, 0.14·f)，H4 放宽 ×1.25，A1–A3 用 max(0.85·f0, 95) */
export const HARMONIC_TOL_REL = 0.14
export const HARMONIC_TOL_ABS_HZ = 18
export const H4_TOL_MULT = 1.25
export const A_TOL_REL = 0.85
export const A_TOL_ABS_HZ = 95
/** Iseli (2007) 校正的保守带宽下限：max(B, 50 + 0.05·F) Hz */
export const ISELI_BW_FLOOR_BASE_HZ = 50
export const ISELI_BW_FLOOR_REL = 0.05

/** 前端固定典型共振峰口径（adult 中位元音典型值，Hz）。
 * 实时链路不做 LPC 测量（算力与稳定性考虑），校正统一按此典型值，
 * 与后端实测共振峰的口径差异在 UI 文案中注明。 */
export const TYPICAL_FORMANTS_HZ = {
  f1: 500, b1: 90,
  f2: 1500, b2: 110,
  f3: 2500, b3: 170,
} as const

/** 共振峰口径（频率与带宽，Hz）；缺项跳过对应校正项 */
export interface VqFormants {
  f1?: number; b1?: number
  f2?: number; b2?: number
  f3?: number; b3?: number
}

export interface VqF0Frame {
  t: number
  f0Hz: number | null
}

export interface VqMarker {
  key: 'H1' | 'H2' | 'H4' | 'A1' | 'A2' | 'A3'
  freqHz: number
  db: number
}

export interface VqMetrics {
  /** 倒谱峰突出度（dB） */
  cppDb: number | null
  /** 谐噪比（dB） */
  hnrDb: number | null
  /** 校正谐波差 H1*−H2*（dB） */
  h1StarMinusH2StarDb: number | null
  /** 校正谐波差 H1*−A1*（dB） */
  h1StarMinusA1StarDb: number | null
  /** 谱倾斜（dB/kHz） */
  spectralTiltDbPerKhz: number | null
  /** 有声帧基频中位数（Hz） */
  f0MedianHz: number | null
  /** 评估帧数（非静音）与有声帧数 */
  evaluatedFrames: number
  voicedFrames: number
}

export interface VqResult {
  metrics: VqMetrics
  /** 所用参数（口径回执） */
  params: {
    windowMs: number
    hopMs: number
    nfft: number
    binHz: number
    /** 分析区间（秒） */
    startSec: number
    endSec: number
  }
  /** 叠加平均谱上的谐波标记位置 */
  markers: VqMarker[]
  /** 校正实际使用的共振峰口径（原样回显） */
  formantsUsed: VqFormants
}

/* ------------------------------ 基础工具 ------------------------------ */

/** 基 2 迭代 FFT（就地，n 为 2 的幂） */
export function fftRadix2(real: Float64Array, imag: Float64Array, inverse = false): void {
  const n = real.length
  for (let i = 1, rev = 0; i < n; i += 1) {
    let bit = n >> 1
    let r = rev
    while (r & bit) {
      r ^= bit
      bit >>= 1
    }
    rev = r ^ bit
    if (i < rev) {
      const tr = real[i]!; real[i] = real[rev]!; real[rev] = tr
      const ti = imag[i]!; imag[i] = imag[rev]!; imag[rev] = ti
    }
  }
  const dir = inverse ? 1 : -1
  for (let len = 2; len <= n; len <<= 1) {
    const ang = (dir * 2 * Math.PI) / len
    const wLenRe = Math.cos(ang)
    const wLenIm = Math.sin(ang)
    const half = len >> 1
    for (let start = 0; start < n; start += len) {
      let wRe = 1
      let wIm = 0
      for (let i = start; i < start + half; i += 1) {
        const j = i + half
        const uRe = real[j]! * wRe - imag[j]! * wIm
        const uIm = real[j]! * wIm + imag[j]! * wRe
        real[j] = real[i]! - uRe
        imag[j] = imag[i]! - uIm
        real[i] = real[i]! + uRe
        imag[i] = imag[i]! + uIm
        const nextRe = wRe * wLenRe - wIm * wLenIm
        wIm = wRe * wLenIm + wIm * wLenRe
        wRe = nextRe
      }
    }
  }
  if (inverse) {
    for (let i = 0; i < n; i += 1) {
      real[i] = real[i]! / n
      imag[i] = imag[i]! / n
    }
  }
}

export function medianOf(values: readonly number[]): number | null {
  const sorted = values.filter((v) => Number.isFinite(v)).sort((a, b) => a - b)
  if (sorted.length === 0) return null
  const mid = sorted.length >> 1
  return sorted.length % 2 === 1 ? sorted[mid]! : 0.5 * (sorted[mid - 1]! + sorted[mid]!)
}

function hann(i: number, n: number): number {
  return 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / Math.max(1, n - 1))
}

/** 抛物线插值精修峰值（三点位） */
function parabolicPeak(ym1: number, y0: number, yp1: number): { shift: number; peak: number } {
  const denom = ym1 - 2 * y0 + yp1
  const shift = Math.abs(denom) > 1e-12 ? Math.max(-0.5, Math.min(0.5, (0.5 * (ym1 - yp1)) / denom)) : 0
  return { shift, peak: y0 - 0.25 * (ym1 - yp1) * shift }
}

/* ------------------------------ 谱分析 ------------------------------ */

interface SpectrumPlan {
  window: Float64Array
  nfft: number
  binHz: number
  bins: number
}

function makePlan(windowLen: number, sampleRate: number, maxFreqHz: number): SpectrumPlan {
  const window = new Float64Array(windowLen)
  for (let i = 0; i < windowLen; i += 1) window[i] = hann(i, windowLen)
  const nfft = 1 << Math.ceil(Math.log2(Math.max(windowLen * 2, sampleRate * 0.12)))
  const binHz = sampleRate / nfft
  const bins = Math.min(nfft >> 1, Math.floor(maxFreqHz / binHz) + 1)
  return { window, nfft, binHz, bins }
}

/** 帧加窗功率谱（前 bins 个频点，线性功率） */
function framePowerSpectrum(
  pcm: Float32Array, i0: number, i1: number, start: number, plan: SpectrumPlan,
  re: Float64Array, im: Float64Array,
): { power: Float64Array; energy: number } {
  const { window, nfft, bins } = plan
  re.fill(0); im.fill(0)
  let energy = 0
  for (let k = 0; k < window.length; k += 1) {
    const idx = start + k
    const s = idx >= i0 && idx < i1 ? pcm[idx]! : 0
    energy += s * s
    re[k] = s * window[k]!
  }
  fftRadix2(re, im, false)
  const power = new Float64Array(bins)
  for (let b = 0; b < bins; b += 1) power[b] = re[b]! * re[b]! + im[b]! * im[b]!
  return { power, energy }
}

/** 全长 dB 功率谱（复用已算的 re/im FFT 结果），供 CPP 倒谱用 */
function fullDbSpectrum(re: Float64Array, im: Float64Array, nfft: number): Float64Array {
  const db = new Float64Array(nfft)
  for (let b = 0; b < nfft; b += 1) {
    db[b] = 10 * Math.log10(Math.max(1e-14, re[b]! * re[b]! + im[b]! * im[b]!))
  }
  return db
}

/** Hillenbrand (1994) 单帧 CPP：dB 谱实倒谱 − quefrency 回归线的最大突出度 */
function frameCppDb(dbSpectrum: Float64Array, sampleRate: number): number | null {
  const nfft = dbSpectrum.length
  const re = Float64Array.from(dbSpectrum)
  const im = new Float64Array(nfft)
  fftRadix2(re, im, true)

  const [qMinS, qMaxS] = CPP_REGRESSION_QUEF_SEC
  const qMin = Math.max(2, Math.floor(qMinS * sampleRate))
  const qMax = Math.min((nfft >> 1) - 2, Math.ceil(qMaxS * sampleRate))
  if (qMax <= qMin + 4) return null

  let sx = 0; let sy = 0; let sxx = 0; let sxy = 0
  const count = qMax - qMin + 1
  for (let q = qMin; q <= qMax; q += 1) {
    const val = 20 * Math.log10(Math.max(1e-6, Math.abs(re[q]!)))
    sx += q; sy += val; sxx += q * q; sxy += q * val
  }
  const denom = count * sxx - sx * sx
  const slope = Math.abs(denom) > 1e-12 ? (count * sxy - sx * sy) / denom : 0
  const intercept = (sy - slope * sx) / count

  const [fMin, fMax] = CPP_PEAK_F0_RANGE_HZ
  const pMin = Math.max(qMin + 1, Math.floor(sampleRate / fMax))
  const pMax = Math.min(qMax - 1, Math.ceil(sampleRate / fMin))
  if (pMax <= pMin) return null
  let best = -Infinity
  for (let q = pMin; q <= pMax; q += 1) {
    const prom = 20 * Math.log10(Math.max(1e-6, Math.abs(re[q]!))) - (intercept + slope * q)
    if (prom > best) best = prom
  }
  return Number.isFinite(best) ? best : null
}

/** Hann 窗归一化自相关（闭式，Boersma 1993 同式）：u∈[0,1) */
function hannWindowAutocorr(lag: number, n: number): number {
  const u = lag / n
  if (u >= 1) return 0
  return (1 - u) * (2 / 3 + (1 / 3) * Math.cos(2 * Math.PI * u))
    + Math.sin(2 * Math.PI * u) / (2 * Math.PI)
}

/**
 * Boersma (1993) 单帧 HNR：加窗信号自相关在给定 F0 邻域（±30%）内的峰，
 * 除以窗自相关归一后换算 10·log10(r/(1−r))。
 */
function frameHnrDb(
  pcm: Float32Array, i0: number, i1: number, start: number,
  windowLen: number, sampleRate: number, f0Hz: number,
): number | null {
  const nfft2 = 1 << Math.ceil(Math.log2(windowLen * 2))
  const re = new Float64Array(nfft2)
  const im = new Float64Array(nfft2)
  let energy = 0
  for (let k = 0; k < windowLen; k += 1) {
    const idx = start + k
    const s = idx >= i0 && idx < i1 ? pcm[idx]! : 0
    const w = hann(k, windowLen)
    re[k] = s * w
    energy += re[k]! * re[k]!
  }
  if (energy < 1e-9) return null
  fftRadix2(re, im, false)
  for (let b = 0; b < nfft2; b += 1) {
    re[b] = re[b]! * re[b]! + im[b]! * im[b]!
    im[b] = 0
  }
  fftRadix2(re, im, true)
  const r0 = re[0]!
  if (r0 <= 1e-12) return null

  const loLag = Math.max(2, Math.floor(sampleRate / (f0Hz * 1.35)))
  const hiLag = Math.min(Math.floor(windowLen * 0.72), Math.ceil(sampleRate / (f0Hz * 0.7)))
  if (hiLag <= loLag + 2) return null

  let bestLag = -1
  let bestVal = -Infinity
  for (let lag = loLag; lag <= hiLag; lag += 1) {
    const norm = Math.max(HNR_WINDOW_AC_FLOOR, hannWindowAutocorr(lag, windowLen))
    const v = Math.min(0.9995, (re[lag]! / r0) / norm)
    if (v > bestVal) { bestVal = v; bestLag = lag }
  }
  if (bestLag < 0 || bestVal < HNR_PEAK_FLOOR) return null

  const y1 = re[bestLag - 1]! / r0 / Math.max(HNR_WINDOW_AC_FLOOR, hannWindowAutocorr(bestLag - 1, windowLen))
  const y2 = bestVal
  const y3 = re[bestLag + 1]! / r0 / Math.max(HNR_WINDOW_AC_FLOOR, hannWindowAutocorr(bestLag + 1, windowLen))
  const { shift, peak } = parabolicPeak(y1, y2, y3)
  const r = Math.max(HNR_R_CLAMP[0], Math.min(HNR_R_CLAMP[1], peak))
  return 10 * Math.log10(r / (1 - r))
}

/** 叠加平均 dB 谱的倒谱提升平滑包络（Hann 余弦截止提升窗） */
function cepstralSmoothEnvelope(sliceDb: Float64Array, binHz: number): Float64Array {
  const m = sliceDb.length
  const nfft = 1 << Math.ceil(Math.log2(m * 2))
  const re = new Float64Array(nfft)
  const im = new Float64Array(nfft)
  for (let i = 0; i < m; i += 1) re[i] = sliceDb[i]!
  for (let i = m; i <= nfft >> 1; i += 1) re[i] = sliceDb[m - 1]!
  for (let i = 1; i < nfft >> 1; i += 1) re[nfft - i] = re[i]!
  fftRadix2(re, im, true)
  const effSr = nfft * binHz
  const qCut = Math.max(4, Math.round(VQ_LIFTER_CUTOFF_SEC * effSr))
  for (let q = 1; q <= nfft >> 1; q += 1) {
    const w = q < qCut ? 0.5 + 0.5 * Math.cos((Math.PI * q) / qCut) : 0
    re[q] = re[q]! * w
    re[nfft - q] = re[nfft - q]! * w
  }
  im.fill(0)
  fftRadix2(re, im, false)
  return re.slice(0, m)
}

/** 叠加平均谱上目标频率附近的峰（dB，抛物线精修）；无峰返回 null */
function peakNearTargetDb(
  magDb: Float64Array, binHz: number, targetHz: number, toleranceHz: number,
): { freqHz: number; db: number } | null {
  const minBin = Math.max(1, Math.floor((targetHz - toleranceHz) / binHz))
  const maxBin = Math.min(magDb.length - 2, Math.ceil((targetHz + toleranceHz) / binHz))
  if (maxBin < minBin) return null
  let bestBin = minBin
  let bestDb = -Infinity
  for (let b = minBin; b <= maxBin; b += 1) {
    if (magDb[b]! > bestDb) { bestDb = magDb[b]!; bestBin = b }
  }
  if (!Number.isFinite(bestDb)) return null
  const { shift, peak } = parabolicPeak(magDb[bestBin - 1]!, magDb[bestBin]!, magDb[bestBin + 1]!)
  return { freqHz: (bestBin + shift) * binHz, db: peak }
}

/**
 * Iseli, Shue & Alwan (2007) 共振峰增益 L(f)（dB）：由 F1–F3 与带宽构成的
 * 二阶谐振器组在频率 f 的传输幅度。H* = H − L(f_H)。
 */
export function formantGainDbIseli2007(
  fHz: number, formants: VqFormants, sampleRate: number,
): number {
  const omega = (2 * Math.PI * fHz) / sampleRate
  let gainDb = 0
  for (const [f, b] of [[formants.f1, formants.b1], [formants.f2, formants.b2], [formants.f3, formants.b3]] as const) {
    if (f === undefined || !(f > 0) || !Number.isFinite(f)) continue
    const bw = Math.max(b ?? ISELI_BW_FLOOR_BASE_HZ, ISELI_BW_FLOOR_BASE_HZ + ISELI_BW_FLOOR_REL * f)
    const r = Math.exp((-Math.PI * bw) / sampleRate)
    const omegaI = (2 * Math.PI * f) / sampleRate
    const num = (1 - 2 * r * Math.cos(omegaI) + r * r) ** 2
    const d1 = 1 - 2 * r * Math.cos(omega - omegaI) + r * r
    const d2 = 1 - 2 * r * Math.cos(omega + omegaI) + r * r
    gainDb += 10 * Math.log10(Math.max(1e-8, num / Math.max(1e-12, d1 * d2)))
  }
  return gainDb
}

/* ------------------------------ 主入口 ------------------------------ */

export interface VqComputeOptions {
  /** 共振峰口径；缺省用前端固定典型值（TYPICAL_FORMANTS_HZ） */
  formants?: VqFormants
  /** 分析区间（秒）；缺省整段 */
  startSec?: number
  endSec?: number
}

/**
 * 计算五项发声质量指标。输入整段（或区间）PCM 与 F0 轨迹（t 相对同一时间轴）。
 */
export function computeVoiceQuality(
  pcm: Float32Array,
  sampleRate: number,
  f0Frames: ReadonlyArray<VqF0Frame>,
  options: VqComputeOptions = {},
): VqResult {
  const totalSec = pcm.length / Math.max(1, sampleRate)
  const startSec = Math.max(0, Math.min(totalSec, options.startSec ?? 0))
  const endSec = Math.max(startSec + 0.03, Math.min(totalSec, options.endSec ?? totalSec))
  const i0 = Math.max(0, Math.floor(startSec * sampleRate))
  const i1 = Math.min(pcm.length, Math.ceil(endSec * sampleRate))

  const formantsUsed: VqFormants = options.formants ?? { ...TYPICAL_FORMANTS_HZ }
  // 取整规则与后端一致（floor(x+0.5)，避免 44.1kHz 下 0.5 步长时 JS/Python 舍入分叉）
  const windowLen = Math.max(1, Math.floor(VQ_WINDOW_SEC * sampleRate + 0.5))
  const hop = Math.max(1, Math.floor(VQ_HOP_SEC * sampleRate + 0.5))
  const plan = makePlan(windowLen, sampleRate, sampleRate / 2)

  const re = new Float64Array(plan.nfft)
  const im = new Float64Array(plan.nfft)

  // 帧网格与逐帧指标
  const cppList: number[] = []
  const hnrList: number[] = []
  const f0List: number[] = []
  const accumPower = new Float64Array(plan.bins)
  let evaluatedFrames = 0
  let voicedFrames = 0

  for (let start = i0; start < i1; start += hop) {
    const centerT = (start + windowLen / 2) / sampleRate
    const { power, energy } = framePowerSpectrum(pcm, i0, i1, start, plan, re, im)
    if (energy / windowLen < VQ_SILENCE_ENERGY) continue
    evaluatedFrames += 1

    // 帧中心最近 F0（线性扫描；轨迹帧数与分析帧数同量级）
    let f0Hz: number | null = null
    let bestDist = Infinity
    for (const fr of f0Frames) {
      const d = Math.abs(fr.t - centerT)
      if (d < bestDist) { bestDist = d; f0Hz = fr.f0Hz }
    }

    const frameDb = fullDbSpectrum(re, im, plan.nfft)
    const cpp = frameCppDb(frameDb, sampleRate)
    if (cpp !== null) cppList.push(cpp)

    if (f0Hz !== null) {
      voicedFrames += 1
      f0List.push(f0Hz)
      const hnr = frameHnrDb(pcm, i0, i1, start, windowLen, sampleRate, f0Hz)
      if (hnr !== null) hnrList.push(hnr)
      for (let b = 0; b < plan.bins; b += 1) accumPower[b] = (accumPower[b] ?? 0) + power[b]!
    }
  }

  const f0MedianHz = medianOf(f0List)
  const metrics: VqMetrics = {
    cppDb: medianOf(cppList),
    hnrDb: medianOf(hnrList),
    h1StarMinusH2StarDb: null,
    h1StarMinusA1StarDb: null,
    spectralTiltDbPerKhz: null,
    f0MedianHz,
    evaluatedFrames,
    voicedFrames,
  }
  const markers: VqMarker[] = []

  if (voicedFrames > 0) {
    // 叠加平均窄带功率谱（有声帧）→ 峰值归一 dB
    const sliceDb = new Float64Array(plan.bins)
    let peakPow = 1e-14
    for (let b = 0; b < plan.bins; b += 1) {
      const avg = accumPower[b]! / voicedFrames
      if (avg > peakPow) peakPow = avg
    }
    for (let b = 0; b < plan.bins; b += 1) {
      sliceDb[b] = 10 * Math.log10(Math.max(1e-14, accumPower[b]! / voicedFrames / peakPow))
    }

    // 谐波标记
    if (f0MedianHz !== null) {
      const tol = Math.max(HARMONIC_TOL_ABS_HZ, HARMONIC_TOL_REL * f0MedianHz)
      const h1 = peakNearTargetDb(sliceDb, plan.binHz, f0MedianHz, tol)
      const h2 = peakNearTargetDb(sliceDb, plan.binHz, 2 * f0MedianHz, tol)
      const h4 = peakNearTargetDb(sliceDb, plan.binHz, 4 * f0MedianHz, tol * H4_TOL_MULT)
      const aTol = Math.max(A_TOL_ABS_HZ, A_TOL_REL * f0MedianHz)
      const gainAt = (f: number) => formantGainDbIseli2007(f, formantsUsed, sampleRate)

      if (h1) markers.push({ key: 'H1', ...h1 })
      if (h2) markers.push({ key: 'H2', ...h2 })
      if (h4) markers.push({ key: 'H4', ...h4 })
      for (const [key, f] of [['A1', formantsUsed.f1], ['A2', formantsUsed.f2], ['A3', formantsUsed.f3]] as const) {
        if (f === undefined || !(f > 0)) continue
        const a = peakNearTargetDb(sliceDb, plan.binHz, f, aTol)
        if (a) markers.push({ key, ...a })
      }

      if (h1 && h2) {
        metrics.h1StarMinusH2StarDb = (h1.db - gainAt(h1.freqHz)) - (h2.db - gainAt(h2.freqHz))
      }
      const a1 = markers.find((m) => m.key === 'A1')
      if (h1 && a1) {
        metrics.h1StarMinusA1StarDb = (h1.db - gainAt(h1.freqHz)) - (a1.db - gainAt(a1.freqHz))
      }
    }

    // 谱倾斜：平滑包络在 0.1–4.0 kHz 的线性回归
    const envelopeDb = cepstralSmoothEnvelope(sliceDb, plan.binHz)
    const loBin = Math.max(1, Math.ceil(TILT_BAND_HZ[0] / plan.binHz))
    const hiBin = Math.min(plan.bins - 1, Math.floor(TILT_BAND_HZ[1] / plan.binHz))
    if (hiBin > loBin + 6) {
      let sx = 0; let sy = 0; let sxx = 0; let sxy = 0
      const count = hiBin - loBin + 1
      for (let b = loBin; b <= hiBin; b += 1) {
        const fKhz = (b * plan.binHz) / 1000
        sx += fKhz; sy += envelopeDb[b]!; sxx += fKhz * fKhz; sxy += fKhz * envelopeDb[b]!
      }
      const denom = count * sxx - sx * sx
      if (Math.abs(denom) > 1e-9) {
        metrics.spectralTiltDbPerKhz = (count * sxy - sx * sy) / denom
      }
    }
  }

  return {
    metrics,
    params: {
      windowMs: VQ_WINDOW_SEC * 1000,
      hopMs: VQ_HOP_SEC * 1000,
      nfft: plan.nfft,
      binHz: plan.binHz,
      startSec,
      endSec,
    },
    markers,
    formantsUsed,
  }
}
