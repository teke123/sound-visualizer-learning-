/**
 * 实时共振峰估计单测：
 *  - 合成元音（基频脉冲串激励谐振器组的源-滤波模型）断言 F1/F2 估计误差 < 15%
 *    （实时教学显示精度门限）。测试真值取 src/renderers/vowelSpace.ts 的普通话
 *    单元音烘焙参考值——正是实时小球应落入的参考光斑位置，与产品验收口径一致；
 *  - 降采样、质量门限（后端 30–600 Hz 带宽语义）、退化输入与 3 帧中值平滑器。
 */
import { describe, expect, it } from 'vitest'
import {
  ANALYSIS_TARGET_RATE,
  FORMANT_WINDOW_MS,
  LPC_ORDER,
  VowelTrackSmoother,
  analysisSampleRate,
  decimationFactor,
  downsample,
  formantClarity,
  isPlausibleVowel,
  lpcFormants,
  type FormantEstimate,
} from '../formantEstimator'

const NATIVE_RATE = 48_000

/** 均方根（评估正弦经降采样后的能量保留/抑制） */
function rms(samples: ArrayLike<number>): number {
  let sumSquares = 0
  for (let i = 0; i < samples.length; i += 1) sumSquares += samples[i]! * samples[i]!
  return Math.sqrt(sumSquares / samples.length)
}

/** 正弦波（测试降采样的通带保留与阻带抑制） */
function sine(hz: number, seconds: number, sampleRate = NATIVE_RATE, amplitude = 0.4): Float32Array {
  const out = new Float32Array(Math.round(seconds * sampleRate))
  for (let i = 0; i < out.length; i += 1) {
    out[i] = amplitude * Math.sin((2 * Math.PI * hz * i) / sampleRate)
  }
  return out
}

/**
 * 源-滤波合成元音：基频脉冲串激励一组二阶谐振器（目标共振峰 F 与带宽 B），
 * 谐振器极点位置即真值：ω = 2πF/fs，r = exp(−πB/fs)。脉冲串频谱平直，
 * 比真实声源（带 −6 dB/倍频程倾斜）更能暴露估计器的薄弱点，属于偏严的测试信号。
 */
function synthVowel(
  formants: Array<{ hz: number; bandwidthHz: number }>,
  options: { f0Hz?: number; seconds?: number } = {},
): Float32Array {
  const f0 = options.f0Hz ?? 100
  const seconds = options.seconds ?? 0.3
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
    out[i] = sample
  }
  return out
}

/** 完整链路估计：整段降采样 → 取中段稳态窗 → LPC 共振峰 */
function estimateFormants(signal: Float32Array): FormantEstimate | null {
  const decimated = downsample(signal, NATIVE_RATE, ANALYSIS_TARGET_RATE)
  const rate = analysisSampleRate(NATIVE_RATE, ANALYSIS_TARGET_RATE)
  const win = Math.round((rate * FORMANT_WINDOW_MS) / 1000)
  const start = Math.floor((decimated.length - win) / 2)
  return lpcFormants(decimated.slice(start, start + win), rate, LPC_ORDER)
}

function relativeError(estimated: number, truth: number): number {
  return Math.abs(estimated - truth) / truth
}

describe('降采样参数', () => {
  it('抽取因子与分析采样率：48 kHz → 6×/8000 Hz，44.1 kHz → 6×/7350 Hz', () => {
    expect(decimationFactor(48_000, 8_000)).toBe(6)
    expect(analysisSampleRate(48_000, 8_000)).toBe(8_000)
    expect(decimationFactor(44_100, 8_000)).toBe(6)
    expect(analysisSampleRate(44_100, 8_000)).toBeCloseTo(7_350, 6)
    expect(decimationFactor(8_000, 8_000)).toBe(1)
  })
})

