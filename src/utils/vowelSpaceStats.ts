/**
 * 元音空间展示统计（纯计算模块，无 Vue/DOM/存储依赖）。
 *
 * 统计函数（均值/总体标准差/协方差、凸包、多边形面积、自适应视野与刻度）
 * 移植自原型 references/vowel-space-prototype/app/src/stats.ts，与后端
 * vowel_stats.py 同口径（总体标准差，自由度 n）。
 *
 * 锚点口径 Lobanov 模型移植自原型 src/realtime/anchorLobanov.ts。口径说明
 * （与个人侧 personalSpace.ts 双侧同口径，用户点与参考系可直接比较）：
 * - 每说话人取锚点元音 a/i/u/ü（语料键 v 即 ü）的全部声调 token 现算
 *   (μ1, σ1, μ2, σ2)，把该说话人的元音数据映到锚点 z 空间
 *   z = ((F2−μ2)/σ2, (F1−μ1)/σ1)；
 * - 模板点 = 6 个简单元音（a/o/e/i/u/v）说话人间均值的 z 点（er 为卷舌音
 *   不入模板，复合韵母为动态轨迹不入稳态模板）；
 * - 67% 椭圆 = 模板点的说话人间协方差（椭圆数学复用 renderers/vowelSpace
 *   的 ellipsePoints，与语料页置信椭圆同口径）。
 * 个人标定产出的 vowelSpaceGlobal（四锚点等权 μ/σ）是同一口径的 z 映射，
 * 因此用户实测点可直接落在本模型的参考坐标系里比较。
 */

import { ellipsePoints, linearTicks, type VowelViewRange } from '@/renderers/vowelSpace'
import { VOWEL_DISPLAY, type SpeakersFile, type VowelKey } from '@/data/corpus'

/* ------------------------------ 基础统计 ------------------------------ */

export type Point2 = readonly [number, number]

/** 数列均值与总体标准差 */
export function meanStd(values: ReadonlyArray<number>): { mean: number; std: number } {
  const n = values.length
  const mean = values.reduce((sum, v) => sum + v, 0) / n
  const variance = values.reduce((sum, v) => sum + (v - mean) ** 2, 0) / n
  return { mean, std: Math.sqrt(variance) }
}

/** 二维点的均值与协方差矩阵（[[varX, covXY], [covXY, varY]]，x 维在前） */
export function meanCov2(points: ReadonlyArray<Point2>): { mean: Point2; cov: [[number, number], [number, number]] } {
  const n = points.length
  const mx = points.reduce((s, p) => s + p[0], 0) / n
  const my = points.reduce((s, p) => s + p[1], 0) / n
  let varX = 0
  let varY = 0
  let covXY = 0
  for (const [x, y] of points) {
    varX += (x - mx) ** 2
    varY += (y - my) ** 2
    covXY += (x - mx) * (y - my)
  }
  return {
    mean: [mx, my],
    cov: [
      [varX / n, covXY / n],
      [covXY / n, varY / n],
    ],
  }
}

