/**
 * 实时共振峰估计（纯函数模块）：供 vowelTracking.worker 在 Worker 内逐帧调用，
 * 不依赖 Vue、DOM 与网络，可独立单元测试。
 *
 * 技术口径与后端 Praat Burg 提取（backend/app/acoustics/formants.py）同构：
 * - 预加重 50 Hz（Praat pre-emphasis 的一阶差分实现 y[n] = x[n] − a·x[n−1]）；
 * - 自相关法求 LPC 系数（Levinson–Durbin 递推），分析前加 Hamming 窗；
 * - 预测多项式 z^P + c1·z^(P−1) + … + cP 用 Durand–Kerner（Weierstrass）迭代求根，
 *   取虚部为正且按频率升序排列的根为 F1–F4，带宽按 B = −fs·ln|z|/π 计算；
 * - 带宽合理区间 30–600 Hz 与后端同一语义（超区间视为不可靠帧）。
 *
 * 帧参数（元音空间接入方案·阶段 5）：窗 40 ms、帧移 20 ms、
 * 阶数 round(2·上限/1000)+2，上限取 5000 Hz 简化预设（实时教学显示不需要个人
 * 上限标定）得 12 阶。分析前先做抗混叠 FIR 低通 + 抽取到约 8 kHz：
 * 降低阶数需求，同时抑制 44.1/48 kHz 全带宽下 F3 以上谐波噪声对求根的干扰。
 */
import { medianOf } from './realtimeAcoustics'

/* ------------------------------ 帧参数与门限 ------------------------------ */

/** 分析窗长（ms）：覆盖 100 Hz 基频 4 个周期 */
export const FORMANT_WINDOW_MS = 40
/** 帧移（ms）：每秒约 50 帧 */
export const FORMANT_HOP_MS = 20
/** 共振峰上限简化预设（Hz）：实时显示不做个人标定，男声/女声共用 */
export const FORMANT_CEILING_HZ = 5000
/** LPC 阶数：round(2·ceiling/1000)+2（与后端 lpc_order 同口径） */
export const LPC_ORDER = Math.round((2 * FORMANT_CEILING_HZ) / 1000) + 2
/** 降采样目标分析采样率（Hz） */
export const ANALYSIS_TARGET_RATE = 8000
/** 共振峰带宽合理区间（Hz），与后端 formants.py 同一语义 */
export const BANDWIDTH_MIN_HZ = 30
export const BANDWIDTH_MAX_HZ = 600
/**
 * 选根带宽上限（Hz）：基频谐波梳会在共振峰之间诱导出宽带填充极点，
 * 取 F1–F4 时优先采用窄带宽极点，能稳定排除这类伪根；
 * 窄极点不足两个时才放宽到合理区间上限（600 Hz）。
 */
export const FORMANT_SELECT_MAX_HZ = 200
/** 带宽质量满分上限（Hz）：低于该带宽视为共振峰非常干净 */
const BANDWIDTH_CLEAN_HZ = 200

/** F1 生理合理范围（Hz）：超出视为清辅音/噪声帧的伪根 */
export const F1_MIN_HZ = 150
export const F1_MAX_HZ = 1000
/** F2 生理合理范围（Hz）：上限放宽到女声前元音常见值以上 */
export const F2_MIN_HZ = 400
export const F2_MAX_HZ = 2800

/** 实时小球置信显示门限（0–1）：低于该值画布把小球置灰 */
export const VOWEL_CLARITY_GATE = 0.55

/* ------------------------------ 降采样（FIR 低通 + 抽取） ------------------------------ */

/** 抽取因子：从原生采样率到目标分析采样率的整数降采样倍数 */
export function decimationFactor(fromRate: number, toRate: number): number {
  return Math.max(1, Math.round(fromRate / toRate))
}

/** 实际分析采样率（Hz）：fromRate/factor（44.1 kHz → 7350，48 kHz → 8000） */
export function analysisSampleRate(fromRate: number, toRate: number): number {
  return fromRate / decimationFactor(fromRate, toRate)
}

/**
 * 抗混叠 FIR 低通核：Hamming 窗截断的 sinc 冲击响应（线性相位）。
 * −6 dB 点取 0.42×分析奈奎斯特，为过渡带留出余量，避免折返分量污染 F1/F2。
 */
