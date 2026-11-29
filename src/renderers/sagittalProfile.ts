/**
 * 参数化矢状面声道轮廓模型（纯计算模块，不依赖 Vue 与 DOM，可独立单元测试）。
 *
 * 输入一组构音参数（SagittalArticulation，7 个归一化标量），输出正中矢状面各发音
 * 器官的 2D 轮廓多边形（SagittalProfile）。坐标量纲为厘米（cm），y 轴向上，
 * x 轴向前（朝双唇方向）；渲染组件负责翻转到 SVG 屏幕坐标。
 *
 * 参数语义与取值范围（全部归一化到 [0, 1]，越界值由 resolveArticulation 截断）：
 *  - jawOpen        下颌开度：0 = 上下齿轻咬合，1 = 最大限度张口
 *                   （下颌绕髁突旋转约 22° 并伴少量前伸滑移）；
 *  - tongueHeight   舌位高低：0 = 舌背放低（低元音，如 a），1 = 舌背接近硬腭（高元音，如 i/u）；
 *  - tongueFrontness 舌位前后：0 = 舌背隆起靠后（后元音，如 u），1 = 靠前（前元音，如 i/ü）；
 *  - lipClosure     双唇闭合度：0 = 双唇随下颌自然分开，1 = 双唇闭合（如 b/m/p 成阻）；
 *  - lipRoundness   唇形圆展：0 = 展唇/中性（如 i），1 = 圆唇前突（如 u/ü）；
 *  - velumLowering  软腭下降（鼻音化）：0 = 软腭抬升抵住咽壁关闭鼻咽通道（口音），
 *                   1 = 软腭下垂打开鼻腔通路（鼻音，如 m/n）；
 *  - voicing        声带状态：0 = 呼吸位（声门开启，清音/呼吸），1 = 发声位（声带并拢）。
 *
 * 几何映射方法：以髁突（下颌旋转中心）为原点布置中矢状解剖标志点，下颌开度对
 * 下颌 attached 结构做绕髁突刚体旋转（口底/颏部软组织按位置衰减旋转权重）；
 * 舌背以「基线 + 抬升余弦包」参数化采样并受硬腭/口底双向钳制；软腭、唇、会厌
 * 沿贝塞尔中线扫掠为变厚度带状多边形。解剖比例取公开的声道矢状面常见数据
 * （硬腭长约 5 cm、上齿到咽后壁约 9 cm、髁突到颏约 10 cm 等），全部数值为本项目
 * 自行设定；未复制任何外部仓库的代码或数值表。
 */

/* ------------------------------ 类型 ------------------------------ */

export interface SagittalPoint {
  x: number
  y: number
}

/** 构音参数（语义见文件头注释），字段均可选，由 resolveArticulation 补全并截断 */
export type SagittalArticulationInput = Partial<SagittalArticulation>

export interface SagittalArticulation {
  jawOpen: number
  tongueHeight: number
  tongueFrontness: number
  lipClosure: number
  lipRoundness: number
  velumLowering: number
  voicing: number
}

/** 矢状面器官轮廓名（供渲染分层与测试索引） */
export type SagittalOrganName =
  | 'pharynxWall'
  | 'nasalCavity'
  | 'hardPalate'
  | 'faceUpper'
  | 'velum'
  | 'upperTeeth'
  | 'lowerTeeth'
  | 'upperLip'
  | 'lowerLip'
  | 'jawFront'
  | 'mouthFloor'
  | 'tongue'
  | 'epiglottis'
  | 'larynxFront'
  | 'vocalFolds'

export interface SagittalOrganContour {
  /** true = 闭合填充区域；false = 开放示意线 */
  closed: boolean
  /** 轮廓点列（cm，y 向上），闭合区域不重复首点 */
  points: SagittalPoint[]
}

