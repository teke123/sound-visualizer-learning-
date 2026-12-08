/**
 * 实时共振峰估计（纯函数模块）：供 vowelTracking.worker 在 Worker 内逐帧调用，
 * 不依赖 Vue、DOM 与网络，可独立单元测试。
 * （整体移植自实时声学原型 references/vowel-space-prototype 的
 * src/realtime/formantEstimator.ts，替换旧版 Levinson–Durbin 链路。）
 *
 * 分析核与后端 Praat "To Formant (burg)"（backend/app/acoustics/formants.py）逐项同口径
 * （对齐 praat/praat 源码 Sound_to_Formant.cpp / NUM2.cpp VECburg）：
 * - 重采样：先把每窗低通滤波后线性插值重采样到 2×共振峰上限（Praat 的
 *   Sound_resample(me, maximumFrequency*2)；男 5000 → 10 kHz、女 5500 → 11 kHz），
 *   分析带宽覆盖 0–上限全带（旧版 8 kHz 抽取 + 3.1 kHz 截止的窄带链路废除）；
 * - 窗形：Praat 高斯窗 exp(−12x²)（归一化后），等效时长 2×windowLength = 50 ms
 *   （formants.py 的 window_length=0.025，Praat 内部 dt_window=2×0.025）；
 * - 预加重 50 Hz：重采样后、加窗前（Praat 次序：resample → preEmphasize → 窗）；
 * - LPC：Burg 法（Childers 1978，Praat VECburg 逐行移植），阶数 = 2×5 = 10
 *   （Praat Melder_iround(2.0·nFormants)，nFormants=5，与上限无关）；
 * - 求根：预测多项式 z^10 − a1·z^9 − … − a10 用 Durand–Kerner 迭代，
 *   单位圆外根做镜像修正（Roots_fixIntoUnitCircle 语义：|z|>1 → 1/conj(z)）；
 * - 极点换算：f = atan2·(fs/2)/π，B = −ln(|z|²)·(fs/2)/π（注意 Praat 用 std::norm
 *   = |z|²，为经典公式 −fs·ln|z|/π 的两倍，此处完全一致），仅保留
 *   f ∈ [50, 上限−50] 的根（Praat safetyMargin=50）。
 *
 * 选根与追踪层（Praat 之外的实时层，修复旧版两个根因）：
 * - 包络谱局部峰选：LPC 包络 |1/A(e^{jω})| 在 10 Hz 网格上取局部峰，
 *   最小峰距 220 Hz（根因 1 修复：窄带宽优先方向反了，谐波梳伪极点被选中；
 *   峰选 + 峰距约束合并劈裂根/梳齿，候选取关联极点的频率与带宽）；
 * - 谐波梳剔除：实时 F0（MPM，见 realtimeAcoustics）已知时，把带宽过窄
 *   （Praat 口径 <350 Hz）且贴近 k·F0 的极点大幅降权（根因 1 的"蹦点"来源）；
 * - 跨帧极点跟踪：最近邻连续性 + 槽位速度约束 + 3 帧保持（根因 2 修复：
 *   帧间完全独立选根导致的身份翻转与伪极点持续占位）；
 * - 软置信度：极点只在采集时受生理范围约束，正常帧不再整帧拒绝，以
 *   clarity 分数表达质量；只有静音（自适应门，realtimeAcoustics）与无周期
 *   （清辅音/噪声）帧整帧落空（根因 2 修复：硬门限把帧流打成碎片）。
 *
 * 帧参数：窗 50 ms（Praat 等效）、帧移 20 ms（约 50 帧/s）。
 */
import { medianOf } from './realtimeAcoustics'

/* --------------------------- Praat 同口径常量 --------------------------- */

/** 分析窗等效时长（ms）：Praat dt_window = 2 × window_length(0.025s) */
export const FORMANT_WINDOW_MS = 50
/** 帧移（ms）：每秒约 50 帧 */
export const FORMANT_HOP_MS = 20
/** 最大共振峰数（Praat max_number_of_formants） */
export const N_FORMANTS = 5
/** LPC 阶数 = 2×N_FORMANTS（Praat Melder_iround(2.0·nFormants)，与上限无关） */
export const LPC_ORDER = 2 * N_FORMANTS
/** 共振峰上限分档（formants.py default_ceiling 同一数值） */
export const CEILING_MALE_HZ = 5000
export const CEILING_FEMALE_HZ = 5500
/** 有声帧 F0 中位数低于该值按男声上限（formants.py MALE_F0_MEDIAN） */
export const MALE_F0_MEDIAN_HZ = 165
/** 上限切换滞回（Hz）：中位数越过 165±10 才切换，防抖动 */
export const CEILING_HYSTERESIS_HZ = 10
/** 极点安全边距（Hz）： Praat burg 只保留 f ∈ [50, 上限−50] 的根 */
export const POLE_SAFETY_MARGIN_HZ = 50

/** 分析采样率 = 2×上限（Praat Sound_resample(me, maximumFrequency*2)） */
export function analysisRateForCeiling(ceilingHz: number): number {
  return ceilingHz * 2
}

