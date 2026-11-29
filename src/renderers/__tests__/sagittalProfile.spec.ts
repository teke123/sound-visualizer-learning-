import { describe, expect, it } from 'vitest'
import {
  ARTICULATION_PRESETS,
  buildSagittalContours,
  NEUTRAL_ARTICULATION,
  resolveArticulation,
  sagittalPath,
  TONGUE_DORSAL_POINTS,
  VIEW_REGION,
  type SagittalArticulation,
  type SagittalOrganName,
  type SagittalPoint,
} from '../sagittalProfile'

const ORGAN_NAMES: SagittalOrganName[] = [
  'pharynxWall',
  'nasalCavity',
  'hardPalate',
  'faceUpper',
  'velum',
  'upperTeeth',
  'lowerTeeth',
  'upperLip',
  'lowerLip',
  'jawFront',
  'mouthFloor',
  'tongue',
  'epiglottis',
  'larynxFront',
  'vocalFolds',
]

/** 遍历全部轮廓点 */
function eachPoint(
  profile: ReturnType<typeof buildSagittalContours>,
  visit: (point: SagittalPoint) => void,
): void {
  for (const name of ORGAN_NAMES) {
    for (const point of profile.contours[name].points) visit(point)
  }
}

/** 单参数扫描：其余参数固定 0.5，被扫描参数取 steps+1 个等距值 */
function sweep(
  key: keyof SagittalArticulation,
  steps: number,
  build: (value: number) => SagittalArticulation,
): ReturnType<typeof buildSagittalContours>[] {
  const profiles: ReturnType<typeof buildSagittalContours>[] = []
  for (let i = 0; i <= steps; i += 1) {
    profiles.push(buildSagittalContours(build(i / steps)))
  }
  expect(profiles[0]).toBeDefined()
  return profiles
}

/** 相邻两帧轮廓的最大点位移（同器官同序号逐点比较） */
function maxDisplacement(a: ReturnType<typeof buildSagittalContours>, b: ReturnType<typeof buildSagittalContours>): number {
  let max = 0
  for (const name of ORGAN_NAMES) {
    const pa = a.contours[name].points
    const pb = b.contours[name].points
    expect(pa.length).toBe(pb.length)
    for (let i = 0; i < pa.length; i += 1) {
      const d = Math.hypot(pa[i]!.x - pb[i]!.x, pa[i]!.y - pb[i]!.y)
      max = Math.max(max, d)
    }
  }
  return max
}

describe('resolveArticulation 参数解析', () => {
  it('缺省字段补中性基线值', () => {
    const resolved = resolveArticulation({})
    expect(resolved).toEqual(NEUTRAL_ARTICULATION)
  })

  it('越界参数截断到 [0, 1]', () => {
    const resolved = resolveArticulation({ jawOpen: -3, tongueHeight: 2, voicing: 0.4 })
    expect(resolved.jawOpen).toBe(0)
    expect(resolved.tongueHeight).toBe(1)
    expect(resolved.voicing).toBe(0.4)
  })
})

describe('buildSagittalContours 轮廓基本性质', () => {
  it('包含全部器官轮廓，闭合区域至少 3 点', () => {
    const profile = buildSagittalContours({})
    for (const name of ORGAN_NAMES) {
      const contour = profile.contours[name]
      expect(contour.points.length, name).toBeGreaterThan(0)
      if (contour.closed) expect(contour.points.length, name).toBeGreaterThanOrEqual(3)
    }
  })

  it('全部坐标有限且落在模型外接区域内', () => {
    const cases: SagittalArticulation[] = [
      resolveArticulation({}),
      resolveArticulation(Object.fromEntries(Object.keys(NEUTRAL_ARTICULATION).map((k) => [k, 0]))),
      resolveArticulation(Object.fromEntries(Object.keys(NEUTRAL_ARTICULATION).map((k) => [k, 1]))),
    ]
    for (const params of cases) {
      const profile = buildSagittalContours(params)
      eachPoint(profile, (p) => {
        expect(Number.isFinite(p.x)).toBe(true)
        expect(Number.isFinite(p.y)).toBe(true)
        expect(p.x).toBeGreaterThanOrEqual(VIEW_REGION.minX)
        expect(p.x).toBeLessThanOrEqual(VIEW_REGION.maxX)
        expect(p.y).toBeGreaterThanOrEqual(VIEW_REGION.minY)
        expect(p.y).toBeLessThanOrEqual(VIEW_REGION.maxY)
      })
    }
  })

  it('参数边界组合（全 0 / 全 1）下各器官点数不变', () => {
    const base = buildSagittalContours({})
    const allZero = buildSagittalContours(resolveArticulation(Object.fromEntries(Object.keys(NEUTRAL_ARTICULATION).map((k) => [k, 0]))))
    const allOne = buildSagittalContours(resolveArticulation(Object.fromEntries(Object.keys(NEUTRAL_ARTICULATION).map((k) => [k, 1]))))
    for (const name of ORGAN_NAMES) {
      expect(allZero.contours[name].points.length, name).toBe(base.contours[name].points.length)
      expect(allOne.contours[name].points.length, name).toBe(base.contours[name].points.length)
    }
  })

  it('舌背采样点数恒为 TONGUE_DORSAL_POINTS 加腹面回程点', () => {
    const profile = buildSagittalContours({ tongueHeight: 0.9, tongueFrontness: 0.1 })
    expect(profile.contours.tongue.points.length).toBeGreaterThan(TONGUE_DORSAL_POINTS)
  })

  it('高元音舌背不穿透硬腭，低元音不陷入口底', () => {
    for (const tongueHeight of [0, 0.5, 1]) {
      const profile = buildSagittalContours({ tongueHeight, tongueFrontness: 0.9 })
      const dorsal = profile.contours.tongue.points.slice(0, TONGUE_DORSAL_POINTS)
      for (const point of dorsal) {
        if (point.x >= 0.4 && point.x <= 7.1) {
          expect(point.y, `x=${point.x}`).toBeLessThan(1.5)
        }
        expect(point.y).toBeGreaterThan(-4.6)
      }
    }
  })
})