/** 参数驱动的轮廓集合与标志点 */
export interface SagittalProfile {
  contours: Record<SagittalOrganName, SagittalOrganContour>
  /** 关键标志点：舌背隆起顶点、软腭尖端、唇缘（供标注与测试） */
  landmarks: {
    tongueHump: SagittalPoint
    velumTip: SagittalPoint
    lipEdge: SagittalPoint
    glottisAperture: number
  }
}

/* ------------------------------ 常量 ------------------------------ */

/** 髁突（下颌旋转中心）位于模型坐标原点 */
export const CONDYLE: SagittalPoint = { x: 0, y: 0 }
/** 下颌最大开度对应的旋转角（度）；jawOpen = 1 时达到 */
export const MAX_JAW_ANGLE_DEG = 22
/** 下颌张开时髁突沿关节结节的少量前伸滑移（cm） */
export const JAW_GLIDE_CM = 0.22

/**
 * 模型外接区域（cm，y 向上，已含绘制留白）。
 * 所有轮廓坐标都必须落在该区域内，渲染组件据此取 viewBox。
 */
export const VIEW_REGION = { minX: -2.5, minY: -9.4, maxX: 9.1, maxY: 5.1 } as const

/** 舌背采样点数（含舌根、舌尖两端） */
export const TONGUE_DORSAL_POINTS = 24

/* --------------------------- 数学工具 --------------------------- */

function clamp01(value: number): number {
  return Math.min(Math.max(value, 0), 1)
}

function lerp(from: number, to: number, t: number): number {
  return from + (to - from) * t
}

/** 三次平滑阶跃（0→1），用于软组织对下颌旋转的跟随权重 */
function smoothstep(edge0: number, edge1: number, value: number): number {
  const t = clamp01((value - edge0) / (edge1 - edge0))
  return t * t * (3 - 2 * t)
}

/** 绕指定原点的部分旋转：weight ∈ [0,1] 模拟软组织对下颌旋转的弹性跟随 */
function rotatePartial(
  point: SagittalPoint,
  angleDeg: number,
  origin: SagittalPoint,
  weight = 1,
): SagittalPoint {
  const rad = (angleDeg * weight * Math.PI) / 180
  const cos = Math.cos(rad)
  const sin = Math.sin(rad)
  const dx = point.x - origin.x
  const dy = point.y - origin.y
  return {
    x: origin.x + dx * cos - dy * sin,
    y: origin.y + dx * sin + dy * cos,
  }
}

interface CubicSpec {
  p0: SagittalPoint
  p1: SagittalPoint
  p2: SagittalPoint
  p3: SagittalPoint
}

function cubicAt(spec: CubicSpec, t: number): SagittalPoint {
  const u = 1 - t
  const a = u * u * u
  const b = 3 * u * u * t
  const c = 3 * u * t * t
  const d = t * t * t
  return {
    x: a * spec.p0.x + b * spec.p1.x + c * spec.p2.x + d * spec.p3.x,
    y: a * spec.p0.y + b * spec.p1.y + c * spec.p2.y + d * spec.p3.y,
  }
}

function sampleCubic(spec: CubicSpec, segments: number): SagittalPoint[] {
  const points: SagittalPoint[] = []
  for (let i = 0; i <= segments; i += 1) {
    points.push(cubicAt(spec, i / segments))
  }
  return points
}

/**
 * 沿开放中线扫掠出变厚度带状闭合多边形（软腭、唇、会厌共用）。
 * 带宽从起端 widthStart 线性过渡到末端 widthEnd；roundTip 时末端以半圆封口，
 * 起端平口（藏进相邻组织）。中线折线经过中点重采样以稳定法线。
 */