/** 分析窗样本数（分析采样率下，Praat nsamp_window = floor(dt_window/dx)） */
export function analysisFrameLength(analysisRate: number): number {
  return Math.floor((FORMANT_WINDOW_MS / 1000) * analysisRate)
}

/** 实时小球置信显示门限（0–1）：低于该值画布把小球置灰（页面引用，勿改名） */
export const VOWEL_CLARITY_GATE = 0.55

/* ------------------------------ 重采样 ------------------------------ */

/** 重采样低通核长度：Kaiser β=9（≈90 dB 旁瓣），过渡带 ≈600 Hz @48 kHz */
export const RESAMPLE_FILTER_TAPS = 449
const KAISER_BETA = 9

/** 第一类零阶 Bessel 函数（Kaiser 窗用，级数展开） */
function besselI0(x: number): number {
  let sum = 1
  let term = 1
  for (let k = 1; k < 32; k += 1) {
    term *= (x / (2 * k)) * (x / (2 * k))
    sum += term
    if (term < 1e-14 * sum) break
  }
  return sum
}

/**
 * 原生采样率 → 分析采样率的抗混叠低通核（Kaiser 窗截断 sinc，线性相位）。
 * −6 dB 截止取 0.47×分析采样率：通带覆盖到 ≈0.44×目标率（5500 上限时 ≈4.8 kHz，
 * F4 充分保留），阻带在目标奈奎斯特之前进入 ≈90 dB 衰减。
 */
export function designResampleKernel(nativeRate: number, targetRate: number): Float64Array {
  const taps = RESAMPLE_FILTER_TAPS
  const cutoffHz = 0.47 * targetRate
  const normalizedCutoff = cutoffHz / nativeRate // 归一化频率（周期/样本）
  const kernel = new Float64Array(taps)
  const mid = (taps - 1) / 2
  const i0Beta = besselI0(KAISER_BETA)
  let sum = 0
  for (let i = 0; i < taps; i += 1) {
    const n = i - mid
    const x = 2 * normalizedCutoff * n
    const sinc = x === 0 ? 1 : Math.sin(Math.PI * x) / (Math.PI * x)
    const ratio = (2 * i) / (taps - 1) - 1
    const kaiser = besselI0(KAISER_BETA * Math.sqrt(Math.max(0, 1 - ratio * ratio))) / i0Beta
    // 理想低通冲击响应 h[n] = 2·fc_norm·sinc(2·fc_norm·n)（移植修正：
    // 原型版本的 2·fc_norm 因子只写在 n=0 分支上，其余样本缺失该因子，
    // 核中心出现凹陷、阻带只剩 ≈−14 dB；本版逐样本乘上，实测阻带 ≥85 dB）
    kernel[i] = 2 * normalizedCutoff * sinc * kaiser
    sum += kernel[i]!
  }
  for (let i = 0; i < taps; i += 1) kernel[i] = kernel[i]! / sum // 直流增益归一
  return kernel
}

/**
 * 线性插值重采样：filtered 为低通后的原生率样本，ratio = nativeRate/targetRate，
 * 输出 outLen 点（out[m] 对应输入位置 m·ratio）。
 */
export function resampleLinear(
  filtered: Float64Array,
  ratio: number,
  outLen: number,
): Float64Array {
  const out = new Float64Array(outLen)
  for (let m = 0; m < outLen; m += 1) {
    const pos = m * ratio
    const idx = Math.floor(pos)
    const frac = pos - idx
    const v0 = filtered[Math.min(idx, filtered.length - 1)]!
    const v1 = filtered[Math.min(idx + 1, filtered.length - 1)]!
    out[m] = v0 + (v1 - v0) * frac
  }
  return out
}

/**
 * Praat 高斯窗（Sound_to_Formant.cpp 逐式移植）：
 * w[i] = (exp(−48·(i−imid)²/(n+1)²) − e^{−12}) / (1 − e^{−12})，imid = (n+1)/2。
 */
export function gaussianWindow(n: number): Float64Array {
  const w = new Float64Array(n)
  if (n === 1) {
    w[0] = 1
    return w
  }
  const mid = (n + 1) / 2
  const edge = Math.exp(-12)
  for (let i = 1; i <= n; i += 1) {
    const d = i - mid
    w[i - 1] = (Math.exp((-48 * d * d) / ((n + 1) * (n + 1))) - edge) / (1 - edge)
  }
  return w
}

/* ------------------------------ Burg LPC ------------------------------ */

export interface BurgSolution {
  /** 预测系数 a[1..order]：x[n] ≈ Σ a_k·x[n−k] */
  coefficients: Float64Array
}

/**
 * Burg 法 LPC（Praat NUM2.cpp VECburg / Childers 1978 逐行移植）。
 * 帧过短（≤ order）、能量退化或递推病态时返回 null。
 */
