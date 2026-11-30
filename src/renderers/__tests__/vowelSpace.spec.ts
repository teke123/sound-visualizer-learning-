/**
 * 声学元音空间纯计算模块单测：
 *  - 参考点与任务 02 烘焙数据（public/articulation/mandarin-vtl-jd2.json）逐点反漂移；
 *  - 坐标映射倒置轴（F2 反向、F1 反向）与对数/线性双刻度；
 *  - 刻度生成与查询函数。
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  DEFAULT_VOWEL_VIEW,
  MANDARIN_VOWEL_REFS,
  f1ToFraction,
  f2ToFraction,
  fractionToCanvas,
  isInView,
  linearTicks,
  logTicks,
  vowelRefOfFinal,
} from '../vowelSpace'

/** 任务 02 烘焙的静态几何数据（参考点数值的唯一权威来源） */
const BAKED_JSON_PATH = join(process.cwd(), 'public', 'articulation', 'mandarin-vtl-jd2.json')

/** ü 在烘焙索引中用工厂拼写键 v（索引元数据已注明映射） */
function bakedPoseKey(finalKey: string): string {
  return `final:${finalKey === 'ü' ? 'v' : finalKey}:1`
}

describe('参考点与烘焙数据一致（反漂移校验）', () => {
  const baked = JSON.parse(readFileSync(BAKED_JSON_PATH, 'utf8')) as {
    poses: Record<string, { formants_hz: number[] } | undefined>
  }

  it('每个参考点的 F1/F2 等于对应稳态帧 formants_hz 的前两列（四舍五入）', () => {
    expect(MANDARIN_VOWEL_REFS.length).toBeGreaterThanOrEqual(7)
    for (const ref of MANDARIN_VOWEL_REFS) {
      const pose = baked.poses[bakedPoseKey(ref.finalKey)]
      expect(pose, `烘焙数据缺少稳态帧 ${bakedPoseKey(ref.finalKey)}`).toBeDefined()
      expect(Math.round(pose!.formants_hz[0]!)).toBe(ref.f1Hz)
      expect(Math.round(pose!.formants_hz[1]!)).toBe(ref.f2Hz)
    }
  })

  it('全部参考点落在默认视野内（视野必须覆盖参考系）', () => {
    for (const ref of MANDARIN_VOWEL_REFS) {
      expect(isInView(ref, DEFAULT_VOWEL_VIEW), `${ref.label} 超出默认视野`).toBe(true)
    }
  })

  it('参考键与韵母表键一致（phonology.final 可直接命中）', () => {
    for (const key of MANDARIN_VOWEL_REFS.map((r) => r.finalKey)) {
      expect(vowelRefOfFinal(key)?.finalKey).toBe(key)
    }
  })
})

describe('vowelRefOfFinal（目标韵母 → 参考点）', () => {
  it('单元音键命中参考点，复合韵母与空值返回 null', () => {
    expect(vowelRefOfFinal('a')?.ipa).toBe('ä')
    expect(vowelRefOfFinal('er')?.ipa).toBe('ɚ')
    expect(vowelRefOfFinal('ai')).toBeNull()
    expect(vowelRefOfFinal('-i')).toBeNull()
    expect(vowelRefOfFinal('')).toBeNull()
    expect(vowelRefOfFinal(null)).toBeNull()
    expect(vowelRefOfFinal(undefined)).toBeNull()
  })
})

describe('坐标映射倒置轴（语音学口径）', () => {
  it('F2 反向：F2 最小 → 1（右缘/后元音），F2 最大 → 0（左缘/前元音），单调递减', () => {
    expect(f2ToFraction(DEFAULT_VOWEL_VIEW.f2Min, DEFAULT_VOWEL_VIEW, 'linear')).toBe(1)
    expect(f2ToFraction(DEFAULT_VOWEL_VIEW.f2Max, DEFAULT_VOWEL_VIEW, 'linear')).toBe(0)
    let prev = Number.POSITIVE_INFINITY
    for (let f2 = DEFAULT_VOWEL_VIEW.f2Min; f2 <= DEFAULT_VOWEL_VIEW.f2Max; f2 += 50) {
      const fraction = f2ToFraction(f2, DEFAULT_VOWEL_VIEW, 'linear')
      expect(fraction).toBeLessThan(prev)
      prev = fraction
    }
  })

  it('F1 反向：F1 最小 → 0（上缘/闭元音），F1 最大 → 1（下缘/开元音），单调递增', () => {
    expect(f1ToFraction(DEFAULT_VOWEL_VIEW.f1Min, DEFAULT_VOWEL_VIEW, 'linear')).toBe(0)
    expect(f1ToFraction(DEFAULT_VOWEL_VIEW.f1Max, DEFAULT_VOWEL_VIEW, 'linear')).toBe(1)
    let prev = Number.NEGATIVE_INFINITY
    for (let f1 = DEFAULT_VOWEL_VIEW.f1Min; f1 <= DEFAULT_VOWEL_VIEW.f1Max; f1 += 50) {
      const fraction = f1ToFraction(f1, DEFAULT_VOWEL_VIEW, 'linear')
      expect(fraction).toBeGreaterThan(prev)
      prev = fraction
    }
  })
})