function bandPolygon(
  center: readonly SagittalPoint[],
  widthStart: number,
  widthEnd: number,
  roundTip: boolean,
): SagittalPoint[] {
  const n = center.length
  const left: SagittalPoint[] = []
  const right: SagittalPoint[] = []
  for (let i = 0; i < n; i += 1) {
    const prev = center[Math.max(0, i - 1)]!
    const next = center[Math.min(n - 1, i + 1)]!
    const dx = next.x - prev.x
    const dy = next.y - prev.y
    const len = Math.hypot(dx, dy) || 1
    const nx = dy / len
    const ny = -dx / len
    const t = i / (n - 1)
    const half = lerp(widthStart, widthEnd, t) / 2
    left.push({ x: center[i]!.x + nx * half, y: center[i]!.y + ny * half })
    right.push({ x: center[i]!.x - nx * half, y: center[i]!.y - ny * half })
  }
  const tipLeft = left[n - 1]!
  const tipRight = right[n - 1]!
  if (roundTip) {
    // 末端半圆封口：从左侧端点绕到右侧端点
    const radius = Math.hypot(tipLeft.x - tipRight.x, tipLeft.y - tipRight.y) / 2
    const cx = (tipLeft.x + tipRight.x) / 2
    const cy = (tipLeft.y + tipRight.y) / 2
    const startAngle = Math.atan2(tipLeft.y - cy, tipLeft.x - cx)
    const cap: SagittalPoint[] = []
    const capSegments = 8
    for (let i = 1; i < capSegments; i += 1) {
      const angle = startAngle + (Math.PI * i) / capSegments
      cap.push({ x: cx + radius * Math.cos(angle), y: cy + radius * Math.sin(angle) })
    }
    return [...left, ...cap, ...right.slice().reverse()]
  }
  return [...left, ...right.slice().reverse()]
}

/** 折线中点二次贝塞尔平滑为 SVG path 字符串（绘图原语，纯字符串计算） */
export function sagittalPath(points: readonly SagittalPoint[], closed: boolean): string {
  const fmt = (value: number) => Number(value.toFixed(2))
  const n = points.length
  if (n === 0) return ''
  if (n === 1) return `M${fmt(points[0]!.x)} ${fmt(points[0]!.y)}`
  const mid = (a: SagittalPoint, b: SagittalPoint): SagittalPoint => ({
    x: (a.x + b.x) / 2,
    y: (a.y + b.y) / 2,
  })
  if (closed) {
    const start = mid(points[n - 1]!, points[0]!)
    let d = `M${fmt(start.x)} ${fmt(start.y)}`
    for (let i = 0; i < n; i += 1) {
      const anchor = points[i]!
      const end = mid(anchor, points[(i + 1) % n]!)
      d += ` Q${fmt(anchor.x)} ${fmt(anchor.y)} ${fmt(end.x)} ${fmt(end.y)}`
    }
    return `${d} Z`
  }
  let d = `M${fmt(points[0]!.x)} ${fmt(points[0]!.y)}`
  for (let i = 1; i < n - 1; i += 1) {
    const anchor = points[i]!
    const end = mid(anchor, points[i + 1]!)
    d += ` Q${fmt(anchor.x)} ${fmt(anchor.y)} ${fmt(end.x)} ${fmt(end.y)}`
  }
  d += ` L${fmt(points[n - 1]!.x)} ${fmt(points[n - 1]!.y)}`
  return d
}

/* --------------------------- 参数解析 --------------------------- */

/** 中性元音基线构型（组件与测试的默认参数） */
export const NEUTRAL_ARTICULATION: Readonly<SagittalArticulation> = {
  jawOpen: 0.7,
  tongueHeight: 0.08,
  tongueFrontness: 0.3,
  lipClosure: 0,
  lipRoundness: 0.05,
  velumLowering: 0,
  voicing: 1,
}

/** 补全可选字段为中性基线并截断到 [0, 1] */
export function resolveArticulation(input: SagittalArticulationInput): SagittalArticulation {
  return {
    jawOpen: clamp01(input.jawOpen ?? NEUTRAL_ARTICULATION.jawOpen),
    tongueHeight: clamp01(input.tongueHeight ?? NEUTRAL_ARTICULATION.tongueHeight),
    tongueFrontness: clamp01(input.tongueFrontness ?? NEUTRAL_ARTICULATION.tongueFrontness),
    lipClosure: clamp01(input.lipClosure ?? NEUTRAL_ARTICULATION.lipClosure),
    lipRoundness: clamp01(input.lipRoundness ?? NEUTRAL_ARTICULATION.lipRoundness),
    velumLowering: clamp01(input.velumLowering ?? NEUTRAL_ARTICULATION.velumLowering),
    voicing: clamp01(input.voicing ?? NEUTRAL_ARTICULATION.voicing),
  }
}