export function burgLpc(
  frame: Float32Array | Float64Array,
  order: number,
): BurgSolution | null {
  const n = frame.length
  if (n <= order) return null
  const a = new Float64Array(order)
  const b1 = new Float64Array(n)
  const b2 = new Float64Array(n)
  const aa = new Float64Array(order)

  let energy = 0
  for (let j = 0; j < n; j += 1) energy += frame[j]! * frame[j]!
  const xms = energy / n
  if (!(xms > 0)) return null

  b1[0] = frame[0]!
  b2[n - 2] = frame[n - 1]!
  for (let j = 1; j <= n - 2; j += 1) b1[j] = b2[j - 1] = frame[j]!

  for (let ii = 0; ii < order; ii += 1) {
    let num = 0
    let denum = 0
    const limit = n - ii - 1
    for (let j = 0; j < limit; j += 1) {
      num += b1[j]! * b2[j]!
      denum += b1[j]! * b1[j]! + b2[j]! * b2[j]!
    }
    if (!(denum > 0)) return null // 病态（Praat 返回全零系数，这里视为失败帧）
    a[ii] = (2 * num) / denum
    for (let j = 0; j < ii; j += 1) a[j] = aa[j]! - a[ii]! * aa[ii - j - 1]!
    if (ii < order - 1) {
      for (let j = 0; j <= ii; j += 1) aa[j] = a[j]!
      for (let j = 0; j < n - ii - 2; j += 1) {
        b1[j] = b1[j]! - aa[ii]! * b2[j]!
        b2[j] = b2[j + 1]! - aa[ii]! * b1[j + 1]!
      }
    }
  }
  return { coefficients: a }
}

/* ------------------------------ 求根与极点 ------------------------------ */

