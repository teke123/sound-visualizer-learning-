/** toneBand：六人参考范围带 → 堆叠面积对的纯函数回归 */
import { describe, expect, it } from 'vitest'
import { bandSeries, BAND_FILL_COLOR } from '../toneBand'
import type { ReferenceBand } from '@/api'

/** 两音节带：第一音节中段一人断点（count 1 → null），第二音节完整 */
function sampleBand(): ReferenceBand {
  const seg = (gapIndex: number | null) => ({
    mean: Array.from({ length: 21 }, (_, p) =>
      p === gapIndex ? null : Number((3 + 0.1 * p).toFixed(3))),
    sd: Array.from({ length: 21 }, (_, p) => (p === gapIndex ? null : 0.5)),
    count: Array.from({ length: 21 }, (_, p) => (p === gapIndex ? 1 : 6)),
  })
  return {
    kind: 'degree_mean_sd',
    points: 21,
    segments: [seg(7), seg(null)],
  }
}

describe('bandSeries', () => {
  it('空输入返回 null', () => {
    expect(bandSeries(null, 1)).toBeNull()
    expect(bandSeries({ kind: 'degree_mean_sd', points: 21, segments: [] }, 1)).toBeNull()
    expect(bandSeries(sampleBand(), 0)).toBeNull()
  })

  it('音节偏移：x = 音节序号 + u，音节间以 null 分隔', () => {
    const s = bandSeries(sampleBand(), 2)!
    // 两音节 × 21 点 + 1 个分隔 null = 43 项
    expect(s.lo).toHaveLength(21 + 1 + 21)
    expect(s.lo[21]).toBeNull()
    expect(s.lo[0]![0]).toBe(0)
    expect(s.lo[20]![0]).toBe(1)          // 第 1 音节末点 u=1
    expect(s.lo[22]![0]).toBe(1)          // 第 2 音节首点 u=0
    expect(s.lo[30]![0]).toBeCloseTo(1.4, 10)  // 第 2 音节 p=8 → x = 1.4
    expect(s.span[42]![0]).toBe(2)
  })

  it('带宽 = mean ± sd，断口断开', () => {
    const s = bandSeries(sampleBand(), 1)!
    expect(s.lo[0]![1]).toBe(2.5)         // mean 3.0 - sd 0.5
    expect(s.span[0]![1]).toBe(1.0)       // (3.0+0.5) - (3.0-0.5)
    expect(s.lo[7]).toBeNull()            // count < 2 的点
    expect(s.span[7]).toBeNull()
    // 断口两侧保持断开：相邻项为 null
    expect(s.lo[6]).not.toBeNull()
    expect(s.lo[8]).not.toBeNull()
  })

  it('ys 汇集带内全部有限值供 y 轴外扩，不含断口', () => {
    const s = bandSeries(sampleBand(), 2)!
    const valid = s.ys.length
    expect(s.ys).toContain(2.5)
    expect(s.ys).toContain(Math.min(...s.ys))
    // 41 个有效点（1 个断口）× 上下缘
    expect(valid).toBe(82)
  })

  it('填充色与原型同款浅蓝', () => {
    expect(BAND_FILL_COLOR).toBe('rgba(11, 114, 185, 0.13)')
  })
})