/** 元音/鼻音基线构型预设（示意基线，供组件演示与内容核对起点） */
export const ARTICULATION_PRESETS: Readonly<
  Record<string, { label: string; caption: string; params: SagittalArticulationInput }>
> = {
  a: {
    label: 'a',
    caption: '开口大，舌位低靠后，软腭抬升，气流经口腔',
    params: { jawOpen: 0.75, tongueHeight: 0.05, tongueFrontness: 0.25, lipRoundness: 0 },
  },
  i: {
    label: 'i',
    caption: '开口小，舌面抬高靠前接近硬腭，唇形扁平',
    params: { jawOpen: 0.22, tongueHeight: 0.88, tongueFrontness: 0.92, lipRoundness: 0.02 },
  },
  u: {
    label: 'u',
    caption: '舌体后缩抬高接近软腭，双唇拢圆前突',
    params: { jawOpen: 0.3, tongueHeight: 0.82, tongueFrontness: 0.08, lipRoundness: 0.92 },
  },
  ü: {
    label: 'ü',
    caption: '舌位同 i（高前），但双唇拢圆',
    params: { jawOpen: 0.22, tongueHeight: 0.88, tongueFrontness: 0.9, lipRoundness: 0.88 },
  },
  m: {
    label: 'm',
    caption: '双唇闭合，软腭下降，气流经鼻腔，声带振动',
    params: { jawOpen: 0.02, tongueHeight: 0.35, tongueFrontness: 0.35, lipClosure: 1, lipRoundness: 0.15, velumLowering: 1 },
  },
} as const

/* ------------------------- 固定解剖轮廓 ------------------------- */

/**
 * 硬腭 / 鼻腔底中线（固定）：从上齿龈后方经腭穹隆到后鼻棘，
 * 再沿鼻腔底延伸到鼻咽后壁（choanae）。
 */
const HARD_PALATE_CENTER: readonly SagittalPoint[] = [
  { x: 7.15, y: -0.05 },
  { x: 5.6, y: 0.8 },
  { x: 4.2, y: 1.15 },
  { x: 2.8, y: 1.05 },
  { x: 1.75, y: 1.3 },
  { x: 0.4, y: 1.35 },
  { x: -1.3, y: 1.6 },
]

/** 咽后壁中线（固定）：从鼻咽顶下行到喉咽 */
const PHARYNX_WALL_CENTER: readonly SagittalPoint[] = [
  { x: -1.45, y: 3.8 },
  { x: -1.35, y: 2.6 },
  { x: -1.3, y: 1.6 },
  { x: -1.5, y: -0.5 },
  { x: -1.6, y: -2.5 },
  { x: -1.7, y: -4.5 },
  { x: -1.75, y: -6.5 },
  { x: -1.8, y: -8.4 },
]

/** 鼻腔参考线（固定，示意）：鼻前孔经鼻腔顶到鼻咽 */
const NASAL_CAVITY_LINE: readonly SagittalPoint[] = [
  { x: 8.0, y: 2.6 },
  { x: 6.2, y: 3.3 },
  { x: 3.5, y: 3.9 },
  { x: 0.5, y: 3.9 },
  { x: -1.25, y: 3.5 },
  { x: -1.42, y: 2.4 },
]

/** 面部上部参考线（固定）：鼻梁经鼻尖到人中（不含完整头部剪影，首版只给局部参照） */
const FACE_UPPER_LINE: readonly SagittalPoint[] = [
  { x: 5.9, y: 1.8 },
  { x: 7.0, y: 0.9 },
  { x: 8.15, y: 0.45 },
  { x: 7.75, y: 0.2 },
  { x: 7.5, y: -0.15 },
]