interface Complex {
  re: number
  im: number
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
    acc = complexMul(acc, z)
    acc = { re: acc.re + coeffs[i]!, im: acc.im }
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

/** 单位圆内修正（Praat Roots_fixIntoUnitCircle）：|z|>1 的根镜像为 1/conj(z) */
export function fixRootsIntoUnitCircle(roots: Complex[]): void {
  for (let i = 0; i < roots.length; i += 1) {
    const z = roots[i]!
    if (complexAbs(z) > 1.0) {
      const norm = z.re * z.re + z.im * z.im
      roots[i] = { re: z.re / norm, im: -z.im / norm }
    }
  }
}

/** 极点：频率与带宽（Hz，Praat 口径） */
export interface Pole {
  freqHz: number
  bandwidthHz: number
}

/**
 * 复根 → 极点（Praat burg 第二遍循环同式）：
 * f = |atan2|·nyquist/π，B = −ln(norm)·nyquist/π（norm = |z|²），
 * 只保留 f ∈ [safetyMargin, nyquist−safetyMargin] 的根，按频率升序。
 */
export function polesFromRoots(roots: Complex[], analysisRate: number): Pole[] {
  const nyquist = analysisRate / 2
  const poles: Pole[] = []
  for (const z of roots) {
    if (z.im < 0) continue
    const norm = z.re * z.re + z.im * z.im
    if (!(norm > 0)) continue
    const f = (Math.abs(Math.atan2(z.im, z.re)) * nyquist) / Math.PI
    if (f < POLE_SAFETY_MARGIN_HZ || f > nyquist - POLE_SAFETY_MARGIN_HZ) continue
    const bw = (-Math.log(norm) * nyquist) / Math.PI
    poles.push({ freqHz: f, bandwidthHz: bw })
  }
  return poles.sort((x, y) => x.freqHz - y.freqHz)
}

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

/** 单帧分析核：预加重 50 Hz → 高斯窗 → Burg(10) → 求根 → 极点（含 LPC 系数） */
export function analyzeFramePoles(
  resampled: Float32Array | Float64Array,
  analysisRate: number,
): { poles: Pole[]; coefficients: Float64Array } | null {
  const emphasized = preEmphasize(resampled, analysisRate)
  const window = gaussianWindow(emphasized.length)
  const framed = new Float64Array(emphasized.length)
  for (let i = 0; i < emphasized.length; i += 1) framed[i] = emphasized[i]! * window[i]!
  const solution = burgLpc(framed, LPC_ORDER)
  if (!solution) return null
  // 预测多项式 z^P − a1·z^(P−1) − … − aP（降幂系数 [1, −a1, …, −aP]）
  const coeffs = new Float64Array(LPC_ORDER + 1)
  coeffs[0] = 1
  for (let k = 1; k <= LPC_ORDER; k += 1) coeffs[k] = -(solution.coefficients[k - 1] ?? 0)
  const roots = polynomialRoots(coeffs)
  fixRootsIntoUnitCircle(roots)
  return { poles: polesFromRoots(roots, analysisRate), coefficients: solution.coefficients }
}

/* --------------------- 包络谱峰选与候选评分 --------------------- */

/** 包络峰最小峰距（Hz）：合并劈裂根与相邻梳齿 */
export const MIN_PEAK_DISTANCE_HZ = 220
/** 峰 → 极点关联半径（Hz） */
export const POLE_ASSOCIATION_HZ = 200
/** 谐波梳嫌疑的窄带宽界（Hz，Praat 口径带宽；间隙填充极点典型 >1000） */
export const COMB_NARROW_BW_HZ = 250
/** 梳齿判定：贴 k·F0 的容差（Hz） */
const COMB_TOLERANCE_BASE_HZ = 25
const COMB_TOLERANCE_RATIO = 0.045
/**
 * 梳齿降权系数（统一软先验）：只参与排序，不设淘汰门——真实窄共振峰
 * （如男声 /a/ 的 F2、近元音的 F1，估计带宽可低至 ~90 Hz 且恰落在谐波上）
 * 不能被梳齿嫌疑整枝掉；是否采纳由「升序最低可采纳」与跨帧跟踪约束决定，
 * 梳齿的持续占位由跟踪保持与重采集阻断。
 */
const COMB_PENALTY = 0.5
/** 未被峰认领的极点并入候选的带宽上限（Hz）：间隙填充极点典型 >1000，据此排除 */
const UNCLAIMED_MAX_BW_HZ = 800

/** LPC 包络幅度（|1/A(e^{jω})|），freqHz ∈ [0, nyquist] */
function envelopeAmplitude(coefficients: ArrayLike<number>, freqHz: number, analysisRate: number): number {
  const omega = (2 * Math.PI * freqHz) / analysisRate
  let reA = 1
  let imA = 0
  for (let k = 1; k <= coefficients.length; k += 1) {
    reA -= (coefficients[k - 1] ?? 0) * Math.cos(omega * k)
    imA -= (coefficients[k - 1] ?? 0) * Math.sin(omega * k)
  }
  const mag = Math.hypot(reA, imA)
  return mag > 1e-20 ? 1 / mag : 1e20
}

/**
 * 带宽质量分（0–1，Praat 口径带宽）：≤600 Hz 记满分（真实共振峰经
 * Burg+高斯窗估计后的典型带宽），600–1400 线性衰减到 0.35（圆唇元音
 * /u//o/ 的真 F2 估计带宽可宽达 0.8–1.2 kHz，不能按间隙极点对待），
 * >1400 记 0.2（间隙填充宽极点方向，配合峰显著度仍可被判不可采纳）；
 * 极窄（<40，疑似梳齿）轻度降分。
 */
export function bandwidthQuality(bandwidthHz: number): number {
  const bw = bandwidthHz
  if (!(bw >= 10)) return 0.2
  if (bw < 40) return 0.7
  if (bw <= 600) return 1
  if (bw <= 1400) return Math.max(0.2, 1 - (bw - 600) / 800 * 0.65)
  return 0.2
}

/**
 * 是否谐波梳齿：带宽过窄且频率贴近 k·F0（k ≥ 1）。
 * 实时 F0 来自 MPM；F0 未知时仅按带宽判不了，返回 false（交给带宽质量分）。
 */
function isCombTooth(pole: Pole, f0Hz: number | null): boolean {
  if (f0Hz === null || pole.bandwidthHz >= COMB_NARROW_BW_HZ) return false
  const tol = Math.max(COMB_TOLERANCE_BASE_HZ, COMB_TOLERANCE_RATIO * pole.freqHz)
  const k = Math.max(1, Math.round(pole.freqHz / f0Hz))
  return Math.abs(pole.freqHz - k * f0Hz) <= tol
}

/** 候选：包络峰关联的极点 + 综合分 */
export interface PoleCandidate {
  freqHz: number
  bandwidthHz: number
  /** 综合分（0–1）：带宽质量 × 梳齿降权 × 峰显著度 */
  score: number
  /** 谐波梳齿嫌疑（配合后继极点上下文决定降权力度） */
  combish: boolean
}

/**
 * 包络谱局部峰选：10 Hz 网格取局部峰 → 最小峰距抑制（保留较高者）→
 * 关联最近极点 → 评分。返回按频率升序的候选列表。
 *
 * 候选来源两部分：
 * 1) 峰关联极点（带峰显著度）；
 * 2) 未被任何峰认领但带宽合理的极点（显著度记 0）——包络峰受相邻宽极点
 *    挤压会瞬时消失，而极点本身仍在，直接并入候选可消除选根的逐帧抖动。
 */
export function envelopePeakCandidates(
  poles: Pole[],
  coefficients: Float64Array,
  analysisRate: number,
  f0Hz: number | null,
): PoleCandidate[] {
  if (poles.length === 0) return []
  const nyquist = analysisRate / 2
  const stepHz = 10
  const lo = Math.ceil(60 / stepHz) * stepHz
  const hi = Math.floor((nyquist - 60) / stepHz) * stepHz
  if (hi <= lo) return []
  const env = new Float64Array(Math.floor((hi - lo) / stepHz) + 1)
  for (let i = 0; i < env.length; i += 1) {
    env[i] = envelopeAmplitude(coefficients, lo + i * stepHz, analysisRate)
  }
  // 局部峰（平台取中心）
  const peaks: Array<{ idx: number; height: number }> = []
  for (let i = 1; i < env.length - 1; i += 1) {
    if (env[i]! > env[i - 1]! && env[i]! >= env[i + 1]!) {
      peaks.push({ idx: i, height: env[i]! })
    }
  }
  // 最小峰距抑制：按峰高降序保留
  peaks.sort((x, y) => y.height - x.height)
  const kept: Array<{ idx: number; height: number }> = []
  for (const peak of peaks) {
    const f = lo + peak.idx * stepHz
    if (kept.every((k) => Math.abs(lo + k.idx * stepHz - f) >= MIN_PEAK_DISTANCE_HZ)) {
      kept.push(peak)
    }
  }
  kept.sort((x, y) => x.idx - y.idx)
  // 峰关联最近极点（一个极点只被一峰认领）+ 显著度评分
  interface ScoredCandidate {
    freqHz: number
    bandwidthHz: number
    combish: boolean
    rawScore: number
  }
  const scored: ScoredCandidate[] = []
  const claimed = new Set<number>()
  for (const peak of kept) {
    const f = lo + peak.idx * stepHz
    let baseSum = 0
    let baseN = 0
    for (let i = 0; i < env.length; i += 1) {
      const g = lo + i * stepHz
      if (Math.abs(g - f) <= 60 || Math.abs(g - f) > 250) continue
      baseSum += env[i]!
      baseN += 1
    }
    const base = baseN > 0 ? baseSum / baseN : peak.height
    const prominence = base > 0 ? peak.height / base : 1
    const prom01 = Math.min(1, Math.log2(1 + prominence) / 2)
    let best = -1
    let bestDist = POLE_ASSOCIATION_HZ
    for (let p = 0; p < poles.length; p += 1) {
      if (claimed.has(p)) continue
      const dist = Math.abs(poles[p]!.freqHz - f)
      if (dist < bestDist) {
        bestDist = dist
        best = p
      }
    }
    if (best < 0) continue
    claimed.add(best)
    const pole = poles[best]!
    scored.push({
      freqHz: pole.freqHz,
      bandwidthHz: pole.bandwidthHz,
      combish: isCombTooth(pole, f0Hz),
      rawScore: bandwidthQuality(pole.bandwidthHz) * (0.4 + 0.6 * prom01),
    })
  }
  // 未被峰认领的合理带宽极点并入候选（显著度 0）
  for (let p = 0; p < poles.length; p += 1) {
    if (claimed.has(p)) continue
    const pole = poles[p]!
    if (pole.bandwidthHz > UNCLAIMED_MAX_BW_HZ) continue
    scored.push({
      freqHz: pole.freqHz,
      bandwidthHz: pole.bandwidthHz,
      combish: isCombTooth(pole, f0Hz),
      rawScore: bandwidthQuality(pole.bandwidthHz) * 0.4,
    })
  }
  // 梳齿降权（软先验）：贴 k·F0 的窄极点降权，供槽位排序时让位给真极点；
  // 不做硬淘汰（真实窄共振峰同样贴谐波，硬淘汰会整枝掉真 F1/F2）
  return scored
    .map((c) => {
      const score = Math.min(1, c.rawScore * (c.combish ? COMB_PENALTY : 1))
      return { freqHz: c.freqHz, bandwidthHz: c.bandwidthHz, score, combish: c.combish }
    })
    .sort((x, y) => x.freqHz - y.freqHz)
}

/* ------------------------------ 跨帧跟踪 ------------------------------ */

/** 槽位生理采集范围（Hz）：F1/F2/F3/F4 采集时的频率门（仅采集用，不做整帧拒绝） */
export const SLOT_MIN_HZ = [150, 400, 1500, 2000]
const SLOT_MAX_HZ = [1200, 3300, 4700, Number.POSITIVE_INFINITY]
/** 相邻共振峰的最小间距（Hz），保留 /u/ 等闭元音中接近的 F1 和 F2。 */
export const MIN_SLOT_SPACING_HZ = 105
/** 静态链与跟踪链的频差超过此值时，开始确认是否需要整链重采集。 */
const REANCHOR_DISTANCE_HZ = 180
/** 跟踪匹配的最大帧间跳动（Hz/帧@20ms）：覆盖最快二合元音滑移 */
const MAX_JUMP_HZ = [400, 600, 800, 900]
/** 跟踪保持帧数：极点短暂消失时沿用上一值（清晰度打折） */
export const TRACK_HOLD_FRAMES = 3
/** 静态链与跟踪链持续不一致多少帧后整链重锚 */
export const REANCHOR_FRAMES = 3
/** 新 F2 高出超过 1 kHz 时，要求 6 帧确认，避免把 F2 短暂落空误判为高频峰。 */
const UPWARD_REANCHOR_HZ = 1000
const UPWARD_REANCHOR_FRAMES = 6
/** 连续重采集候选的 F2 频差上限（Hz）。 */
const REANCHOR_CANDIDATE_DISTANCE_HZ = 300

/** 匹配候选的最低分（低于视为梳齿/间隙填充极点，不采纳） */
const MATCH_MIN_SCORE = 0.2
/** 窄带极点判界（Hz）：低于视为真共振峰形态，可顶替宽极点 */
const NARROW_BW_PREFER_HZ = 400
/** 两个极点相距很远时，宽极点更可能只是在填补共振峰之间的空隙 */
const GAP_POLE_MIN_DISTANCE_HZ = 600
/** 低频宽极点可能是真实的圆唇元音 F2，保留其频率顺序。 */
const GAP_POLE_MIN_FREQUENCY_HZ = 1000

/**
 * 升序选根（Praat 语义）：取范围内频率最低的可采纳候选（分数 ≥ minScore）。
 * 不设低分兜底——低于门槛的候选是间隙填充宽极点或梳齿，选它们比让槽位
 * 短暂落空（跟踪保持或整帧 null）危害更大。候选已按频率升序传入。
 */
function pickLowestAcceptable(
  candidates: PoleCandidate[],
  lo: number,
  hi: number,
  minScore: number,
): PoleCandidate | null {
  for (const cand of candidates) {
    if (cand.freqHz < lo) continue
    if (cand.freqHz > hi) break
    if (cand.score >= minScore) return cand
  }
  return null
}

/** 单帧跟踪结果（F1/F2 必有，F3/F4 可缺） */
export interface TrackedFormants {
  f1Hz: number
  f2Hz: number
  f3Hz: number | null
  f4Hz: number | null
  /** 0–1：F1/F2 带宽质量，保持帧打折 */
  clarity: number
}

/**
 * 跨帧极点跟踪器：每槽位（F1–F4）维护最近值，帧间按最近邻 + 速度约束匹配；
 * 匹配不到时保持 3 帧（clarity 打折），超时后在槽位生理范围内重新采集。
 * 静音/清音段由调用方 reset（对应旧版 null 帧清缓冲语义）。
 */
export class FormantTracker {
  private values: Array<number | null> = [null, null, null, null]
  private misses = [0, 0, 0, 0]
  private held = [false, false, false, false]
  private active = false
  /** 静态链（升序选根）与跟踪链持续不一致的帧数（重锚判定用） */
  private staticDisagree = 0
  private proposedF2: number | null = null
  /** 带宽取各槽位最近一次接纳候选的带宽（clarity 计算用） */
  private candBw: Array<number | null> = [null, null, null, null]