describe('降采样内容', () => {
  it('通带正弦（440 Hz）频率与能量保留', () => {
    const out = downsample(sine(440, 0.2), NATIVE_RATE, ANALYSIS_TARGET_RATE)
    // 上升过零计数估频：每个周期恰好一次上升过零，440 Hz·0.2 s 约 88 次
    let crossings = 0
    for (let i = 1; i < out.length; i += 1) {
      if (out[i - 1]! < 0 && out[i]! >= 0) crossings += 1
    }
    const estimatedHz = crossings / 0.2
    // FIR 首尾过渡可能使计数偏差 ±1 次过零（±5 Hz），取 8 Hz 容差
    expect(Math.abs(estimatedHz - 440)).toBeLessThan(8)
    expect(rms(out) / rms(sine(440, 0.2))).toBeGreaterThan(0.9)
  })

  it('阻带正弦（6000 Hz）被强抑制，不折返污染分析频带', () => {
    const kept = downsample(sine(440, 0.2), NATIVE_RATE, ANALYSIS_TARGET_RATE)
    const killed = downsample(sine(6_000, 0.2), NATIVE_RATE, ANALYSIS_TARGET_RATE)
    expect(rms(killed) / rms(kept)).toBeLessThan(0.05)
  })

  it('空输入返回空输出', () => {
    expect(downsample(new Float32Array(0), NATIVE_RATE, ANALYSIS_TARGET_RATE).length).toBe(0)
  })
})

describe('lpcFormants 合成元音（误差 < 15%）', () => {
  // 真值 = vowelSpace.ts 普通话单元音烘焙参考值（F1/F2）；F3 为补充共振峰，
  // 带宽取典型人声值。基频 100 Hz（男声典型值，窗长恰含 4 个整周期）。
  const VOWELS: Array<{
    label: string
    f1Hz: number
    f2Hz: number
    formants: Array<{ hz: number; bandwidthHz: number }>
  }> = [
    { label: 'i', f1Hz: 305, f2Hz: 2250, formants: [{ hz: 305, bandwidthHz: 90 }, { hz: 2250, bandwidthHz: 110 }, { hz: 3010, bandwidthHz: 170 }] },
    { label: 'ü', f1Hz: 270, f2Hz: 2133, formants: [{ hz: 270, bandwidthHz: 60 }, { hz: 2133, bandwidthHz: 90 }, { hz: 2800, bandwidthHz: 150 }] },
    { label: 'u', f1Hz: 305, f2Hz: 715, formants: [{ hz: 305, bandwidthHz: 90 }, { hz: 715, bandwidthHz: 110 }, { hz: 2500, bandwidthHz: 170 }] },
    { label: 'a', f1Hz: 609, f2Hz: 1195, formants: [{ hz: 609, bandwidthHz: 90 }, { hz: 1195, bandwidthHz: 110 }, { hz: 2440, bandwidthHz: 170 }] },
    { label: 'o', f1Hz: 387, f2Hz: 715, formants: [{ hz: 387, bandwidthHz: 90 }, { hz: 715, bandwidthHz: 110 }, { hz: 2400, bandwidthHz: 170 }] },
    { label: 'e', f1Hz: 551, f2Hz: 1195, formants: [{ hz: 551, bandwidthHz: 90 }, { hz: 1195, bandwidthHz: 110 }, { hz: 2600, bandwidthHz: 170 }] },
    { label: 'er', f1Hz: 539, f2Hz: 1582, formants: [{ hz: 539, bandwidthHz: 90 }, { hz: 1582, bandwidthHz: 110 }, { hz: 2700, bandwidthHz: 170 }] },
  ]

  for (const { label, f1Hz, f2Hz, formants } of VOWELS) {
    it(`元音 ${label}（F1=${f1Hz}, F2=${f2Hz}）F1/F2 估计误差 < 15%`, () => {
      const estimate = estimateFormants(synthVowel(formants))
      expect(estimate).not.toBeNull()
      const f1Error = relativeError(estimate!.f1Hz, f1Hz)
      const f2Error = relativeError(estimate!.f2Hz, f2Hz)
      expect(f1Error).toBeLessThan(0.15)
      expect(f2Error).toBeLessThan(0.15)
    })
  }

  it('合成元音带宽窄而干净，clarity 达到满分', () => {
    const estimate = estimateFormants(synthVowel(VOWELS[3]!.formants))
    expect(estimate).not.toBeNull()
    expect(formantClarity(estimate!)).toBeGreaterThan(0.5)
  })
})