/** 上齿多边形（固定，闭合） */
const UPPER_TEETH_POLYGON: readonly SagittalPoint[] = [
  { x: 7.05, y: -0.15 },
  { x: 7.3, y: -0.25 },
  { x: 7.48, y: -0.55 },
  { x: 7.5, y: -1.0 },
  { x: 7.28, y: -1.2 },
  { x: 7.08, y: -0.95 },
  { x: 7.02, y: -0.45 },
]

/** 喉前壁参考线（固定）：甲状软骨表面 */
const LARYNX_FRONT_LINE: readonly SagittalPoint[] = [
  { x: -0.25, y: -6.05 },
  { x: -0.1, y: -7.0 },
  { x: 0.0, y: -8.2 },
]

/**
 * 口底中线（下颌闭口位局部坐标）：从下齿内侧到舌骨方向。
 * 各点带下颌旋转跟随权重（前端随下颌刚体转动，靠近舌骨处基本不动）。
 */
const MOUTH_FLOOR_BASE: ReadonlyArray<{ point: SagittalPoint; weight: number }> = [
  { point: { x: 6.55, y: -2.3 }, weight: 1 },
  { point: { x: 5.4, y: -2.9 }, weight: 0.92 },
  { point: { x: 4.0, y: -3.3 }, weight: 0.72 },
  { point: { x: 2.4, y: -3.6 }, weight: 0.45 },
  { point: { x: 0.9, y: -3.85 }, weight: 0.22 },
  { point: { x: 0.3, y: -4.1 }, weight: 0.12 },
]

/**
 * 下颌颏部与前缘（下颌闭口位局部坐标）：下唇下方绕颏到颏下，
 * 软组织随下颌旋转的权重沿弧线衰减（颈前皮肤不随下颌刚体运动）。
 */
const JAW_FRONT_BASE: ReadonlyArray<{ point: SagittalPoint; weight: number }> = [
  { point: { x: 7.0, y: -1.75 }, weight: 1 },
  { point: { x: 6.75, y: -2.6 }, weight: 1 },
  { point: { x: 6.6, y: -3.5 }, weight: 0.95 },
  { point: { x: 6.3, y: -4.7 }, weight: 0.8 },
  { point: { x: 5.6, y: -5.8 }, weight: 0.6 },
  { point: { x: 4.5, y: -6.6 }, weight: 0.42 },
  { point: { x: 3.1, y: -7.1 }, weight: 0.28 },
  { point: { x: 1.7, y: -7.3 }, weight: 0.18 },
  { point: { x: 0.5, y: -7.35 }, weight: 0.1 },
]

/** 下齿多边形（下颌闭口位局部坐标，闭合） */
const LOWER_TEETH_BASE: readonly SagittalPoint[] = [
  { x: 6.6, y: -1.5 },
  { x: 6.85, y: -1.62 },
  { x: 7.02, y: -1.95 },
  { x: 7.05, y: -2.45 },
  { x: 6.85, y: -2.62 },
  { x: 6.63, y: -2.4 },
  { x: 6.58, y: -1.75 },
]

/** 双唇闭合时的口裂高度（cm） */
const MOUTH_LINE_Y = -1.35

/** 舌根背侧起点（随舌位整体略升） */
function tongueRoot(tongueHeight: number): SagittalPoint {
  return { x: -0.7, y: lerp(-3.6, -3.05, tongueHeight) }
}

/** 舌尖位置：前元音舌尖靠上齿龈方向抬起 */
function tongueTip(tongueHeight: number, tongueFrontness: number): SagittalPoint {
  const x = lerp(5.9, 6.8, tongueFrontness)
  const rise = tongueFrontness * 0.6 + tongueHeight * 0.4
  return { x, y: lerp(-2.4, -1.15, rise) }
}

/**
 * 折线在指定 x 处的高度（线性插值；点序任意方向）。
 * x 落在折线覆盖范围外时返回最近端点的高度。
 */
