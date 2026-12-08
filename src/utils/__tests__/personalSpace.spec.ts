/**
 * 个人元音空间纯计算单测：一致性比对阈值边界（含等号）、有效条目过滤与
 * 全员回退、条间离散度、个人 z 映射与统计量可用性判定、5 帧滚动中值剔除。
 */
import { describe, expect, it } from 'vitest'
import {
  CONSISTENCY_F1_REL,
  CONSISTENCY_F2_REL,
  PERSONAL_STATS_VERSION,
  STABILITY_FLOOR,
  anchorDispersion,
  checkAgainstMedian,
  effectiveTakes,
  isPersonalStatsUsable,
  mapToPersonalZ,
  rollingMedianFilter,
  type AnchorTakeMeasurement,
  type FourFormantAnchorStats,
  type PersonalVowelStats,
  type TimedFormantSample,
} from '../personalSpace'

/** 构造单条锚点录音取值（f3/f4/nFrames/voicedSec 取代表值） */
function take(f1: number, f2: number, stability = 0.9): AnchorTakeMeasurement {
  return { f1, f2, f3: 2500, f4: 3400, nFrames: 40, voicedSec: 2, stability }
}

/** 构造可用形态的统计量（anchors 不参与可用性判定） */
function makeStats(global: FourFormantAnchorStats, version = PERSONAL_STATS_VERSION): PersonalVowelStats {
  return {
    version,
    anchors: {} as PersonalVowelStats['anchors'],
    global,
    calibratedAt: '2026-12-07T00:00:00.000Z',
  }
}

describe('checkAgainstMedian（阈值边界）', () => {
  const adopted = [take(600, 1200), take(620, 1180)]

  it('F1/F2 都在阈值内判定通过，返回已采纳中位数与相对差', () => {
    const check = checkAgainstMedian(adopted, take(640, 1250))
    expect(check.medianF1).toBe(610)
    expect(check.medianF2).toBe(1190)
    expect(check.pass).toBe(true)
  })

  it('F1 相对差超过阈值判不通过', () => {
    // 200/800 = 0.25 > 0.22
    const check = checkAgainstMedian(adopted, take(800, 1190))
    expect(check.f1Diff).toBeGreaterThan(CONSISTENCY_F1_REL)
    expect(check.pass).toBe(false)
  })

  it('F2 相对差恰在阈值（含等号）通过，越过即不通过', () => {
    // (1500−1200)/1500 = 0.2，与 CONSISTENCY_F2_REL 相等 → 含等号通过
    const passCheck = checkAgainstMedian([take(600, 1200)], take(600, 1500))
    expect(passCheck.f2Diff).toBeLessThanOrEqual(CONSISTENCY_F2_REL)
    expect(passCheck.pass).toBe(true)
    // (1501−1200)/1501 > 0.2
    const failCheck = checkAgainstMedian([take(600, 1200)], take(600, 1501))
    expect(failCheck.f2Diff).toBeGreaterThan(CONSISTENCY_F2_REL)
    expect(failCheck.pass).toBe(false)
  })

  it('比对基准只取有效条目（稳定分过滤后）的中位数', () => {
    const withUnstable = [take(300, 700, STABILITY_FLOOR - 0.01), take(600, 1200), take(620, 1180)]
    const check = checkAgainstMedian(withUnstable, take(610, 1195))
    expect(check.medianF1).toBe(610)
    expect(check.medianF2).toBe(1190)
    expect(check.pass).toBe(true)
  })
})

describe('effectiveTakes（稳定分过滤与回退）', () => {
  it('过滤低于 STABILITY_FLOOR 的条目', () => {
    const takes = [take(500, 900, 0.2), take(600, 1200, 0.55), take(610, 1210, 0.8)]
    const effective = effectiveTakes(takes)
    expect(effective).toHaveLength(2)
    expect(effective.map((t) => t.stability)).toEqual([0.55, 0.8])
  })

  it('没有条目达到下限时回退用全部', () => {
    const takes = [take(500, 900, 0.1), take(520, 930, STABILITY_FLOOR - 0.01)]
    const effective = effectiveTakes(takes)
    expect(effective).toHaveLength(2)
    expect(effective).not.toBe(takes)
  })

  it('稳定分恰在下限的条目有效（含等号）', () => {
    const effective = effectiveTakes([take(600, 1200, STABILITY_FLOOR)])
    expect(effective).toHaveLength(1)
  })
})