export function designAntiAliasKernel(fromRate: number, toRate: number): Float64Array {
  const taps = 129 // 过渡带约 3.3·fs/taps，对 44.1/48 kHz 均足够陡峭
  const factor = decimationFactor(fromRate, toRate)
  const normalizedCutoff = (0.42 * (fromRate / factor)) / fromRate // 归一化截止（周期/样本）
  const kernel = new Float64Array(taps)
  const mid = (taps - 1) / 2
  let sum = 0
  for (let i = 0; i < taps; i += 1) {
    const n = i - mid
    const sinc = n === 0 ? 2 * normalizedCutoff : (2 * normalizedCutoff * Math.sin(Math.PI * normalizedCutoff * n)) / (Math.PI * normalizedCutoff * n)
    const hamming = 0.54 - 0.46 * Math.cos((2 * Math.PI * i) / (taps - 1))
    kernel[i] = sinc * hamming
    sum += kernel[i]!
  }
  for (let i = 0; i < taps; i += 1) kernel[i] = kernel[i]! / sum // 归一化直流增益为 1
  return kernel
}

/**
 * FIR 卷积（带历史前缀）。context 为窗口之前的 kernel.length−1 个样本
 * （增量处理时由调用方保留上一窗口尾部，消除窗口边界的滤波泄漏），
 * 返回与 window 等长的滤波结果，输出对齐窗口样本中心（线性相位延迟已补偿）。
 */
export function lowPassFilter(
  window: Float32Array,
  kernel: Float64Array,
  context: Float32Array,
): Float64Array {
  const taps = kernel.length
  if (context.length !== taps - 1) {
    throw new Error('FIR 上下文长度必须等于核长度减一')
  }
  const out = new Float64Array(window.length)
  for (let w = 0; w < window.length; w += 1) {
    let acc = 0
    for (let k = 0; k < taps; k += 1) {
      const idx = taps - 1 + w - k
      const v = idx < taps - 1 ? context[idx]! : window[idx - (taps - 1)]!
      acc += kernel[k]! * v
    }
    out[w] = acc
  }
  return out
}

/** 从滤波结果中每 factor 个样本取 1 点（抽取） */
export function decimate(filtered: Float64Array, factor: number): Float64Array {
  const count = filtered.length === 0 ? 0 : Math.floor((filtered.length - 1) / factor) + 1
  const out = new Float64Array(count)
  for (let m = 0; m < count; m += 1) out[m] = filtered[m * factor]!
  return out
}

/** 一次性整段降采样（离线分析/测试用；实时链路走 lowPassFilter + decimate 增量接口） */
export function downsample(samples: Float32Array, fromRate: number, toRate: number): Float64Array {
  const kernel = designAntiAliasKernel(fromRate, toRate)
  const context = new Float32Array(kernel.length - 1) // 首窗无历史，前置补零
  return decimate(lowPassFilter(samples, kernel, context), decimationFactor(fromRate, toRate))
}

/* ------------------------------ LPC 共振峰估计 ------------------------------ */

/** 预加重（Praat pre-emphasis 语义）：y[n] = x[n] − a·x[n−1]，a = exp(−2π·hz/fs) */
export function preEmphasize(
  frame: Float32Array | Float64Array,
  sampleRate: number,
  hz = 50,
): Float64Array {
  const a = Math.exp((-2 * Math.PI * hz) / sampleRate)
  const out = new Float64Array(frame.length)
  out[0] = frame[0] ?? 0
  for (let n = 1; n < frame.length; n += 1) {
    out[n] = (frame[n] ?? 0) - a * (frame[n - 1] ?? 0)
  }
  return out
}

/** Hamming 窗（长度 1 时恒为 1，避免除零） */
export function hammingWindow(length: number): Float64Array {
  const w = new Float64Array(length)
  if (length === 1) {
    w[0] = 1
    return w
  }
  for (let n = 0; n < length; n += 1) {
    w[n] = 0.54 - 0.46 * Math.cos((2 * Math.PI * n) / (length - 1))
  }
  return w
}

export interface LpcSolution {
  /** 预测系数 a[1..order]：x[n] ≈ Σ a_k·x[n−k] */
  coefficients: Float64Array
  /** 最终预测残差能量 */
  error: number
}

/**
 * 自相关法 LPC（Levinson–Durbin 递推）。帧能量过低（静音/全零）或递推失稳
 * （反射系数 ≥ 1）返回 null。
 */