function polylineYAt(points: readonly SagittalPoint[], x: number): number {
  const first = points[0]!
  const last = points[points.length - 1]!
  const minX = Math.min(first.x, last.x)
  const maxX = Math.max(first.x, last.x)
  if (x <= minX) return first.x <= last.x ? first.y : last.y
  if (x >= maxX) return first.x >= last.x ? first.y : last.y
  for (let i = 0; i < points.length - 1; i += 1) {
    const a = points[i]!
    const b = points[i + 1]!
    const segMin = Math.min(a.x, b.x)
    const segMax = Math.max(a.x, b.x)
    if (x >= segMin && x <= segMax) {
      const t = (x - a.x) / (b.x - a.x)
      return lerp(a.y, b.y, t)
    }
  }
  return last.y
}

/** 硬腭中线在指定 x 处的高度 */
function palateYAt(x: number): number {
  return polylineYAt(HARD_PALATE_CENTER, x)
}

/** 下颌旋转角（度，负值 = 开口方向）与滑移 */
function jawState(jawOpen: number): { angleDeg: number; glide: number } {
  return { angleDeg: -MAX_JAW_ANGLE_DEG * jawOpen, glide: JAW_GLIDE_CM * jawOpen }
}

/** 把下颌局部坐标点转到世界坐标（绕髁突旋转 + 前伸滑移） */
function jawPoint(point: SagittalPoint, jawOpen: number, weight = 1): SagittalPoint {
  const { angleDeg, glide } = jawState(jawOpen)
  const rotated = rotatePartial(point, angleDeg, CONDYLE, weight)
  return { x: rotated.x + glide * weight, y: rotated.y }
}

/** 口底线（世界坐标，随下颌旋转）在指定 x 处的高度 */
function mouthFloorYAt(x: number, jawOpen: number): number {
  const floor = MOUTH_FLOOR_BASE.map(({ point, weight }) => jawPoint(point, jawOpen, weight))
  return polylineYAt(floor, x)
}

/* --------------------------- 轮廓构建 --------------------------- */

/** 舌闭合轮廓（背部参数化 + 口底腹面回程） */
function buildTongue(params: SagittalArticulation): { contour: SagittalOrganContour; hump: SagittalPoint } {
  const { tongueHeight, tongueFrontness, jawOpen } = params
  const root = tongueRoot(tongueHeight)
  const tip = tongueTip(tongueHeight, tongueFrontness)
  // 隆起中心随舌位前后移动；隆起宽度低元音更宽
  const humpCenterX = lerp(2.2, 5.2, tongueFrontness)
  const humpHalfWidth = lerp(3.4, 2.6, tongueHeight)
  // 隆起目标高度：高元音接近硬腭（映射上限已低于硬腭钳制线）
  const humpTargetY = lerp(-3.0, 0.45, tongueHeight)

  const dorsal: SagittalPoint[] = []
  for (let i = 0; i < TONGUE_DORSAL_POINTS; i += 1) {
    const t = i / (TONGUE_DORSAL_POINTS - 1)
    const x = lerp(root.x, tip.x, t)
    // 基线：舌根到舌尖的高度线性过渡
    const base = lerp(root.y, tip.y, t)
    // 抬升余弦包：以隆起中心为峰，宽度内平滑归零
    const dx = (x - humpCenterX) / humpHalfWidth
    const bump = Math.abs(dx) < 1 ? (Math.cos(Math.PI * dx) + 1) / 2 : 0
    const baseAtHump = lerp(root.y, tip.y, (humpCenterX - root.x) / (tip.x - root.x))
    const amplitude = humpTargetY - baseAtHump
    let y = base + amplitude * bump
    // 上界钳制：与硬腭保持最小间隙（腭覆盖范围 [后端点, 前端点] 内）
    const palateFrontX = HARD_PALATE_CENTER[0]!.x
    const palateBackX = HARD_PALATE_CENTER[HARD_PALATE_CENTER.length - 1]!.x
    if (x <= palateFrontX && x >= palateBackX) {
      y = Math.min(y, palateYAt(x) - 0.22)
    }
    // 下界钳制：不陷入口底（口底覆盖范围内）
    const floorFrontX = MOUTH_FLOOR_BASE[MOUTH_FLOOR_BASE.length - 1]!.point.x
    if (x >= floorFrontX) {
      y = Math.max(y, mouthFloorYAt(x, jawOpen) + 0.14)
    }
    dorsal.push({ x, y })
  }

  // 腹面回程：舌尖下方折返口底，沿口底中线回到舌骨区后闭合成根
  const tipUnderY = Math.max(tip.y - 1.0, mouthFloorYAt(tip.x - 0.3, jawOpen) + 0.1)
  const underside: SagittalPoint[] = [{ x: tip.x - 0.35, y: tipUnderY }]
  for (const floorX of [4.4, 3.0, 1.7, 0.7]) {
    underside.push({ x: floorX, y: mouthFloorYAt(floorX, jawOpen) + 0.12 })
  }
  const hyoid = { x: 0.0, y: -4.45 }
  const rootBackMid = { x: -0.35, y: (hyoid.y + root.y) / 2 }

  const points = [...dorsal, ...underside, hyoid, rootBackMid]
  const hump = dorsal.reduce((best, p) => (p.y > best.y ? p : best), dorsal[0]!)
  return { contour: { closed: true, points }, hump }
}