describe('对数刻度映射', () => {
  it('F1 对数：端点 0/1，几何中点落在 0.5，单调递增', () => {
    const { f1Min, f1Max } = DEFAULT_VOWEL_VIEW
    expect(f1ToFraction(f1Min, DEFAULT_VOWEL_VIEW, 'log')).toBe(0)
    expect(f1ToFraction(f1Max, DEFAULT_VOWEL_VIEW, 'log')).toBeCloseTo(1, 12)
    const geoMid = Math.sqrt(f1Min * f1Max)
    expect(f1ToFraction(geoMid, DEFAULT_VOWEL_VIEW, 'log')).toBeCloseTo(0.5, 10)
    expect(f1ToFraction(geoMid, DEFAULT_VOWEL_VIEW, 'log')).toBeGreaterThan(
      f1ToFraction(f1Min, DEFAULT_VOWEL_VIEW, 'log'),
    )
    expect(f1ToFraction(geoMid, DEFAULT_VOWEL_VIEW, 'log')).toBeLessThan(
      f1ToFraction(f1Max, DEFAULT_VOWEL_VIEW, 'log'),
    )
  })

  it('F2 对数：方向仍反转，几何中点落在 0.5', () => {
    const { f2Min, f2Max } = DEFAULT_VOWEL_VIEW
    expect(f2ToFraction(f2Min, DEFAULT_VOWEL_VIEW, 'log')).toBeCloseTo(1, 12)
    expect(f2ToFraction(f2Max, DEFAULT_VOWEL_VIEW, 'log')).toBe(0)
    const geoMid = Math.sqrt(f2Min * f2Max)
    expect(f2ToFraction(geoMid, DEFAULT_VOWEL_VIEW, 'log')).toBeCloseTo(0.5, 10)
  })

  it('对数与线性在端点重合、内部不同（刻度确实生效）', () => {
    const f1Mid = (DEFAULT_VOWEL_VIEW.f1Min + DEFAULT_VOWEL_VIEW.f1Max) / 2
    const linear = f1ToFraction(f1Mid, DEFAULT_VOWEL_VIEW, 'linear')
    const log = f1ToFraction(f1Mid, DEFAULT_VOWEL_VIEW, 'log')
    expect(linear).not.toBeCloseTo(log, 3)
    expect(linear).toBeCloseTo(0.5, 12)
  })
})

describe('刻度生成', () => {
  it('linearTicks：step 整数倍、升序、落在区间内', () => {
    expect(linearTicks(200, 800, 200)).toEqual([200, 400, 600, 800])
    expect(linearTicks(150, 1150, 200)).toEqual([200, 400, 600, 800, 1000])
    expect(linearTicks(210, 220, 100)).toEqual([])
  })

  it('logTicks：每十进量级取 1/2/5 尾数，升序且落在区间内', () => {
    expect(logTicks(200, 800)).toEqual([200, 500])
    expect(logTicks(500, 2500)).toEqual([500, 1000, 2000])
    expect(logTicks(100, 1000)).toEqual([100, 200, 500, 1000])
    for (const tick of logTicks(DEFAULT_VOWEL_VIEW.f2Min, DEFAULT_VOWEL_VIEW.f2Max)) {
      expect(tick).toBeGreaterThanOrEqual(DEFAULT_VOWEL_VIEW.f2Min)
      expect(tick).toBeLessThanOrEqual(DEFAULT_VOWEL_VIEW.f2Max)
    }
  })
})

describe('fractionToCanvas（分数 → 画布坐标）', () => {
  it('按绘图区原点与宽高线性换算', () => {
    const plot = { left: 40, top: 26, width: 200, height: 100 }
    expect(fractionToCanvas(0, 0, plot)).toEqual({ x: 40, y: 26 })
    expect(fractionToCanvas(1, 1, plot)).toEqual({ x: 240, y: 126 })
    expect(fractionToCanvas(0.25, 0.5, plot)).toEqual({ x: 90, y: 76 })
  })
})