export function lpcAutocorrelation(
  frame: Float32Array | Float64Array,
  order: number,
): LpcSolution | null {
  const n = frame.length
  const win = hammingWindow(n)
  const r = new Float64Array(order + 1)
  for (let k = 0; k <= order; k += 1) {
    let acc = 0
    for (let i = k; i < n; i += 1) {
      acc += win[i]! * (frame[i] ?? 0) * win[i - k]! * (frame[i - k] ?? 0)
    }
    r[k] = acc
  }
  if (!(r[0]! > 1e-10)) return null

  const a = new Float64Array(order + 1)
  a[0] = 1
  let err = r[0]!
  for (let p = 1; p <= order; p += 1) {
    let acc = r[p]!
    for (let k = 1; k < p; k += 1) acc -= a[k]! * r[p - k]!
    const reflection = acc / err
    if (!Number.isFinite(reflection) || Math.abs(reflection) >= 1) return null
    // 就地对称更新预测系数（Levinson–Durbin：a_k ← a_k − k_p·a_{p−k}）
    for (let k = 1; k <= Math.floor(p / 2); k += 1) {
      const head = a[k]!
      const tail = a[p - k]!
      a[k] = head - reflection * tail
      if (k !== p - k) a[p - k] = tail - reflection * head
    }
    a[p] = reflection
    err *= 1 - reflection * reflection
  }
  return { coefficients: a.subarray(1), error: err }
}

interface Complex {
  re: number
  im: number
}

function complexAdd(x: Complex, y: Complex): Complex {
  return { re: x.re + y.re, im: x.im + y.im }
}

function complexSub(x: Complex, y: Complex): Complex {
  return { re: x.re - y.re, im: x.im - y.im }
}

function complexMul(x: Complex, y: Complex): Complex {
  return { re: x.re * y.re - x.im * y.im, im: x.re * y.im + x.im * y.re }
}

function complexDiv(x: Complex, y: Complex): Complex {
  const denom = y.re * y.re + y.im * y.im
  return { re: (x.re * y.re + x.im * y.im) / denom, im: (x.im * y.re - x.re * y.im) / denom }
}

function complexAbs(x: Complex): number {
  return Math.hypot(x.re, x.im)
}

/** Horner 法在复数点求多项式值（系数为降幂排列的实数） */
function polyEval(coeffs: ArrayLike<number>, z: Complex): Complex {
  let acc: Complex = { re: 0, im: 0 }
  for (let i = 0; i < coeffs.length; i += 1) {
    acc = complexAdd(complexMul(acc, z), { re: coeffs[i]!, im: 0 })
  }
  return acc
}

/**
 * 首一多项式求根（Durand–Kerner / Weierstrass 并行迭代）：
 * coeffs 为降幂排列 [1, c1, …, cP]，返回 P 个复根。阶数在十几以内时数值稳健。
 */
export function polynomialRoots(coeffs: ArrayLike<number>): Complex[] {
  const degree = coeffs.length - 1
  if (degree < 1) return []
  // 初值取 (0.4 + 0.9i)^i（Durand–Kerner 常用种子，避免根重合）
  const roots: Complex[] = []
  let seed: Complex = { re: 1, im: 0 }
  for (let i = 0; i < degree; i += 1) {
    roots.push(seed)
    seed = complexMul(seed, { re: 0.4, im: 0.9 })
  }
  for (let iter = 0; iter < 100; iter += 1) {
    let maxDelta = 0
    for (let i = 0; i < degree; i += 1) {
      const value = polyEval(coeffs, roots[i]!)
      let denom: Complex = { re: 1, im: 0 }
      for (let j = 0; j < degree; j += 1) {
        if (j === i) continue
        denom = complexMul(denom, complexSub(roots[i]!, roots[j]!))
      }
      const delta = complexDiv(value, denom)
      roots[i] = complexSub(roots[i]!, delta)
      maxDelta = Math.max(maxDelta, complexAbs(delta))
    }
    if (maxDelta < 1e-12) break
  }
  return roots
}

export interface FormantEstimate {
  f1Hz: number
  f2Hz: number
  /** F1/F2 带宽（Hz）：质量门限与 clarity 的依据 */
  bandwidthsHz: [number, number]
  /** 更高共振峰；可选候选不足时为 null（元音追踪只依赖 F1/F2） */
  f3Hz: number | null
  f4Hz: number | null
}

/**
 * 单帧共振峰估计：Hamming 窗 → 预加重 50 Hz → 自相关法 LPC → 预测多项式求根 →
 * 虚部为正的根按频率升序取 F1–F4（选根时优先窄带宽极点，排除谐波梳填充极点）。
 * 静音/退化输入或可选根不足两个时返回 null（清辅音与噪声帧由此自然落空）。
 */
