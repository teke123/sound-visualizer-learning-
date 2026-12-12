import { describe, expect, it } from 'vitest'
import {
  bridgeVoicedGaps,
  listPlotGaps,
  splitByConfidence,
  type CurvePlotPoint,
} from '../curveSegments'

/** 10ms 网格帧的绘图点：y＝五度值（null 缺口），tSec 秒，强度 dB */
function pts(specs: Array<[tSec: number, y: number | null, db: number | null]>): CurvePlotPoint[] {
  return specs.map(([tSec, y, db], i) => ({
    x: i,
    y,
    conf: y === null ? 0 : 0.9,
    src: y === null ? null : 'measured',
    tSec,
    intensityDb: db,
  }))
}

describe('bridgeVoicedGaps', () => {
  it('bridges a short voiced gap with interpolated dotted points', () => {
    // 60ms 缺口（6 个 null 帧），强度未跌出峰值 −22dB
    const input = pts([
      [0.00, 4.0, 80],
      [0.01, null, 74],
      [0.02, null, 72],
      [0.03, null, 70],
      [0.04, null, 69],
      [0.05, null, 68],
      [0.06, null, 67],
      [0.07, 3.4, 78],
    ])
    const out = bridgeVoicedGaps(input)
    expect(out.filter((p) => p.bridged)).toHaveLength(6)
    expect(out.filter((p) => p.y !== null)).toHaveLength(8)
    const first = out[1]!
    expect(first.bridged).toBe(true)
    expect(first.conf).toBe(0)
    expect(first.src).toBeNull()
    // 线性内插：4.0 与 3.4 之间的第 1 个补点
    expect(first.y).toBeCloseTo(4.0 + (3.4 - 4.0) / 7, 8)
    // 原点列不动
    expect(input[1]!.y).toBeNull()
  })

  it('keeps a long gap broken', () => {
    const input = pts([
      [0.00, 4.0, 80],
      ...Array.from({ length: 16 }, (_, k) => [0.01 + k * 0.01, null, 70] as [number, number | null, number | null]),
      [0.17, 3.0, 80],
    ])
    const out = bridgeVoicedGaps(input)
    expect(out.filter((p) => p.bridged)).toHaveLength(0)
    expect(out.filter((p) => p.y === null)).toHaveLength(16)
  })

  it('keeps a short but silent gap broken (intensity falls out of voicing range)', () => {
    const input = pts([
      [0.00, 4.0, 80],
      [0.01, null, 60],
      [0.02, null, 52],
      [0.03, 3.6, 79],
    ])
    const out = bridgeVoicedGaps(input)
    expect(out.filter((p) => p.bridged)).toHaveLength(0)
    expect(out.filter((p) => p.y === null)).toHaveLength(2)
  })

  it('does not bridge when a null frame has no intensity reading', () => {
    const input = pts([
      [0.00, 4.0, 80],
      [0.01, null, 70],
      [0.02, null, null],
      [0.03, 3.6, 79],
    ])
    expect(bridgeVoicedGaps(input).filter((p) => p.bridged)).toHaveLength(0)
  })

  it('bridges at most up to the 120ms rescue window (inclusive)', () => {
    // 锚点距 0.12s（11 个 null 帧）→ 恰好桥接
    const atLimit = pts([
      [0.00, 3.0, 80],
      ...Array.from({ length: 11 }, (_, k) => [0.01 + k * 0.01, null, 70] as [number, number | null, number | null]),
      [0.12, 3.2, 80],
    ])
    expect(bridgeVoicedGaps(atLimit).filter((p) => p.bridged)).toHaveLength(11)
    // 锚点距 0.13s → 断开
    const overLimit = pts([
      [0.00, 3.0, 80],
      ...Array.from({ length: 12 }, (_, k) => [0.01 + k * 0.01, null, 70] as [number, number | null, number | null]),
      [0.13, 3.2, 80],
    ])
    expect(bridgeVoicedGaps(overLimit).filter((p) => p.bridged)).toHaveLength(0)
  })

  it('ignores leading and trailing gaps without two anchors', () => {
    const input = pts([
      [0.00, null, 70],
      [0.01, null, 70],
      [0.02, 4.0, 80],
      [0.03, 3.8, 80],
      [0.04, null, 70],
      [0.05, null, 70],
    ])
    expect(bridgeVoicedGaps(input).filter((p) => p.bridged)).toHaveLength(0)
  })
})

describe('listPlotGaps', () => {
  it('reports internal gaps with voiced flags and anchor spans', () => {
    const input = pts([
      [0.00, 4.0, 80],
      [0.01, null, 72],
      [0.02, 3.8, 79],
      [0.03, 3.6, 79],
      [0.04, null, 50],
      [0.05, null, 45],
      [0.06, 3.4, 78],
    ])
    const gaps = listPlotGaps(input)
    expect(gaps).toEqual([
      { left: input[0], right: input[2], startSec: 0, endSec: 0.02, voiced: true },
      { left: input[3], right: input[6], startSec: 0.03, endSec: 0.06, voiced: false },
    ])
  })
})

describe('splitByConfidence with bridged points', () => {
  it('routes bridged points into the dotted series and keeps solid runs intact', () => {
    const input = pts([
      [0.00, 4.0, 80],
      [0.01, null, 72],
      [0.02, 3.8, 79],
      [0.03, 3.6, 79],
    ])
    const { solid, dotted } = splitByConfidence(bridgeVoicedGaps(input))
    // 桥接点 conf=0 归点线；点线→实线过渡时共享 3.8 端点（既有语义）
    expect(solid.filter(Boolean)).toEqual([[2, 3.8], [3, 3.6]])
    const dottedPts = dotted.filter(Boolean) as Array<[number, number]>
    expect(dottedPts).toHaveLength(3)
    expect(dottedPts[0]).toEqual([0, 4])
    expect(dottedPts.at(-1)).toEqual([2, 3.8])
  })
})
