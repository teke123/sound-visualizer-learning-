/**
 * 目标调型纯计算模块单测：
 *  - PCHIP 单调性与不过冲（Fritsch–Carlson 性质）；
 *  - 控制点合成与调值串（与音系表 TONES 调值同口径）；
 *  - 五度 → 半音 → Hz 换算一致性（复用 realtimeAcoustics 口径，不另立第二套）。
 */
import { describe, expect, it } from 'vitest'
import { TONE_BY_INDEX } from '@/phonology/mandarin'
import {
  rangeDegreeToSemitone,
  semitoneToHz,
  toneTargetContour,
  type PitchRangeHz,
} from '@/utils/realtimeAcoustics'
import {
  DEFAULT_TONE_RANGE_HZ,
  TONE_CURVE_SAMPLES,
  evalPchip,
  pchipSlopes,
  sampleToneCurve,
  toneControlPoints,
  toneDegreeToHz,
  toneValueString,
} from '../toneTarget'

const RANGE: PitchRangeHz = { fLo: 85, fHi: 320 }

describe('pchipSlopes（Fritsch–Carlson 分段斜率）', () => {
  it('单调数据：内部点取调和平均，全部斜率与数据同向', () => {
    // 等距递增：段斜率均为 1，调和平均仍为 1，端点单侧差商为 1
    expect(pchipSlopes([0, 1, 2], [0, 1, 2])).toEqual([1, 1, 1])
  })

  it('局部极值点斜率取零（波峰波谷落在控制点）', () => {
    // 数据先升后降，中间点为极大值 → 斜率 0
    const slopes = pchipSlopes([0, 1, 2], [0, 1, 0])
    expect(slopes[1]).toBe(0)
    expect(slopes[0]).toBe(1)
    expect(slopes[2]).toBe(-1)
  })

  it('数据点少于 2 个时不产生分段斜率', () => {
    expect(pchipSlopes([], [])).toEqual([])
    expect(pchipSlopes([0], [3])).toEqual([0])
  })
})

describe('evalPchip（分段三次 Hermite 插值）', () => {
  it('曲线精确通过全部控制点', () => {
    const xs = [0, 0.45, 1]
    const ys = [2, 1, 4]
    const slopes = pchipSlopes(xs, ys)
    for (let i = 0; i < xs.length; i += 1) {
      expect(evalPchip(xs, ys, slopes, xs[i]!)).toBeCloseTo(ys[i]!, 12)
    }
  })

  it('越界输入截断到端点值', () => {
    const xs = [0, 1]
    const ys = [2, 4]
    const slopes = pchipSlopes(xs, ys)
    expect(evalPchip(xs, ys, slopes, -1)).toBe(2)
    expect(evalPchip(xs, ys, slopes, 2)).toBe(4)
  })
})

describe('sampleToneCurve（四声调型的单调性与不过冲）', () => {
  it('采样点数固定为 TONE_CURVE_SAMPLES，时间覆盖 0–1', () => {
    const curve = sampleToneCurve(toneControlPoints(2))
    expect(curve).toHaveLength(TONE_CURVE_SAMPLES)
    expect(curve[0]!.t).toBe(0)
    expect(curve[curve.length - 1]!.t).toBe(1)
  })

  it('第一声（55）：全程平直等于 5 度', () => {
    const curve = sampleToneCurve(toneControlPoints(1))
    for (const p of curve) expect(p.degree).toBeCloseTo(5, 9)
  })

  it('第二声（35）：单调不减，不越过数据区间 [3, 5]', () => {
    const curve = sampleToneCurve(toneControlPoints(2))
    for (let i = 1; i < curve.length; i += 1) {
      expect(curve[i]!.degree).toBeGreaterThanOrEqual(curve[i - 1]!.degree - 1e-9)
    }
    for (const p of curve) {
      expect(p.degree).toBeGreaterThanOrEqual(3 - 1e-9)
      expect(p.degree).toBeLessThanOrEqual(5 + 1e-9)
    }
  })

  it('第三声（214）：先降后升，谷底在中点控制点处，不越过数据区间 [1, 4]', () => {
    const curve = sampleToneCurve(toneControlPoints(3))
    const midIndex = curve.findIndex((p) => p.t >= 0.45)
    for (let i = 1; i <= midIndex; i += 1) {
      expect(curve[i]!.degree).toBeLessThanOrEqual(curve[i - 1]!.degree + 1e-9)
    }
    for (let i = midIndex + 1; i < curve.length; i += 1) {
      expect(curve[i]!.degree).toBeGreaterThanOrEqual(curve[i - 1]!.degree - 1e-9)
    }
    for (const p of curve) {
      expect(p.degree).toBeGreaterThanOrEqual(1 - 1e-9)
      expect(p.degree).toBeLessThanOrEqual(4 + 1e-9)
    }
  })

  it('第四声（51）：单调不增，不越过数据区间 [1, 5]', () => {
    const curve = sampleToneCurve(toneControlPoints(4))
    for (let i = 1; i < curve.length; i += 1) {
      expect(curve[i]!.degree).toBeLessThanOrEqual(curve[i - 1]!.degree + 1e-9)
    }
    for (const p of curve) {
      expect(p.degree).toBeGreaterThanOrEqual(1 - 1e-9)
      expect(p.degree).toBeLessThanOrEqual(5 + 1e-9)
    }
  })
})