export function lpcFormants(
  frame: Float32Array | Float64Array,
  sampleRate: number,
  order = LPC_ORDER,
): FormantEstimate | null {
  if (frame.length === 0) return null
  // Hamming 窗在 lpcAutocorrelation 内部施加，这里只做预加重
  const solution = lpcAutocorrelation(preEmphasize(frame, sampleRate), order)
  if (!solution) return null

  // 预测多项式 A(z) = 1 − Σ a_k·z^(−k)，升幂系数 [1, −a1, …, −aP]
  const coeffs = new Float64Array(order + 1)
  coeffs[0] = 1
  for (let k = 1; k <= order; k += 1) coeffs[k] = -(solution.coefficients[k - 1] ?? 0)

  const poles = polynomialRoots(coeffs)
    .filter((z) => z.im > 0)
    .map((z) => ({
      freqHz: (Math.atan2(z.im, z.re) * sampleRate) / (2 * Math.PI),
      bandwidthHz: (-Math.log(complexAbs(z)) * sampleRate) / Math.PI,
    }))
    .filter((pole) => pole.freqHz > 0 && pole.freqHz < sampleRate / 2)
    .sort((x, y) => x.freqHz - y.freqHz)

  // 选根：优先窄带宽极点；不足两个时放宽到带宽合理区间上限
  let candidates = poles.filter((pole) => pole.bandwidthHz <= FORMANT_SELECT_MAX_HZ)
  if (candidates.length < 2) candidates = poles.filter((pole) => pole.bandwidthHz <= BANDWIDTH_MAX_HZ)
  if (candidates.length < 2) return null

  return {
    f1Hz: candidates[0]!.freqHz,
    f2Hz: candidates[1]!.freqHz,
    bandwidthsHz: [candidates[0]!.bandwidthHz, candidates[1]!.bandwidthHz],
    f3Hz: candidates[2]?.freqHz ?? null,
    f4Hz: candidates[3]?.freqHz ?? null,
  }
}

/**
 * 共振峰质量（0–1）：按 F1/F2 带宽落在后端同语义的合理区间（30–600 Hz）打分——
 * 带宽 ≤200 Hz 记 1、≥600 Hz（或 <30 Hz）记 0、其间线性过渡，取 F1/F2 中较差者。
 */
export function formantClarity(estimate: FormantEstimate): number {
  const quality = (bandwidthHz: number): number => {
    if (bandwidthHz < BANDWIDTH_MIN_HZ || bandwidthHz > BANDWIDTH_MAX_HZ) return 0
    if (bandwidthHz <= BANDWIDTH_CLEAN_HZ) return 1
    return (BANDWIDTH_MAX_HZ - bandwidthHz) / (BANDWIDTH_MAX_HZ - BANDWIDTH_CLEAN_HZ)
  }
  return Math.min(quality(estimate.bandwidthsHz[0]!), quality(estimate.bandwidthsHz[1]!))
}

/** 硬门限：F1/F2 带宽落在合理区间（30–600 Hz）且频率在生理合理范围内 */
export function isPlausibleVowel(estimate: FormantEstimate): boolean {
  const [b1, b2] = estimate.bandwidthsHz
  return (
    b1 !== undefined && b2 !== undefined
    && b1 >= BANDWIDTH_MIN_HZ && b1 <= BANDWIDTH_MAX_HZ
    && b2 >= BANDWIDTH_MIN_HZ && b2 <= BANDWIDTH_MAX_HZ
    && estimate.f1Hz >= F1_MIN_HZ && estimate.f1Hz <= F1_MAX_HZ
    && estimate.f2Hz >= F2_MIN_HZ && estimate.f2Hz <= F2_MAX_HZ
  )
}

/* ------------------------------ 追踪帧与平滑 ------------------------------ */

/** 元音追踪帧：Worker 置信门限通过后输出的单帧位置（画布据此画小球与尾迹） */
export interface VowelTrackFrame {
  /** 相对录音开始的秒数（分析窗中心） */
  t: number
  f1Hz: number
  f2Hz: number
  /** 0–1，F1/F2 带宽质量；低于 VOWEL_CLARITY_GATE 时画布把小球置灰 */
  clarity: number
}

/**
 * 3 帧中值平滑器：有效帧进入中值缓冲（容量 3）；无效帧（静音/清辅音/门限不过）
 * 清空缓冲并输出 null，重新发声后从当前帧独立起算，保证换元音时小球快速到位。
 */
export class VowelTrackSmoother {
  private buffer: Array<{ f1Hz: number; f2Hz: number }> = []

  constructor(private readonly medianSpan = 3) {}

  reset(): void {
    this.buffer = []
  }

  /** 输入单帧原始估计（无效帧传 null），返回平滑后的追踪帧或 null */
  push(raw: FormantEstimate | null, t: number): VowelTrackFrame | null {
    if (!raw) {
      this.buffer = []
      return null
    }
    this.buffer.push({ f1Hz: raw.f1Hz, f2Hz: raw.f2Hz })
    if (this.buffer.length > this.medianSpan) this.buffer.shift()
    return {
      t,
      f1Hz: medianOf(this.buffer.map((f) => f.f1Hz)),
      f2Hz: medianOf(this.buffer.map((f) => f.f2Hz)),
      clarity: formantClarity(raw),
    }
  }
}