describe('参数单调性', () => {
  it('下颌开度越大，下唇唇缘越低', () => {
    const ys = sweep('jawOpen', 6, (v) => ({ jawOpen: v, lipClosure: 0 })).map(
      (p) => p.contours.lowerLip.points[p.contours.lowerLip.points.length - 1]!.y,
    )
    for (let i = 1; i < ys.length; i += 1) {
      expect(ys[i]!).toBeLessThan(ys[i - 1]!)
    }
  })

  it('舌位越高，舌背隆起顶点越高（前/后元音位置均成立）', () => {
    for (const tongueFrontness of [0.1, 0.5, 0.9]) {
      const ys = sweep('tongueHeight', 6, (v) => ({ tongueHeight: v, tongueFrontness })).map(
        (p) => p.landmarks.tongueHump.y,
      )
      for (let i = 1; i < ys.length; i += 1) {
        expect(ys[i]!).toBeGreaterThan(ys[i - 1]!)
      }
    }
  })

  it('软腭越下降，软腭尖端越低', () => {
    const ys = sweep('velumLowering', 6, (v) => ({ velumLowering: v })).map(
      (p) => p.landmarks.velumTip.y,
    )
    for (let i = 1; i < ys.length; i += 1) {
      expect(ys[i]!).toBeLessThan(ys[i - 1]!)
    }
  })

  it('圆唇度越大，唇缘越前突（x 越大）', () => {
    const xs = sweep('lipRoundness', 6, (v) => ({ lipRoundness: v, lipClosure: 1 })).map(
      (p) => p.landmarks.lipEdge.x,
    )
    for (let i = 1; i < xs.length; i += 1) {
      expect(xs[i]!).toBeGreaterThan(xs[i - 1]!)
    }
  })

  it('发声程度越大，声门开口越小', () => {
    const apertures = sweep('voicing', 6, (v) => ({ voicing: v })).map(
      (p) => p.landmarks.glottisAperture,
    )
    for (let i = 1; i < apertures.length; i += 1) {
      expect(apertures[i]!).toBeLessThan(apertures[i - 1]!)
    }
  })
})

describe('参数连续性（平滑性）', () => {
  it('单参数小步长推进时轮廓点位移有界（无跳变）', () => {
    const steps = 8
    for (const key of Object.keys(NEUTRAL_ARTICULATION) as Array<keyof SagittalArticulation>) {
      const profiles = sweep(key, steps, (v) => ({ [key]: v }) as SagittalArticulation)
      for (let i = 1; i < profiles.length; i += 1) {
        const max = maxDisplacement(profiles[i - 1]!, profiles[i]!)
        expect(max, `${key} 第 ${i - 1}→${i} 步`).toBeLessThan(0.9)
      }
    }
  })

  it('预设构型全部有效（参数在界内、坐标在区域内）', () => {
    for (const [key, preset] of Object.entries(ARTICULATION_PRESETS)) {
      const profile = buildSagittalContours(preset.params)
      eachPoint(profile, (p) => {
        expect(p.x, `${key}`).toBeGreaterThanOrEqual(VIEW_REGION.minX)
        expect(p.x, `${key}`).toBeLessThanOrEqual(VIEW_REGION.maxX)
        expect(p.y, `${key}`).toBeGreaterThanOrEqual(VIEW_REGION.minY)
        expect(p.y, `${key}`).toBeLessThanOrEqual(VIEW_REGION.maxY)
      })
    }
  })
})

describe('sagittalPath SVG 路径生成', () => {
  it('开放折线以 M 开头、L 收尾，数值有限', () => {
    const d = sagittalPath([{ x: 1.234, y: 2.345 }, { x: 3, y: 4 }, { x: 5.678, y: 6.789 }], false)
    expect(d.startsWith('M1.23 2.35')).toBe(true)
    expect(d.endsWith('L5.68 6.79')).toBe(true)
    expect(d).toContain('Q')
  })

  it('闭合多边形以 Z 收尾', () => {
    const d = sagittalPath([{ x: 0, y: 0 }, { x: 2, y: 0 }, { x: 2, y: 2 }], true)
    expect(d.endsWith('Z')).toBe(true)
    expect(d).toContain('Q')
  })

  it('空点列返回空字符串', () => {
    expect(sagittalPath([], true)).toBe('')
  })
})
