/**
 * vowelSpaceStats 纯计算测试：基础统计（均值/协方差/凸包/面积）、视野与刻度、
 * 标签防碰撞、锚点口径 Lobanov 模型（模板均值 + 67% 椭圆顶点数）与 z 映射。
 */
import { describe, expect, it } from 'vitest'
import {
  ANCHOR_VOWEL_KEYS,
  TEMPLATE_VOWEL_KEYS,
  computeAnchorLobanovModel,
  convexHull,
  fittedView,
  makeAnchorZMapper,
  meanCov2,
  meanStd,
  niceTicks,
  polygonArea,
  relaxLabels,
  tickLabel,
  type Point2,
} from '../vowelSpaceStats'
import type { SpeakersFile } from '@/data/corpus'

describe('基础统计', () => {
  it('meanStd：均值与总体标准差（自由度 n）', () => {
    const { mean, std } = meanStd([2, 4, 4, 4, 5, 5, 7, 9])
    expect(mean).toBe(5)
    expect(std).toBeCloseTo(2, 10)
  })

  it('meanCov2：均值与对称协方差矩阵（x 维在前）', () => {
    const { mean, cov } = meanCov2([[0, 0], [2, 1], [4, 5]] as Point2[])
    expect(mean).toEqual([2, 2])
    // varX = ((-2)² + 0² + 2²)/3 = 8/3；covXY = (-2·-2 + 0·-1 + 2·3)/3 = 10/3
    // varY = ((-2)² + (-1)² + 3²)/3 = 14/3
    expect(cov[0][0]).toBeCloseTo(8 / 3, 12)
    expect(cov[0][1]).toBeCloseTo(10 / 3, 12)
    expect(cov[1][0]).toBeCloseTo(10 / 3, 12)
    expect(cov[1][1]).toBeCloseTo(14 / 3, 12)
  })

  it('convexHull：正方形含内部点时凸包为 4 个外顶点', () => {
    const hull = convexHull([[0, 0], [2, 0], [2, 2], [0, 2], [1, 1]] as Point2[])
    expect(hull).toHaveLength(4)
    const keys = hull.map((p) => `${p[0]},${p[1]}`).sort()
    expect(keys).toEqual(['0,0', '0,2', '2,0', '2,2'])
  })

  it('convexHull：退化输入（空 / 单点 / 两点）原样返回，共线点被移除', () => {
    expect(convexHull([])).toEqual([])
    expect(convexHull([[1, 1]])).toEqual([[1, 1]])
    expect(convexHull([[0, 0], [1, 1]])).toEqual([[0, 0], [1, 1]])
    expect(convexHull([[0, 0], [1, 1], [2, 2]] as Point2[])).toEqual([[0, 0], [2, 2]])
  })

  it('polygonArea：鞋带公式取绝对值（矩形与方向反转）', () => {
    const rect = [[0, 0], [4, 0], [4, 2], [0, 2]] as Point2[]
    expect(polygonArea(rect)).toBe(8)
    expect(polygonArea([...rect].reverse() as Point2[])).toBe(8)
    expect(polygonArea([[0, 0], [1, 1]] as Point2[])).toBe(0)
  })
})

describe('视野与刻度', () => {
  it('fittedView：空数据回落 ±3，有数据时包围盒外扩 10%', () => {
    expect(fittedView([])).toEqual({ f1Min: -3, f1Max: 3, f2Min: -3, f2Max: 3 })
    const view = fittedView([{ x: 0, y: 0 }, { x: 2, y: -4 }])
    // x ∈ [0, 2]（横轴 F2 z）外扩 0.2；y ∈ [-4, 0]（纵轴 F1 z）外扩 0.4
    expect(view.f2Min).toBeCloseTo(-0.2, 10)
    expect(view.f2Max).toBeCloseTo(2.2, 10)
    expect(view.f1Min).toBeCloseTo(-4.4, 10)
    expect(view.f1Max).toBeCloseTo(0.4, 10)
  })

  it('niceTicks：步长取 1/2/2.5/5 × 10^k，覆盖视野', () => {
    expect(niceTicks(-2.4, 2.4, 5)).toEqual([-2, -1, 0, 1, 2])
    const ticks = niceTicks(0.3, 0.9, 5)
    expect(ticks[0]).toBeGreaterThanOrEqual(0.3)
    expect(ticks.at(-1)).toBeLessThanOrEqual(0.9)
    expect(niceTicks(1, 1)).toEqual([1])
  })

  it('tickLabel：归一化空间保留 1 位小数，Hz 取整', () => {
    expect(tickLabel(1.23, 'normalized')).toBe('1.2')
    expect(tickLabel(12.34, 'normalized')).toBe('12')
    expect(tickLabel(-0.07, 'normalized')).toBe('-0.1')
    expect(tickLabel(606.2, 'hz')).toBe('606')
  })
})