  reset(): void {
    this.values = [null, null, null, null]
    this.misses = [0, 0, 0, 0]
    this.held = [false, false, false, false]
    this.active = false
    this.staticDisagree = 0
    this.proposedF2 = null
    this.candBw = [null, null, null, null]
  }

  /** 喂入单帧候选（按频率升序），返回跟踪后的共振峰；F1/F2 不可得时返回 null */
  push(candidates: PoleCandidate[], ceilingHz = CEILING_FEMALE_HZ): TrackedFormants | null {
    if (!this.active) {
      this.acquire(candidates, ceilingHz)
      if (!this.active) return null
    } else {
      this.track(candidates, ceilingHz)
    }
    const f1 = this.values[0] ?? null
    const f2 = this.values[1] ?? null
    // 完整静态链持续指向另一组共振峰时，整链重采集。
    // F1 或 F2 已失联时仍需检查，消除旧 F3/F4 对重采集的限制。
    const staticSlots = this.staticChain(candidates, ceilingHz)
    const first = staticSlots[0] ?? null
    const second = staticSlots[1] ?? null
    const disagree = first !== null && second !== null &&
      (f1 === null || f2 === null ||
        Math.abs(first - f1) > REANCHOR_DISTANCE_HZ ||
        Math.abs(second - f2) > REANCHOR_DISTANCE_HZ)
    if (disagree) {
      const consistent = this.proposedF2 !== null &&
        Math.abs(second - this.proposedF2) < REANCHOR_CANDIDATE_DISTANCE_HZ
      this.staticDisagree = consistent ? this.staticDisagree + 1 : 1
      this.proposedF2 = second
    } else {
      this.staticDisagree = 0
      this.proposedF2 = null
    }
    const requiredFrames = f2 !== null && second !== null && second - f2 > UPWARD_REANCHOR_HZ
      ? UPWARD_REANCHOR_FRAMES
      : REANCHOR_FRAMES
    if (this.staticDisagree >= requiredFrames) {
      this.reset()
      this.acquire(candidates, ceilingHz)
      const nf1 = this.values[0] ?? null
      const nf2 = this.values[1] ?? null
      if (nf1 === null || nf2 === null) return null
      return this.emit(nf1, nf2)
    }
    return f1 === null || f2 === null ? null : this.emit(f1, f2)
  }

