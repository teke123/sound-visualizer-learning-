/**
 * 实时共振峰估计单测（Praat 同构新估计器，整体移植自实时声学原型）：
 *  - 合成元音（基频脉冲串激励谐振器组的源-滤波模型，F0=100 Hz，声源带
 *    −6 dB/倍频程倾斜）经 estimateFormantsWindow 一次性整窗估计，断言
 *    F1/F2 相对误差 < 15%（实时教学显示精度门限）。测试真值取
 *    src/renderers/vowelSpace.ts 的普通话单元音烘焙参考值——正是实时
 *    小球应落入的参考光斑位置，与产品验收口径一致；
 *  - Kaiser 重采样核的通带保留与阻带抑制、bandwidthQuality 分段、
 *    VowelTrackSmoother（毛刺剔除、无效帧清空）、FormantCeilingController
 *    滞回、envelopePeakCandidates 基础行为、退化输入与求根。
 */
import { describe, expect, it } from 'vitest'
import { MANDARIN_VOWEL_REFS } from '../../renderers/vowelSpace'
import {
  CEILING_FEMALE_HZ,
  CEILING_HYSTERESIS_HZ,
  CEILING_MALE_HZ,
  FORMANT_WINDOW_MS,
  LPC_ORDER,
  MALE_F0_MEDIAN_HZ,
  RESAMPLE_FILTER_TAPS,
  FormantCeilingController,
  VowelTrackSmoother,
  analysisFrameLength,
  analysisRateForCeiling,
  bandwidthQuality,
  burgLpc,
  designResampleKernel,
  envelopePeakCandidates,
  estimateFormantsWindow,
  fixRootsIntoUnitCircle,
  polynomialRoots,
  type Pole,
  type TrackedFormants,
} from '../formantEstimator'

const NATIVE_RATE = 48_000

/** 均方根 */
function rms(samples: ArrayLike<number>): number {
  let sumSquares = 0
  for (let i = 0; i < samples.length; i += 1) sumSquares += samples[i]! * samples[i]!
  return Math.sqrt(sumSquares / samples.length)
}

/** 正弦波（测试重采样核的通带保留与阻带抑制） */
function sine(hz: number, seconds: number, sampleRate = NATIVE_RATE, amplitude = 0.4): Float32Array {
  const out = new Float32Array(Math.round(seconds * sampleRate))
  for (let i = 0; i < out.length; i += 1) {
    out[i] = amplitude * Math.sin((2 * Math.PI * hz * i) / sampleRate)
  }
  return out
}

/** 整段 FIR 卷积（零前缀/零后缀历史），返回截掉首尾核过渡边缘的中段 */
function convolve(signal: Float32Array, kernel: Float64Array): Float64Array {
  const out = new Float64Array(signal.length)
  for (let i = 0; i < signal.length; i += 1) {
    let acc = 0
    const base = i - (kernel.length - 1)
    for (let k = 0; k < kernel.length; k += 1) {
      const idx = base + k
      if (idx >= 0) acc += kernel[k]! * (signal[idx] ?? 0)
    }
    out[i] = acc
  }
  return out.slice(kernel.length - 1, out.length - (kernel.length - 1))
}

/**
 * 源-滤波合成元音：基频脉冲串激励一组二阶谐振器（目标共振峰 F 与带宽 B），
 * 谐振器极点位置即真值：ω = 2πF/fs，r = exp(−πB/fs)。输出端级联一阶漏积分
 * 模拟真实声源的 −6 dB/倍频程倾斜（转角 ≈76 Hz，低于最低测试 F1）：实测
 * 频谱平直的脉冲串会让 /u//o/ 这类 F1–F2 靠近的低元音配对被 Burg 合并成
 * 单个宽极点（Praat 同构分析同此信号级特性），加倾斜后与真实发音的激励
 * 结构一致，用作估计器精度的基准信号。
 */