describe('toneControlPoints（起/中/尾三点合成）', () => {
  it('三点轮廓（第三声）直接采用 realtimeAcoustics 的降升折线', () => {
    expect(toneControlPoints(3)).toEqual([
      { t: 0, degree: 2 },
      { t: 0.45, degree: 1 },
      { t: 1, degree: 4 },
    ])
    expect(toneTargetContour(3)).toHaveLength(3)
  })

  it('两段式轮廓在中点线性插值补控制点', () => {
    expect(toneControlPoints(1)).toEqual([
      { t: 0, degree: 5 },
      { t: 0.5, degree: 5 },
      { t: 1, degree: 5 },
    ])
    expect(toneControlPoints(2)).toEqual([
      { t: 0, degree: 3 },
      { t: 0.5, degree: 4 },
      { t: 1, degree: 5 },
    ])
  })
})

describe('toneValueString（调值串书写惯例）', () => {
  it('四声调值串：平调两位、单调首尾两位、凹凸调三位', () => {
    expect(toneValueString(toneControlPoints(1))).toBe('55')
    expect(toneValueString(toneControlPoints(2))).toBe('35')
    expect(toneValueString(toneControlPoints(3))).toBe('214')
    expect(toneValueString(toneControlPoints(4))).toBe('51')
  })

  it('与音系表 TONES 的调值字段同口径（跨模块一致性）', () => {
    for (const tone of [1, 2, 3, 4] as const) {
      const info = TONE_BY_INDEX.get(tone)
      expect(info).toBeDefined()
      expect(toneValueString(toneControlPoints(tone))).toBe(info!.value)
    }
  })
})

describe('toneDegreeToHz（五度 → Hz，复用 realtimeAcoustics 换算口径）', () => {
  it('与 rangeDegreeToSemitone + semitoneToHz 的复合完全一致', () => {
    for (let degree = 1; degree <= 5; degree += 1) {
      const direct = semitoneToHz(rangeDegreeToSemitone(RANGE, degree))
      expect(toneDegreeToHz(RANGE, degree)).toBeCloseTo(direct, 9)
    }
  })

  it('音域锚定：1 度 = fLo、5 度 = fHi，中间度严格递增', () => {
    expect(toneDegreeToHz(RANGE, 1)).toBeCloseTo(RANGE.fLo, 9)
    expect(toneDegreeToHz(RANGE, 5)).toBeCloseTo(RANGE.fHi, 9)
    for (let degree = 2; degree <= 5; degree += 1) {
      expect(toneDegreeToHz(RANGE, degree)).toBeGreaterThan(toneDegreeToHz(RANGE, degree - 1))
    }
  })

  it('默认教学音域自洽（fLo < fHi，覆盖成人基频区间）', () => {
    expect(DEFAULT_TONE_RANGE_HZ.fLo).toBeLessThan(DEFAULT_TONE_RANGE_HZ.fHi)
  })
})