describe('标签防碰撞', () => {
  it('relaxLabels：重叠标签沿重叠较浅的方向被明显推开，且被约束在边界内', () => {
    const boxes = [
      { cx: 100, cy: 100, lx: 100, ly: 100, halfW: 20, halfH: 8 },
      { cx: 104, cy: 102, lx: 104, ly: 102, halfW: 20, halfH: 8 },
    ]
    relaxLabels(boxes, { minX: 0, maxX: 400, minY: 0, maxY: 300 })
    const dx = Math.abs(boxes[1]!.lx - boxes[0]!.lx)
    const dy = Math.abs(boxes[1]!.ly - boxes[0]!.ly)
    // x 方向重叠深（41.2 vs 实际 4）、y 方向重叠浅（16.8 vs 实际 2）：
    // 弹性回归的力导向松弛沿 y 推开（近似解除重叠，非完全保证）
    expect(dx).toBe(4)
    expect(dy).toBeGreaterThan(12)
    for (const box of boxes) {
      expect(box.lx).toBeGreaterThanOrEqual(box.halfW)
      expect(box.lx).toBeLessThanOrEqual(400 - box.halfW)
      expect(box.ly).toBeGreaterThanOrEqual(box.halfH)
      expect(box.ly).toBeLessThanOrEqual(300 - box.halfH)
    }
  })

  it('relaxLabels：互不重叠的标签保持原位', () => {
    const boxes = [
      { cx: 50, cy: 100, lx: 50, ly: 100, halfW: 12, halfH: 8 },
      { cx: 200, cy: 200, lx: 200, ly: 200, halfW: 12, halfH: 8 },
    ]
    relaxLabels(boxes, { minX: 0, maxX: 400, minY: 0, maxY: 300 })
    expect(boxes[0]!.lx).toBe(50)
    expect(boxes[1]!.lx).toBe(200)
  })
})

/* ------------------------------ 锚点口径 Lobanov 模型 ------------------------------ */

/**
 * 构造 2 个假说话人：锚点元音（a/i/u/v）各 1 个 token，数值取整便于手算：
 * S1 锚点 (μ1, σ1, μ2, σ2) = (375, √16875, 1550, √367500)
 * S2 锚点 (μ1, σ1, μ2, σ2) = (437.5, √22968.75, 1575, √256875)
 */
function fakeSpeakers(): SpeakersFile {
  const vowel = (f1: number, f2: number) => ({
    tokens: [{ f1, f2, f3: 2500, tone: 1, audio: 'audio/x.wav' }],
    mean: [f1, f2] as [number, number],
    std: [0, 0] as [number, number],
    cov: [[0, 0], [0, 0]] as [[number, number], [number, number]],
  })
  const speaker = (anchorF1: number[], anchorF2: number[], o: [number, number], e: [number, number]) => ({
    id: 'S',
    gender: 'F' as const,
    ceilingHz: 5500,
    vowels: {
      a: vowel(anchorF1[0]!, anchorF2[0]!),
      i: vowel(anchorF1[1]!, anchorF2[1]!),
      u: vowel(anchorF1[2]!, anchorF2[2]!),
      v: vowel(anchorF1[3]!, anchorF2[3]!),
      o: vowel(o[0], o[1]),
      e: vowel(e[0], e[1]),
    },
  })
  return {
    schemaVersion: 1,
    speakers: [
      { ...speaker([600, 300, 300, 300], [1200, 2400, 800, 1800], [500, 950], [550, 1200]), id: 'S1' },
      { ...speaker([700, 350, 350, 350], [1300, 2200, 900, 1900], [520, 1000], [560, 1250]), id: 'S2' },
    ],
  }
}