function synthVowel(
  formants: Array<{ hz: number; bandwidthHz: number }>,
  options: { f0Hz?: number; seconds?: number } = {},
): Float32Array {
  const f0 = options.f0Hz ?? 100
  const seconds = options.seconds ?? 0.35
  const n = Math.round(seconds * NATIVE_RATE)
  const period = Math.round(NATIVE_RATE / f0)
  const states = formants.map(() => ({ y1: 0, y2: 0 }))
  const out = new Float32Array(n)
  for (let i = 0; i < n; i += 1) {
    const impulse = i % period === 0 ? 0.3 : 0
    let sample = 0
    for (let k = 0; k < formants.length; k += 1) {
      const { hz, bandwidthHz } = formants[k]!
      const omega = (2 * Math.PI * hz) / NATIVE_RATE
      const r = Math.exp((-Math.PI * bandwidthHz) / NATIVE_RATE)
      const s = states[k]!
      const y = 2 * r * Math.cos(omega) * s.y1 - r * r * s.y2 + impulse
      states[k] = { y1: y, y2: s.y1 }
      sample += y
    }
    const prev = i > 0 ? out[i - 1]! : 0
    out[i] = sample + 0.99 * prev
  }
  return out
}

/** 一次性整窗估计：取稳态中段的 50 ms 分析窗（与实时窗长一致） */
function estimateAtSteadyState(signal: Float32Array): { f1Hz: number; f2Hz: number } {
  const win = Math.round((FORMANT_WINDOW_MS / 1000) * NATIVE_RATE)
  const start = Math.floor(signal.length / 3)
  const analysis = estimateFormantsWindow(signal.slice(start, start + win), NATIVE_RATE)
  expect(analysis.tracked).not.toBeNull()
  return { f1Hz: analysis.tracked!.f1Hz, f2Hz: analysis.tracked!.f2Hz }
}

function relativeError(estimated: number, truth: number): number {
  return Math.abs(estimated - truth) / truth
}

describe('Praat 同口径分析参数', () => {
  it('分析采样率 = 2×上限；窗长 = 50 ms×分析率', () => {
    expect(analysisRateForCeiling(CEILING_MALE_HZ)).toBe(10_000)
    expect(analysisRateForCeiling(CEILING_FEMALE_HZ)).toBe(11_000)
    expect(analysisFrameLength(11_000)).toBe(550)
    expect(analysisFrameLength(10_000)).toBe(500)
    expect(LPC_ORDER).toBe(10)
    expect(FORMANT_WINDOW_MS).toBe(50)
    expect(RESAMPLE_FILTER_TAPS).toBe(449)
  })
})

describe('Kaiser 重采样核（通带/阻带）', () => {
  const kernel = designResampleKernel(NATIVE_RATE, 11_000)

  it('通带正弦（440 Hz）能量保留', () => {
    const input = sine(440, 0.3)
    const filtered = convolve(input, kernel)
    expect(rms(filtered) / rms(input)).toBeGreaterThan(0.9)
  })

  it('阻带正弦（7000 Hz，高于分析奈奎斯特 5500）被强抑制，不折返污染分析频带', () => {
    const kept = convolve(sine(440, 0.3), kernel)
    const killed = convolve(sine(7_000, 0.3), kernel)
    expect(rms(killed) / rms(kept)).toBeLessThan(0.05)
  })

  it('通带正弦频率保持（上升过零计数估频）', () => {
    const filtered = convolve(sine(440, 0.3), kernel)
    let crossings = 0
    for (let i = 1; i < filtered.length; i += 1) {
      if (filtered[i - 1]! < 0 && filtered[i]! >= 0) crossings += 1
    }
    // 每周期恰一次上升过零；FIR 首尾过渡可能使计数偏差 ±1 次过零（±3.3 Hz），取 8 Hz 容差
    const seconds = filtered.length / NATIVE_RATE
    expect(Math.abs(crossings / seconds - 440)).toBeLessThan(8)
  })
})