/** Andrew 单调链凸包（返回逆时针顶点序，首尾不重复；退化输入原样返回） */
export function convexHull(points: ReadonlyArray<Point2>): Point2[] {
  if (points.length <= 2) return [...points]
  const sorted = [...points].sort((a, b) => a[0] - b[0] || a[1] - b[1])
  const cross = (o: Point2, a: Point2, b: Point2): number =>
    (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
  const lower: Point2[] = []
  for (const p of sorted) {
    while (lower.length >= 2 && cross(lower[lower.length - 2]!, lower[lower.length - 1]!, p) <= 0) lower.pop()
    lower.push(p)
  }
  const upper: Point2[] = []
  for (let i = sorted.length - 1; i >= 0; i -= 1) {
    const p = sorted[i]!
    while (upper.length >= 2 && cross(upper[upper.length - 2]!, upper[upper.length - 1]!, p) <= 0) upper.pop()
    upper.push(p)
  }
  lower.pop()
  upper.pop()
  return [...lower, ...upper]
}

/** 鞋带公式多边形面积（顶点任意方向，取绝对值） */
export function polygonArea(points: ReadonlyArray<Point2>): number {
  let area = 0
  for (let i = 0; i < points.length; i += 1) {
    const a = points[i]!
    const b = points[(i + 1) % points.length]!
    area += a[0] * b[1] - b[0] * a[1]
  }
  return Math.abs(area) / 2
}

/** 数据点包围盒四周外扩 10% 的视野（归一化空间用；Hz 空间用 vowelSpace.viewFor 并参考系） */
export function fittedView(points: ReadonlyArray<{ x: number; y: number }>): VowelViewRange {
  if (points.length === 0) return { f1Min: -3, f1Max: 3, f2Min: -3, f2Max: 3 }
  let xMin = Infinity
  let xMax = -Infinity
  let yMin = Infinity
  let yMax = -Infinity
  for (const p of points) {
    xMin = Math.min(xMin, p.x)
    xMax = Math.max(xMax, p.x)
    yMin = Math.min(yMin, p.y)
    yMax = Math.max(yMax, p.y)
  }
  const padX = Math.max((xMax - xMin) * 0.1, 1e-6)
  const padY = Math.max((yMax - yMin) * 0.1, 1e-6)
  return { f1Min: yMin - padY, f1Max: yMax + padY, f2Min: xMin - padX, f2Max: xMax + padX }
}

/**
 * 自适应「好看」刻度：目标约 targetCount 根，步长取 1/2/2.5/5 × 10^k
 * （线性；归一化空间不需要对数刻度）。
 */
export function niceTicks(min: number, max: number, targetCount = 5): number[] {
  const span = max - min
  if (!(span > 0)) return [min]
  const rawStep = span / Math.max(1, targetCount)
  const magnitude = 10 ** Math.floor(Math.log10(rawStep))
  const mantissa = [1, 2, 2.5, 5, 10].find((m) => m * magnitude >= rawStep) ?? 10
  const step = mantissa * magnitude
  const ticks = linearTicks(min, max, step)
  return ticks.length > 0 ? ticks : [min, max]
}

/** 刻度数值的展示格式（归一化空间保留 1 位小数，Hz 取整） */
export function tickLabel(value: number, space: 'hz' | 'normalized'): string {
  if (space === 'hz') return String(Math.round(value))
  const abs = Math.abs(value)
  return abs >= 10 ? String(Math.round(value)) : String(Math.round(value * 10) / 10)
}

/* ------------------------------ 标签防碰撞 ------------------------------ */

export interface LabelBox {
  /** 标签锚定（数据真实）坐标 */
  cx: number
  cy: number
  /** 标签当前（可能已被推开）坐标 */
  lx: number
  ly: number
  halfW: number
  halfH: number
}

/**
 * 力导向标签碰撞解除：成对矩形检测重叠并沿较浅方向推开，同时向真实坐标
 * 弹性回归；迭代若干轮至无重叠（移植自原型 renderers/ptbVowelSpace）。
 */
export function relaxLabels(
  boxes: LabelBox[],
  bounds: { minX: number; maxX: number; minY: number; maxY: number },
  iterations = 8,
): void {
  if (boxes.length === 0) return
  for (let iter = 0; iter < iterations; iter += 1) {
    let anyOverlap = false
    for (let i = 0; i < boxes.length; i += 1) {
      const a = boxes[i]!
      for (let j = i + 1; j < boxes.length; j += 1) {
        const b = boxes[j]!
        const dx = b.lx - a.lx
        const dy = b.ly - a.ly
        const ox = a.halfW + b.halfW + 1.2 - Math.abs(dx)
        const oy = a.halfH + b.halfH + 0.8 - Math.abs(dy)
        if (ox > 0 && oy > 0) {
          anyOverlap = true
          if (ox < oy) {
            const push = ox * 0.52 * (dx >= 0 ? 1 : -1)
            a.lx -= push
            b.lx += push
          } else {
            const push = oy * 0.52 * (dy >= 0 ? 1 : -1)
            a.ly -= push
            b.ly += push
          }
        }
      }
      a.lx += (a.cx - a.lx) * 0.08
      a.ly += (a.cy - a.ly) * 0.08
      a.lx = Math.max(bounds.minX + a.halfW, Math.min(bounds.maxX - a.halfW, a.lx))
      a.ly = Math.max(bounds.minY + a.halfH, Math.min(bounds.maxY - a.halfH, a.ly))
    }
    if (!anyOverlap) break
  }
}

/* ------------------------------ 锚点口径 Lobanov 模型 ------------------------------ */

/** 锚点元音键（与个人标定锚点一致，语料键 v 即 ü） */
export const ANCHOR_VOWEL_KEYS = ['a', 'i', 'u', 'v'] as const

/** 模板元音键集（6 个普通话简单元音） */
export const TEMPLATE_VOWEL_KEYS: readonly VowelKey[] = ['a', 'o', 'e', 'i', 'u', 'v']

/** 单说话人的锚点口径 Lobanov 统计量（Hz 域） */
export interface SpeakerAnchorStats {
  speakerId: string
  mean1: number
  std1: number
  mean2: number
  std2: number
}

/** z 空间元音模板点：说话人间均值 + 67% 置信椭圆顶点列 */
export interface VowelTemplatePoint {
  key: VowelKey
  label: string
  /** 横轴（F2 z 分数） */
  x: number
  /** 纵轴（F1 z 分数） */
  y: number
  /** 说话人间协方差（[[varX, covXY], [covXY, varY]]，x 维在前） */
  cov: [[number, number], [number, number]]
  /** 67% 椭圆离散顶点（首尾不重复，渲染方自行闭合） */
  ellipse: Array<[number, number]>
}

export interface AnchorLobanovModel {
  speakers: SpeakerAnchorStats[]
  templates: VowelTemplatePoint[]
}

/** 单说话人锚点统计量 → 锚点 z 映射函数（横轴 F2 z、纵轴 F1 z） */
export function makeAnchorZMapper(
  stats: { mean1: number; std1: number; mean2: number; std2: number },
): (f1: number, f2: number) => readonly [number, number] {
  return (f1, f2) => [(f2 - stats.mean2) / stats.std2, (f1 - stats.mean1) / stats.std1]
}

/**
 * 由 SpeakersFile 现算锚点口径 z 空间模型。
 * 说话人 σ 退化（<1e-6，正常语料不会出现）时钳到 1e-6 防止 z 发散。
 */
export function computeAnchorLobanovModel(file: SpeakersFile): AnchorLobanovModel {
  const speakers: SpeakerAnchorStats[] = []
  for (const speaker of file.speakers) {
    const f1: number[] = []
    const f2: number[] = []
    for (const key of ANCHOR_VOWEL_KEYS) {
      const vowel = speaker.vowels[key]
      if (!vowel) continue
      for (const token of vowel.tokens) {
        f1.push(token.f1)
        f2.push(token.f2)
      }
    }
    if (f1.length === 0) continue
    const s1 = meanStd(f1)
    const s2 = meanStd(f2)
    speakers.push({
      speakerId: speaker.id,
      mean1: s1.mean,
      std1: Math.max(s1.std, 1e-6),
      mean2: s2.mean,
      std2: Math.max(s2.std, 1e-6),
    })
  }

  const templates: VowelTemplatePoint[] = []
  for (const key of TEMPLATE_VOWEL_KEYS) {
    const points: Array<readonly [number, number]> = []
    for (const speaker of file.speakers) {
      const vowel = speaker.vowels[key]
      if (!vowel) continue
      const anchor = speakers.find((s) => s.speakerId === speaker.id)
      if (!anchor) continue
      points.push(makeAnchorZMapper(anchor)(vowel.mean[0], vowel.mean[1]))
    }
    if (points.length === 0) continue
    const { mean, cov } = meanCov2(points)
    templates.push({
      key,
      label: VOWEL_DISPLAY[key],
      x: mean[0],
      y: mean[1],
      cov,
      ellipse: ellipsePoints(mean[0], mean[1], cov),
    })
  }
  return { speakers, templates }
}

export interface TemplateMatch {
  key: VowelKey
  label: string
  /** 欧氏距离（z 空间，单位 σ） */
  distSigma: number
}

/**
 * 近邻模板反馈：z 点到 6 元音模板点的最近者与偏差（欧氏距离，σ 单位）。
 * 移植自原型 src/realtime/anchorLobanov.ts 的 nearestTemplate；模型为 null
 * 或无模板点时返回 null（调用方据实隐藏读数）。
 */
export function nearestTemplate(
  model: Pick<AnchorLobanovModel, 'templates'> | null,
  x: number,
  y: number,
): TemplateMatch | null {
  if (!model || model.templates.length === 0) return null
  let best: TemplateMatch | null = null
  for (const template of model.templates) {
    const dist = Math.hypot(x - template.x, y - template.y)
    if (best === null || dist < best.distSigma) best = { key: template.key, label: template.label, distSigma: dist }
  }
  return best
}