describe('anchorDispersion（条间离散度）', () => {
  it('两条有效条目：相对差 p50 与 max 相同', () => {
    const dispersion = anchorDispersion([take(600, 1200), take(660, 1200)])
    expect(dispersion.nEffective).toBe(2)
    expect(dispersion.f1P50).toBeCloseTo(60 / 660, 12)
    expect(dispersion.f1Max).toBeCloseTo(60 / 660, 12)
    expect(dispersion.f2P50).toBe(0)
    expect(dispersion.f2Max).toBe(0)
  })

  it('多条条目 p50 与 max 分离，低稳定分条目不参与', () => {
    const takes = [take(300, 700, 0.1), take(600, 1200), take(660, 1200), take(750, 1320)]
    const dispersion = anchorDispersion(takes)
    expect(dispersion.nEffective).toBe(3)
    expect(dispersion.f1Max).toBeGreaterThanOrEqual(dispersion.f1P50)
    expect(dispersion.f2Max).toBeGreaterThanOrEqual(dispersion.f2P50)
    expect(dispersion.f1Max).toBeGreaterThan(0)
  })

  it('条目不足两条时各项为 0', () => {
    const dispersion = anchorDispersion([take(600, 1200)])
    expect(dispersion).toEqual({ nEffective: 1, f1P50: 0, f1Max: 0, f2P50: 0, f2Max: 0 })
  })
})

describe('mapToPersonalZ 与统计量可用性', () => {
  const GLOBAL: FourFormantAnchorStats = {
    mean1: 500, std1: 100,
    mean2: 1400, std2: 400,
    mean3: 2500, std3: 200,
    mean4: 3400, std4: 250,
  }

  it('z = ((F2−μ2)/σ2, (F1−μ1)/σ1)', () => {
    const z = mapToPersonalZ(makeStats(GLOBAL), 600, 1200)
    expect(z).not.toBeNull()
    expect(z![0]).toBeCloseTo(-0.5, 12)
    expect(z![1]).toBeCloseTo(1, 12)
  })

  it('版本不符、标准差非正、统计量缺失均返回 null', () => {
    expect(mapToPersonalZ(null, 600, 1200)).toBeNull()
    expect(mapToPersonalZ(makeStats(GLOBAL, PERSONAL_STATS_VERSION + 1), 600, 1200)).toBeNull()
    const degenerate = makeStats({ ...GLOBAL, std2: 0 })
    expect(isPersonalStatsUsable(degenerate)).toBe(false)
    expect(mapToPersonalZ(degenerate, 600, 1200)).toBeNull()
  })

  it('isPersonalStatsUsable：合法统计量通过', () => {
    expect(isPersonalStatsUsable(makeStats(GLOBAL))).toBe(true)
  })
})

describe('rollingMedianFilter（5 帧滚动中值剔除）', () => {
  it('偏离滚动中值超过 20% 的帧被剔除，其余保序', () => {
    const frames: TimedFormantSample[] = Array.from({ length: 7 }, (_, i) => ({
      t: i * 0.02,
      f1: i === 3 ? 900 : 600,
      f2: 1200,
    }))
    const kept = rollingMedianFilter(frames)
    expect(kept).toHaveLength(6)
    expect(kept.map((f) => f.t)).toEqual([0, 0.02, 0.04, 0.08, 0.1, 0.12])
    expect(kept.every((f) => f.f1 === 600)).toBe(true)
  })

  it('平稳序列全部保留', () => {
    const frames: TimedFormantSample[] = Array.from({ length: 10 }, (_, i) => ({
      t: i * 0.02,
      f1: 600 + (i % 2) * 4,
      f2: 1200 - (i % 3) * 3,
    }))
    expect(rollingMedianFilter(frames)).toHaveLength(10)
  })
})