describe('estimateFormantsWindow 合成元音（误差 < 15%）', () => {
  // 真值 = vowelSpace.ts 普通话单元音烘焙参考值（F1/F2，逐项断言与参考表一致）。
  // 带宽取窄带合成口径（50/70/110 Hz：共振峰越窄、峰间谷越深，Burg 分裂近邻
  // 共振峰越干净），F3 为补充共振峰。基频 100 Hz（男声典型值）。
  const VOWELS: Array<{ label: string; f3Hz: number }> = [
    { label: 'i', f3Hz: 3010 },
    { label: 'ü', f3Hz: 2800 },
    { label: 'u', f3Hz: 2500 },
    { label: 'a', f3Hz: 2440 },
    { label: 'o', f3Hz: 2400 },
    { label: 'e', f3Hz: 2600 },
    { label: 'er', f3Hz: 2700 },
  ].map((v) => {
    const ref = MANDARIN_VOWEL_REFS.find((r) => r.finalKey === v.label)
    if (!ref) throw new Error(`参考表缺少元音 ${v.label}`)
    return { ...v, f1Hz: ref.f1Hz, f2Hz: ref.f2Hz }
  })

  for (const { label, f1Hz, f2Hz, f3Hz } of VOWELS) {
    it(`元音 ${label}（F1=${f1Hz}, F2=${f2Hz}）F1/F2 估计误差 < 15%`, () => {
      const formants = [
        { hz: f1Hz, bandwidthHz: 50 },
        { hz: f2Hz, bandwidthHz: 70 },
        { hz: f3Hz, bandwidthHz: 110 },
      ]
      const estimate = estimateAtSteadyState(synthVowel(formants))
      expect(relativeError(estimate.f1Hz, f1Hz)).toBeLessThan(0.15)
      expect(relativeError(estimate.f2Hz, f2Hz)).toBeLessThan(0.15)
    })
  }

  it('合成元音带宽窄而干净，clarity 高分', () => {
    const signal = synthVowel([
      { hz: 609, bandwidthHz: 50 },
      { hz: 1195, bandwidthHz: 70 },
      { hz: 2440, bandwidthHz: 110 },
    ])
    const win = Math.round((FORMANT_WINDOW_MS / 1000) * NATIVE_RATE)
    const analysis = estimateFormantsWindow(signal.slice(7200, 7200 + win), NATIVE_RATE)
    // 窄带合成极点的估计带宽可能低于 40 Hz 的"疑似梳齿"下限（bandwidthQuality 记 0.7）
    expect(analysis.tracked!.clarity).toBeGreaterThanOrEqual(0.7)
  })
})

describe('bandwidthQuality 分段（Praat 口径带宽）', () => {
  it('极窄（<40，疑似梳齿）轻度降分', () => {
    expect(bandwidthQuality(5)).toBe(0.2) // 低于 10 Hz 视为退化
    expect(bandwidthQuality(20)).toBe(0.7)
  })

  it('40–600 Hz 满分（真实共振峰典型带宽）', () => {
    expect(bandwidthQuality(40)).toBe(1)
    expect(bandwidthQuality(300)).toBe(1)
    expect(bandwidthQuality(600)).toBe(1)
  })

  it('600–1400 Hz 线性衰减（圆唇元音宽 F2），>1400 记 0.2', () => {
    expect(bandwidthQuality(1000)).toBeCloseTo(0.675, 12)
    expect(bandwidthQuality(1400)).toBeCloseTo(0.35, 12)
    expect(bandwidthQuality(1500)).toBe(0.2)
  })
})