/** 软腭带状轮廓：抬升（抵咽壁）↔ 下降（开放鼻咽通道）之间插值中线 */
function buildVelum(velumLowering: number): { contour: SagittalOrganContour; tip: SagittalPoint } {
  const base = { x: 1.55, y: 1.42 }
  const spec: CubicSpec = {
    p0: base,
    p1: { x: lerp(0.8, 1.5, velumLowering), y: lerp(1.8, 0.85, velumLowering) },
    p2: { x: lerp(-0.5, 1.4, velumLowering), y: lerp(1.92, 0.2, velumLowering) },
    p3: { x: lerp(-1.28, 1.15, velumLowering), y: lerp(1.7, -0.6, velumLowering) },
  }
  const center = sampleCubic(spec, 16)
  return { contour: { closed: true, points: bandPolygon(center, 0.55, 0.3, true) }, tip: spec.p3 }
}

/** 上唇带状轮廓：唇缘随闭合度/圆唇度移动 */
function buildUpperLip(params: SagittalArticulation): { contour: SagittalOrganContour; edge: SagittalPoint } {
  const { lipClosure, lipRoundness, jawOpen } = params
  const protrude = 0.5 * lipRoundness
  const edge: SagittalPoint = {
    x: 7.82 + protrude,
    y: MOUTH_LINE_Y - 0.03 + 0.3 * jawOpen * (1 - lipClosure),
  }
  const innerAnchor = { x: 7.18, y: -0.62 }
  const control = { x: lerp(7.62, 8.0, lipRoundness), y: lerp(-0.95, -0.8, lipRoundness) }
  const center = sampleCubic({ p0: innerAnchor, p1: control, p2: control, p3: edge }, 12)
  return { contour: { closed: true, points: bandPolygon(center, 0.5, 0.36, true) }, edge }
}

/** 下唇带状轮廓：随下颌旋转，唇缘受闭合度（上提接触）与圆唇度（前突）驱动 */
function buildLowerLip(params: SagittalArticulation): SagittalOrganContour {
  const { lipClosure, lipRoundness, jawOpen } = params
  const protrude = 0.5 * lipRoundness
  const edgeLocal: SagittalPoint = {
    x: 7.8 + protrude,
    y: MOUTH_LINE_Y + 0.03 - (1 - lipClosure) * 0.28,
  }
  const edge = jawPoint(edgeLocal, jawOpen)
  const innerAnchor = jawPoint({ x: 6.9, y: -1.75 }, jawOpen)
  const control = jawPoint({ x: lerp(7.55, 7.95, lipRoundness), y: -1.35 }, jawOpen)
  const center = sampleCubic({ p0: innerAnchor, p1: control, p2: control, p3: edge }, 12)
  return { closed: true, points: bandPolygon(center, 0.46, 0.32, true) }
}