  private emit(f1: number, f2: number): TrackedFormants {
    // 带宽取各槽位最近一次接纳候选的带宽；保持帧沿用旧值并整体打折
    let clarity = Math.min(
      bandwidthQuality(this.candBw[0] ?? 500),
      bandwidthQuality(this.candBw[1] ?? 500),
    )
    if (this.held[0]) clarity *= 0.7
    if (this.held[1]) clarity *= 0.7
    return {
      f1Hz: f1,
      f2Hz: f2,
      f3Hz: this.values[2] ?? null,
      f4Hz: this.values[3] ?? null,
      clarity: Math.max(0, Math.min(1, clarity)),
    }
  }

  /**
   * 静态链：与 acquire 同规则的升序逐槽选根（仅用于重锚判定，不写状态）。
   */
  private staticChain(candidates: PoleCandidate[], ceilingHz: number): Array<number | null> {
    const picked: Array<number | null> = [null, null, null, null]
    let lowerBound = 0
    for (let slot = 0; slot < 4; slot += 1) {
      const lo = slot === 0 ? SLOT_MIN_HZ[0]! : Math.max(SLOT_MIN_HZ[slot]!, lowerBound + MIN_SLOT_SPACING_HZ)
      const best = this.pickForSlot(slot, candidates, lo, slotMax(slot, ceilingHz))
      if (best) {
        picked[slot] = best.freqHz
        lowerBound = best.freqHz
      }
    }
    return picked
  }