describe('VowelTrackSmoother（3 帧中值平滑）', () => {
  const tracked = (f1Hz: number, f2Hz: number, clarity = 1): TrackedFormants => ({
    f1Hz,
    f2Hz,
    f3Hz: 2500,
    f4Hz: 3400,
    clarity,
  })

  it('三帧取中位数，单帧毛刺被剔除', () => {
    const smoother = new VowelTrackSmoother()
    expect(smoother.push(tracked(700, 1100), 0.05)?.f1Hz).toBe(700)
    expect(smoother.push(tracked(710, 1120), 0.07)?.f1Hz).toBe(705)
    expect(smoother.push(tracked(900, 1150), 0.09)?.f1Hz).toBe(710) // 中位数剔除 900 毛刺
    expect(smoother.push(tracked(720, 1130), 0.11)?.f1Hz).toBe(720)
  })

  it('无效帧清空缓冲：重新发声后从当前帧独立起算', () => {
    const smoother = new VowelTrackSmoother()
    smoother.push(tracked(700, 1100), 0.05)
    smoother.push(tracked(710, 1120), 0.07)
    expect(smoother.push(null, 0.09)).toBeNull()
    expect(smoother.push(tracked(300, 870), 0.11)?.f1Hz).toBe(300)
  })

  it('输出携带原始帧 clarity（带宽质量）', () => {
    const smoother = new VowelTrackSmoother()
    expect(smoother.push(tracked(700, 1100, 0.8), 0.05)?.clarity).toBe(0.8)
  })
})

describe('FormantCeilingController（F0 中位数分档 + 滞回）', () => {
  it('积累 8 帧后按中位数切换男声上限，且只切换一次', () => {
    const controller = new FormantCeilingController()
    expect(controller.ceilingHz).toBe(CEILING_FEMALE_HZ)
    for (let i = 0; i < 7; i += 1) expect(controller.update(100)).toBe(false) // 历史 <8 帧不定档
    expect(controller.update(100)).toBe(true) // 中位数 100 < 155 → 男声 5000
    expect(controller.ceilingHz).toBe(CEILING_MALE_HZ)
    expect(controller.update(100)).toBe(false) // 已在男声档，不再切换
  })

  it('滞回带内（165±10 Hz）不切换', () => {
    const controller = new FormantCeilingController()
    for (let i = 0; i < 8; i += 1) expect(controller.update(MALE_F0_MEDIAN_HZ - CEILING_HYSTERESIS_HZ + 5)).toBe(false)
    expect(controller.ceilingHz).toBe(CEILING_FEMALE_HZ)
  })

  it('女声档需要中位数高于 165+10 才回切', () => {
    const controller = new FormantCeilingController({ initialCeilingHz: CEILING_MALE_HZ })
    for (let i = 0; i < 8; i += 1) expect(controller.update(170)).toBe(false) // 170 ≤ 175 → 保持男声
    // 历史容量 30：第 9 个 180 使中位数越过 175 → 恰在 i=8 回切一次
    for (let i = 0; i < 12; i += 1) expect(controller.update(180)).toBe(i === 8)
    expect(controller.ceilingHz).toBe(CEILING_FEMALE_HZ)
    expect(controller.update(180)).toBe(false) // 已在女声档，不再切换
  })
})