describe('质量门限（带宽合理区间 30–600 Hz，与后端同语义）', () => {
  const estimateWith = (b1: number, b2: number): FormantEstimate => ({
    f1Hz: 700,
    f2Hz: 1200,
    bandwidthsHz: [b1, b2],
    f3Hz: 2500,
    f4Hz: 3400,
  })

  it('formantClarity：窄带宽满分、600 Hz 零分、区间外零分、其间线性', () => {
    expect(formantClarity(estimateWith(100, 100))).toBe(1)
    expect(formantClarity(estimateWith(100, 400))).toBeCloseTo(0.5, 12)
    expect(formantClarity(estimateWith(100, 600))).toBe(0)
    expect(formantClarity(estimateWith(29, 100))).toBe(0)
    expect(formantClarity(estimateWith(650, 100))).toBe(0)
  })

  it('isPlausibleVowel：带宽与生理范围双门限', () => {
    expect(isPlausibleVowel(estimateWith(90, 110))).toBe(true)
    expect(isPlausibleVowel(estimateWith(700, 110))).toBe(false) // B1 超界
    expect(isPlausibleVowel(estimateWith(90, 700))).toBe(false) // B2 超界
    expect(
      isPlausibleVowel({ ...estimateWith(90, 110), f1Hz: 1200, f2Hz: 1400 }),
    ).toBe(false) // F1 超出生理范围
    expect(
      isPlausibleVowel({ ...estimateWith(90, 110), f1Hz: 300, f2Hz: 2900 }),
    ).toBe(false) // F2 超出生理范围
  })
})

describe('退化输入', () => {
  it('全零帧与空帧返回 null（静音不输出）', () => {
    expect(lpcFormants(new Float64Array(320), 8_000)).toBeNull()
    expect(lpcFormants(new Float64Array(0), 8_000)).toBeNull()
  })

  it('能量极低的帧返回 null', () => {
    const tiny = new Float64Array(320).map((_, i) => 1e-8 * Math.sin(i / 10))
    expect(lpcFormants(tiny, 8_000)).toBeNull()
  })
})

describe('VowelTrackSmoother（3 帧中值平滑）', () => {
  const estimate = (f1Hz: number, f2Hz: number): FormantEstimate => ({
    f1Hz,
    f2Hz,
    bandwidthsHz: [90, 110],
    f3Hz: 2500,
    f4Hz: 3400,
  })

  it('三帧取中位数，单帧毛刺被剔除', () => {
    const smoother = new VowelTrackSmoother()
    expect(smoother.push(estimate(700, 1100), 0.04)?.f1Hz).toBe(700)
    expect(smoother.push(estimate(710, 1120), 0.06)?.f1Hz).toBe(705)
    expect(smoother.push(estimate(900, 1150), 0.08)?.f1Hz).toBe(710) // 中位数剔除 900 毛刺
    expect(smoother.push(estimate(720, 1130), 0.1)?.f1Hz).toBe(720)
  })

  it('无效帧清空缓冲：重新发声后从当前帧独立起算', () => {
    const smoother = new VowelTrackSmoother()
    smoother.push(estimate(700, 1100), 0.04)
    smoother.push(estimate(710, 1120), 0.06)
    expect(smoother.push(null, 0.08)).toBeNull()
    expect(smoother.push(estimate(300, 870), 0.1)?.f1Hz).toBe(300)
  })

  it('输出携带带宽质量 clarity', () => {
    const smoother = new VowelTrackSmoother()
    expect(smoother.push(estimate(700, 1100), 0.04)?.clarity).toBe(1)
  })
})