  /** 首次采集：槽位升序（Praat 根序语义）逐槽取最低可采纳候选，F1/F2 必须齐 */
  private acquire(candidates: PoleCandidate[], ceilingHz: number): void {
    const picked: Array<number | null> = [null, null, null, null]
    const pickedBw: Array<number | null> = [null, null, null, null]
    let lowerBound = 0
    for (let slot = 0; slot < 4; slot += 1) {
      const lo = slot === 0 ? SLOT_MIN_HZ[0]! : Math.max(SLOT_MIN_HZ[slot]!, lowerBound + MIN_SLOT_SPACING_HZ)
      const hi = slotMax(slot, ceilingHz)
      const best = this.pickForSlot(slot, candidates, lo, hi)
      if (best) {
        picked[slot] = best.freqHz
        pickedBw[slot] = best.bandwidthHz
        lowerBound = best.freqHz
      }
    }
    if (picked[0] === null || picked[1] === null) return
    this.values = picked
    this.candBw = pickedBw
    this.misses = [0, 0, 0, 0]
    this.held = [false, false, false, false]
    this.active = true
  }

  /** 跟踪：最近邻匹配（带速度与槽距约束）；失败保持，超时重采集 */
  private track(candidates: PoleCandidate[], ceilingHz: number): void {
    for (let slot = 0; slot < 4; slot += 1) {
      const current = this.values[slot] ?? null
      if (current === null) {
        this.reacquireSlot(slot, candidates, ceilingHz)
        continue
      }
      const { loGuard, hiGuard } = this.slotGuards(slot)
      const hi = Math.min(hiGuard, slotMax(slot, ceilingHz))
      let best: PoleCandidate | null = null
      let bestDist = Number.POSITIVE_INFINITY
      for (const cand of candidates) {
        if (cand.freqHz < loGuard || cand.freqHz > hi) continue
        const dist = Math.abs(cand.freqHz - current)
        if (dist > MAX_JUMP_HZ[slot]!) continue
        if (cand.score >= MATCH_MIN_SCORE && dist < bestDist) {
          bestDist = dist
          best = cand
        }
      }
      if (best) {
        this.values[slot] = best.freqHz
        this.candBw[slot] = best.bandwidthHz
        this.misses[slot] = 0
        this.held[slot] = false
      } else {
        this.misses[slot] = (this.misses[slot] ?? 0) + 1
        if ((this.misses[slot] ?? 0) > TRACK_HOLD_FRAMES) {
          // F2 暂时缺失时，单槽重采集也要给大幅上跳留出整组确认的时间。
          const upperLimit = slot === 1 && (this.misses[slot] ?? 0) <= UPWARD_REANCHOR_FRAMES
            ? current + UPWARD_REANCHOR_HZ
            : Infinity
          this.reacquireSlot(slot, candidates, ceilingHz, upperLimit)
        } else {
          this.held[slot] = true
        }
      }
    }
  }

  /**
   * 槽位的序约束区间：F_k 必须高于已有低槽位 +MIN_SLOT_SPACING_HZ、
   * 低于已有高槽位 −MIN_SLOT_SPACING_HZ（与采集同一槽距，防止跟踪期间
   * 槽位互相漂移穿越——旧链路「蹦点」的身份翻转即由此类漂移所致）。
   */
  private slotGuards(slot: number): { loGuard: number; hiGuard: number } {
    let loGuard = SLOT_MIN_HZ[slot]!
    let hiGuard = Number.POSITIVE_INFINITY
    for (let other = 0; other < 4; other += 1) {
      if (other === slot) continue
      const v = this.values[other] ?? null
      if (v === null) continue
      if (other < slot) loGuard = Math.max(loGuard, v + MIN_SLOT_SPACING_HZ)
      else hiGuard = Math.min(hiGuard, v - MIN_SLOT_SPACING_HZ)
    }
    return { loGuard, hiGuard }
  }

  /**
   * 按频率升序选根。识别 F2 时，跳过与后续窄峰相距较远的宽极点。
   * F1 及相距较近的峰保持频率顺序，以保留 /u/ 等闭元音的前两个峰。
   */
  private pickForSlot(slot: number, candidates: PoleCandidate[], lo: number, hi: number): PoleCandidate | null {
    const first = pickLowestAcceptable(candidates, lo, hi, MATCH_MIN_SCORE)
    if (slot !== 1 || !first || first.freqHz < GAP_POLE_MIN_FREQUENCY_HZ || first.bandwidthHz <= NARROW_BW_PREFER_HZ) {
      return first
    }
    for (const cand of candidates) {
      if (cand.freqHz < first.freqHz + GAP_POLE_MIN_DISTANCE_HZ) continue
      if (cand.freqHz > hi || cand.score < MATCH_MIN_SCORE) continue
      if (cand.bandwidthHz < NARROW_BW_PREFER_HZ) return cand
    }
    return first
  }

