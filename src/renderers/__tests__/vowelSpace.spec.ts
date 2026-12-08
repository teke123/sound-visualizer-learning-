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
  ELLIPSE_COVERAGE,
  MANDARIN_VOWEL_REFS,
  ellipsePoints,
  f1ToFraction,
  f2ToFraction,
  fractionToCanvas,
  isInView,
  linearTicks,
  logTicks,
  viewFor,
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

describe('ellipsePoints（协方差置信椭圆顶点）', () => {
  /** χ²(coverage, df=2) 分位数开方：自由度 2 卡方即指数分布，闭式 −2·ln(1−p) */
  const radiusAt = (coverage: number) => Math.sqrt(-2 * Math.log(1 - coverage))

  it('单位协方差：100 个顶点全部落在缩放半径圆上，首尾不闭合', () => {
    const points = ellipsePoints(0, 0, [[1, 0], [0, 1]])
    expect(points).toHaveLength(100)
    for (const [x, y] of points) {
      expect(Math.hypot(x, y)).toBeCloseTo(radiusAt(ELLIPSE_COVERAGE), 9)
    }
    expect(points[0]).not.toEqual(points[points.length - 1])
  })

  it('轴对齐协方差：半轴 = sqrt(方差) × 缩放半径，中心平移正确', () => {
    const radius = radiusAt(ELLIPSE_COVERAGE)
    const points = ellipsePoints(10, 20, [[4, 0], [0, 1]])
    const xs = points.map(([x]) => x - 10)
    const ys = points.map(([, y]) => y - 20)
    expect(Math.max(...xs.map(Math.abs))).toBeCloseTo(2 * radius, 9)
    expect(Math.max(...ys.map(Math.abs))).toBeCloseTo(radius, 9)
    expect(Math.min(...xs.map(Math.abs))).toBeCloseTo(0, 9)
  })

  it('旋转协方差 [[2,1],[1,2]]：主轴沿 (1,1)/√2 方向，长短半轴比 √3', () => {
    const radius = radiusAt(ELLIPSE_COVERAGE)
    const points = ellipsePoints(0, 0, [[2, 1], [1, 2]])
    const main = points.map(([x, y]) => Math.abs((x + y) / Math.SQRT2))
    const minor = points.map(([x, y]) => Math.abs((x - y) / Math.SQRT2))
    expect(Math.max(...main)).toBeCloseTo(radius * Math.sqrt(3), 9)
    expect(Math.max(...minor)).toBeCloseTo(radius, 9)
  })

  it('覆盖率扩大椭圆：0.9 与 0.67 的半径比为 sqrt(ln0.1 / ln0.33)', () => {
    const points67 = ellipsePoints(0, 0, [[1, 0], [0, 1]], 0.67)
    const points90 = ellipsePoints(0, 0, [[1, 0], [0, 1]], 0.9)
    const maxAbs = (pts: Array<[number, number]>) => Math.max(...pts.map(([x, y]) => Math.hypot(x, y)))
    expect(maxAbs(points90) / maxAbs(points67)).toBeCloseTo(
      Math.sqrt(Math.log(0.1) / Math.log(0.33)),
      9,
    )
  })

  it('退化协方差（全零）退为中心点列，不抛异常', () => {
    const points = ellipsePoints(5, 6, [[0, 0], [0, 0]])
    expect(points).toHaveLength(100)
    for (const [x, y] of points) {
      expect(x).toBeCloseTo(5, 12)
      expect(y).toBeCloseTo(6, 12)
    }
  })
})

describe('viewFor（数据叠加视野）', () => {
  it('无数据点回落 DEFAULT_VOWEL_VIEW', () => {
    expect(viewFor([])).toEqual(DEFAULT_VOWEL_VIEW)
  })

  it('数据在基础视野内：并集即基础视野，四周外扩 10%', () => {
    const view = viewFor([{ f1Hz: 609, f2Hz: 1195 }])
    expect(view.f1Min).toBeCloseTo(140, 9)
    expect(view.f1Max).toBeCloseTo(860, 9)
    expect(view.f2Min).toBeCloseTo(300, 9)
    expect(view.f2Max).toBeCloseTo(2700, 9)
  })

  it('数据越界：包围盒并入数据点后外扩，数据点全部可见', () => {
    const outside = { f1Hz: 1200, f2Hz: 400 }
    const view = viewFor([outside])
    // F1 并集 200–1200（跨度 1000）→ 100–1300；F2 并集 400–2500（跨度 2100）→ 190–2710
    expect(view.f1Min).toBeCloseTo(100, 9)
    expect(view.f1Max).toBeCloseTo(1300, 9)
    expect(view.f2Min).toBeCloseTo(190, 9)
    expect(view.f2Max).toBeCloseTo(2710, 9)
    expect(isInView(outside, view)).toBe(true)
    expect(isInView({ f1Hz: 305, f2Hz: 2250 }, view)).toBe(true)
  })

  it('base 参数可换：以自定义基础视野为并集下界', () => {
    const base = { f1Min: 300, f1Max: 500, f2Min: 800, f2Max: 1200 }
    expect(viewFor([], base)).toEqual(base)
    const view = viewFor([{ f1Hz: 400, f2Hz: 1000 }], base)
    // F1 并集 300–500（跨度 200）→ ±20；F2 并集 800–1200（跨度 400）→ ±40
    expect(view.f1Min).toBeCloseTo(280, 9)
    expect(view.f1Max).toBeCloseTo(520, 9)
    expect(view.f2Min).toBeCloseTo(760, 9)
    expect(view.f2Max).toBeCloseTo(1240, 9)
  })
})