/** 会厌叶状轮廓：随舌位前后/高低轻微倾倒 */
function buildEpiglottis(params: SagittalArticulation): SagittalOrganContour {
  const { tongueHeight, tongueFrontness } = params
  const tilt = 0.22 * tongueHeight - 0.22 * (1 - tongueFrontness)
  const stem = { x: -0.2, y: -5.95 }
  const tip = { x: 0.32 + tilt, y: -4.4 + 0.28 * tongueHeight }
  const control = { x: stem.x + 0.55, y: (stem.y + tip.y) / 2 }
  const center = sampleCubic({ p0: stem, p1: control, p2: control, p3: tip }, 12)
  return { closed: true, points: bandPolygon(center, 0.3, 0.14, true) }
}

/** 声门示意线（两条声带前缘，开放线）：voicing 越大声门楔形越闭合 */
function buildVocalFolds(voicing: number): SagittalOrganContour {
  const open = 1 - voicing
  const backX = -1.55
  const frontX = -0.5 - 0.25 * open
  const upper = { x: frontX, y: -7.5 + 0.35 * open }
  const lower = { x: frontX, y: -7.95 - 0.35 * open }
  return {
    closed: false,
    points: [
      { x: backX, y: -7.4 },
      upper,
      { x: backX, y: -7.62 },
      { x: backX, y: -7.84 },
      lower,
      { x: backX, y: -8.05 },
    ],
  }
}

/**
 * 构音参数 → 矢状面各器官轮廓（核心入口）。
 * 输入字段可省略（缺省走中性元音基线）并自动截断到 [0, 1]。
 */
export function buildSagittalContours(input: SagittalArticulationInput): SagittalProfile {
  const params = resolveArticulation(input)
  const { jawOpen, voicing } = params

  const tongue = buildTongue(params)
  const upperLip = buildUpperLip(params)
  const velum = buildVelum(params.velumLowering)

  const contours: Record<SagittalOrganName, SagittalOrganContour> = {
    pharynxWall: { closed: true, points: bandPolygon(PHARYNX_WALL_CENTER, 0.5, 0.5, false) },
    nasalCavity: { closed: false, points: [...NASAL_CAVITY_LINE] },
    hardPalate: { closed: true, points: bandPolygon(HARD_PALATE_CENTER, 0.42, 0.42, false) },
    faceUpper: { closed: false, points: [...FACE_UPPER_LINE] },
    velum: velum.contour,
    upperTeeth: { closed: true, points: [...UPPER_TEETH_POLYGON] },
    lowerTeeth: {
      closed: true,
      points: LOWER_TEETH_BASE.map((point) => jawPoint(point, jawOpen)),
    },
    upperLip: upperLip.contour,
    lowerLip: buildLowerLip(params),
    jawFront: {
      closed: false,
      points: JAW_FRONT_BASE.map(({ point, weight }) => jawPoint(point, jawOpen, weight)),
    },
    mouthFloor: {
      closed: false,
      points: MOUTH_FLOOR_BASE.map(({ point, weight }) => jawPoint(point, jawOpen, weight)),
    },
    tongue: tongue.contour,
    epiglottis: buildEpiglottis(params),
    larynxFront: { closed: false, points: [...LARYNX_FRONT_LINE] },
    vocalFolds: buildVocalFolds(voicing),
  }

  return {
    contours,
    landmarks: {
      tongueHump: tongue.hump,
      velumTip: velum.tip,
      lipEdge: upperLip.edge,
      glottisAperture: Math.abs(
        contours.vocalFolds.points[1]!.y - contours.vocalFolds.points[4]!.y,
      ),
    },
  }
}