  /** 槽位重采集：升序取最低可采纳候选（找不到则槽位置空） */
  private reacquireSlot(slot: number, candidates: PoleCandidate[], ceilingHz: number, upperLimit = Infinity): void {
    const { loGuard, hiGuard } = this.slotGuards(slot)
    const lo = Math.max(loGuard, slot > 0 ? SLOT_MIN_HZ[slot]! : 0)
    const hi = Math.min(hiGuard, slotMax(slot, ceilingHz), upperLimit)
    const best = this.pickForSlot(slot, candidates, lo, hi)
    if (!best && upperLimit < Infinity) {
      this.held[slot] = true
      return
    }
    this.values[slot] = best?.freqHz ?? null
    this.candBw[slot] = best?.bandwidthHz ?? null
    this.misses[slot] = 0
    this.held[slot] = false
  }
}

export function slotMax(slot: number, ceilingHz: number): number {
  return slot === 3 ? ceilingHz - 200 : SLOT_MAX_HZ[slot]!
}

/* ------------------------------ 共振峰上限控制 ------------------------------ */

/**
 * 共振峰上限控制器：按运行中有声帧 F0 中位数分档（formants.py default_ceiling
 * 同规则：中位数 <165 Hz 用男声 5000，否则女声 5500），带 ±10 Hz 滞回。
 * 返回 true 表示上限刚切换（Worker 据此重建重采样核并重置跟踪器）。
 */
export class FormantCeilingController {
  ceilingHz: number

  private readonly f0History: number[] = []
  private readonly historyFrames: number

  constructor(options?: { initialCeilingHz?: number; historyFrames?: number }) {
    this.ceilingHz = options?.initialCeilingHz ?? CEILING_FEMALE_HZ
    this.historyFrames = options?.historyFrames ?? 30 // ≈0.6 s @ 20 ms
  }

  reset(): void {
    this.f0History.length = 0
  }

  update(f0Hz: number): boolean {
    this.f0History.push(f0Hz)
    if (this.f0History.length > this.historyFrames) this.f0History.shift()
    if (this.f0History.length < 8) return false // 至少 ≈0.16 s 有声再定档
    const median = medianOf(this.f0History)
    let want = this.ceilingHz
    if (median < MALE_F0_MEDIAN_HZ - CEILING_HYSTERESIS_HZ) want = CEILING_MALE_HZ
    else if (median > MALE_F0_MEDIAN_HZ + CEILING_HYSTERESIS_HZ) want = CEILING_FEMALE_HZ
    if (want !== this.ceilingHz) {
      this.ceilingHz = want
      return true
    }
    return false
  }
}

/* ------------------------------ 平滑与一次性估计 ------------------------------ */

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
 * 3 帧中值平滑器：有效帧进入中值缓冲（容量 3）；无效帧（静音/清辅音）
 * 清空缓冲并输出 null，重新发声后从当前帧独立起算，保证换元音时小球快速到位。
 */
export class VowelTrackSmoother {
  private readonly medianSpan: number
  private buffer: Array<{ f1Hz: number; f2Hz: number }> = []

  // 显式字段替代构造函数参数属性（项目与原型 tsconfig 均保持 erasableSyntaxOnly 写法）。
  constructor(medianSpan = 3) {
    this.medianSpan = medianSpan
  }

  reset(): void {
    this.buffer = []
  }

  /** 输入单帧原始估计（无效帧传 null），返回平滑后的追踪帧或 null */
  push(raw: TrackedFormants | null, t: number): VowelTrackFrame | null {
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
      clarity: raw.clarity,
    }
  }
}

export interface WindowAnalysis {
  poles: Pole[]
  candidates: PoleCandidate[]
  tracked: TrackedFormants | null
}

/**
 * 一次性整窗估计（离线分析/测试用；实时链路走 Worker 的增量重采样）：
 * 原生率窗 → 重采样低通（零前缀历史）→ 线性插值到 2×上限 → 预加重/高斯窗/
 * Burg 求根 → 包络峰候选 → 跟踪（每次调用独立起算，无跨窗状态）。
 */
export function estimateFormantsWindow(
  window: Float32Array | Float64Array,
  nativeRate: number,
  options?: { ceilingHz?: number },
): WindowAnalysis {
  const ceilingHz = options?.ceilingHz ?? CEILING_FEMALE_HZ
  const analysisRate = analysisRateForCeiling(ceilingHz)
  const kernel = designResampleKernel(nativeRate, analysisRate)
  const filtered = new Float64Array(window.length)
  const taps = kernel.length
  for (let i = 0; i < window.length; i += 1) {
    let acc = 0
    const base = i - (taps - 1) // 零前缀历史；与 Worker 流式滤波同一对齐
    for (let k = 0; k < taps; k += 1) {
      const idx = base + k
      if (idx >= 0) acc += kernel[k]! * (window[idx] ?? 0)
    }
    filtered[i] = acc
  }
  const outLen = analysisFrameLength(analysisRate)
  const resampled = resampleLinear(filtered, nativeRate / analysisRate, outLen)
  const frame = analyzeFramePoles(resampled, analysisRate)
  if (!frame) return { poles: [], candidates: [], tracked: null }
  const tracker = new FormantTracker()
  const candidates = envelopePeakCandidates(frame.poles, frame.coefficients, analysisRate, null)
  return { poles: frame.poles, candidates, tracked: tracker.push(candidates, ceilingHz) }
}