describe('envelopePeakCandidates 基础行为', () => {
  // 双二阶节合成的 LPC 系数：包络 |1/A| 在 F1/F2 处有局部峰。
  // envelopePeakCandidates 接收 BurgSolution.coefficients 口径（a₁…a_P，不含首 1，
  // 且 A(z) = 1 − Σ a_k z^{−k}，故 a_k = −(多项式 z^{−k} 系数)）
  const ANALYSIS_RATE = 11_000
  function sectionCoefficients(poles: Array<{ hz: number; bandwidthHz: number }>): Float64Array {
    // A(z) = ∏ (1 − 2r·cosω·z⁻¹ + r²·z⁻²)，r = exp(−πB/fs)，ω = 2πF/fs
    let coeffs = [1]
    for (const { hz, bandwidthHz } of poles) {
      const r = Math.exp((-Math.PI * bandwidthHz) / ANALYSIS_RATE)
      const omega = (2 * Math.PI * hz) / ANALYSIS_RATE
      const section = [1, -2 * r * Math.cos(omega), r * r]
      const next = new Array<number>(coeffs.length + 2).fill(0)
      for (let i = 0; i < coeffs.length; i += 1) {
        for (let j = 0; j < section.length; j += 1) next[i + j]! += coeffs[i]! * section[j]!
      }
      coeffs = next
    }
    return Float64Array.from(coeffs.slice(1), (c) => -c)
  }

  const POLES: Pole[] = [
    { freqHz: 600, bandwidthHz: 100 },
    { freqHz: 1200, bandwidthHz: 120 },
  ]
  const coefficients = sectionCoefficients([
    { hz: 600, bandwidthHz: 100 },
    { hz: 1200, bandwidthHz: 120 },
  ])

  it('峰关联极点：按频率升序输出两个候选，频率与得分合理', () => {
    const candidates = envelopePeakCandidates(POLES, coefficients, ANALYSIS_RATE, null)
    expect(candidates.length).toBe(2)
    expect(candidates[0]!.freqHz).toBeGreaterThan(560)
    expect(candidates[0]!.freqHz).toBeLessThan(640)
    expect(candidates[1]!.freqHz).toBeGreaterThan(1160)
    expect(candidates[1]!.freqHz).toBeLessThan(1240)
    for (const cand of candidates) {
      expect(cand.score).toBeGreaterThan(0.5)
      expect(cand.combish).toBe(false)
    }
  })

  it('谐波梳齿软降权：F0 已知时贴 k·F0 的窄极点分数减半，不作硬淘汰', () => {
    const neutral = envelopePeakCandidates(POLES, coefficients, ANALYSIS_RATE, null)
    const comb = envelopePeakCandidates(POLES, coefficients, ANALYSIS_RATE, 600)
    expect(comb.every((c) => c.combish)).toBe(true)
    for (let i = 0; i < neutral.length; i += 1) {
      expect(comb[i]!.score).toBeCloseTo(neutral[i]!.score * 0.5, 6)
    }
    expect(comb.every((c) => c.score >= 0.2)).toBe(true)
  })

  it('空极点返回空候选', () => {
    expect(envelopePeakCandidates([], coefficients, ANALYSIS_RATE, null)).toEqual([])
  })
})

describe('退化输入与求根', () => {
  it('全零帧与短帧 Burg 返回 null（静音不输出）', () => {
    expect(burgLpc(new Float64Array(320), LPC_ORDER)).toBeNull()
    expect(burgLpc(new Float64Array(4), LPC_ORDER)).toBeNull()
  })

  it('全零窗一次性估计返回空结果', () => {
    const win = Math.round((FORMANT_WINDOW_MS / 1000) * NATIVE_RATE)
    const analysis = estimateFormantsWindow(new Float32Array(win), NATIVE_RATE)
    expect(analysis.poles).toEqual([])
    expect(analysis.candidates).toEqual([])
    expect(analysis.tracked).toBeNull()
  })

  it('polynomialRoots 求二阶节共轭根对，fixRootsIntoUnitCircle 镜像圆外根', () => {
    type ComplexRoot = ReturnType<typeof polynomialRoots>[number]
    const r = 0.9
    const omega = Math.PI / 3
    const roots = polynomialRoots(Float64Array.from([1, -2 * r * Math.cos(omega), r * r]))
    expect(roots).toHaveLength(2)
    for (const root of roots) {
      expect(Math.abs(Math.hypot(root.re, root.im) - r)).toBeLessThan(1e-6)
      const angle = Math.abs(Math.atan2(root.im, root.re))
      expect(Math.abs(angle - omega)).toBeLessThan(1e-6)
    }
    const circleOut: ComplexRoot[] = [{ re: 1.2, im: 0 }]
    fixRootsIntoUnitCircle(circleOut)
    expect(Math.abs(Math.hypot(circleOut[0]!.re, circleOut[0]!.im) - 1 / 1.2)).toBeLessThan(1e-12)
  })
})