describe('锚点口径 Lobanov 模型', () => {
  const model = computeAnchorLobanovModel(fakeSpeakers())

  it('说话人锚点统计：μ/σ 与手算一致，说话人 σ 非零', () => {
    expect(model.speakers).toHaveLength(2)
    const s1 = model.speakers[0]!
    expect(s1.mean1).toBeCloseTo(375, 10)
    expect(s1.std1).toBeCloseTo(Math.sqrt(16875), 10)
    expect(s1.mean2).toBeCloseTo(1550, 10)
    expect(s1.std2).toBeCloseTo(Math.sqrt(367500), 10)
    expect(s1.std1).toBeGreaterThan(0)
    expect(s1.std2).toBeGreaterThan(0)
  })

  it('模板点：6 个简单元音（er 不入模板），位置 = 各说话人锚点 z 映射后均值', () => {
    expect(TEMPLATE_VOWEL_KEYS).toHaveLength(6)
    expect(model.templates.map((t) => t.key).sort()).toEqual([...TEMPLATE_VOWEL_KEYS].sort())
    expect(model.templates.every((t) => t.ellipse.length === 100)).toBe(true)

    const s1 = model.speakers[0]!
    const s2 = model.speakers[1]!
    const templateA = model.templates.find((t) => t.key === 'a')!
    // S1/S2 的 a 锚点 z 点（x = (F2−μ2)/σ2，y = (F1−μ1)/σ1）的均值
    const expectedX = ((1200 - s1.mean2) / s1.std2 + (1300 - s2.mean2) / s2.std2) / 2
    const expectedY = ((600 - s1.mean1) / s1.std1 + (700 - s2.mean1) / s2.std1) / 2
    expect(templateA.x).toBeCloseTo(expectedX, 10)
    expect(templateA.y).toBeCloseTo(expectedY, 10)
    expect(templateA.label).toBe('a')
    // 模板 ü（语料键 v）展示名映射
    expect(model.templates.find((t) => t.key === 'v')!.label).toBe('ü')
  })

  it('锚点键与个人标定一致（a/i/u/ü）', () => {
    expect(ANCHOR_VOWEL_KEYS).toEqual(['a', 'i', 'u', 'v'])
  })

  it('z 映射：均值映到原点，+1σ 映到 1', () => {
    const mapper = makeAnchorZMapper({ mean1: 400, std1: 100, mean2: 1500, std2: 500 })
    expect(mapper(400, 1500)).toEqual([0, 0])
    expect(mapper(500, 2000)).toEqual([1, 1])
    // 横轴是 F2 z、纵轴是 F1 z：F1 增大映射到 y 增大（向下开口方向）
    const [xF2z, yF1z] = mapper(400, 2500)
    expect(xF2z).toBe(2)
    expect(yF1z).toBe(0)
  })

  it('σ 退化说话人：σ 钳到 1e-6 下限，不产生 NaN', () => {
    const flat: SpeakersFile = {
      schemaVersion: 1,
      speakers: [{
        id: 'F0', gender: 'F', ceilingHz: 5500,
        vowels: {
          a: { tokens: [{ f1: 600, f2: 1200, f3: 2500, tone: 1, audio: 'x' }], mean: [600, 1200], std: [0, 0], cov: [[0, 0], [0, 0]] },
          i: { tokens: [{ f1: 600, f2: 1200, f3: 2500, tone: 1, audio: 'x' }], mean: [600, 1200], std: [0, 0], cov: [[0, 0], [0, 0]] },
          u: { tokens: [{ f1: 600, f2: 1200, f3: 2500, tone: 1, audio: 'x' }], mean: [600, 1200], std: [0, 0], cov: [[0, 0], [0, 0]] },
          v: { tokens: [{ f1: 600, f2: 1200, f3: 2500, tone: 1, audio: 'x' }], mean: [600, 1200], std: [0, 0], cov: [[0, 0], [0, 0]] },
        },
      }],
    }
    const flatModel = computeAnchorLobanovModel(flat)
    expect(flatModel.speakers[0]!.std1).toBe(1e-6)
    expect(flatModel.templates.every((t) => Number.isFinite(t.x) && Number.isFinite(t.y))).toBe(true)
  })
})
