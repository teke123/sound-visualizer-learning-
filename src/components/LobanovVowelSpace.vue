<script setup lang="ts">
/**
 * LobanovVowelSpace：锚点口径 Lobanov z 空间的元音空间图（Canvas 2D 自绘）。
 *
 * 参考系由 6 说话人语料（public/data/speakers.json）现算：每说话人取
 * a/i/u/ü 锚点 token 的 (μ, σ) 做 Lobanov z 映射（见 vowelSpaceStats.ts
 * 模块头注释），图内内容——
 * - 全部说话人 token 淡色小点（锚点 z 空间）；
 * - 每个简单元音模板点的 67% 置信椭圆（说话人间协方差）+ 质心 IPA 标签
 *   （relaxLabels 防碰撞）；
 * - highlightFinal（语料韵母键）：单韵母画该元音全部 token 的合并凸包
 *   （附 σ² 面积标注）；复合韵母画各说话人的动态轨迹（渐显折线 + 终点箭头）；
 * - referenceTrajectory / userTrajectory（复合韵母关）：参考发音人基线轨迹
 *   （蓝色）与本次录音的韵母区间等时轨迹（品牌红），同为渐显折线 + 终点箭头，
 *   起终点叠白晕圆点；测量缺失帧断线不插值；
 * - userPoint（橙色大点 + 白色晕圈）：个人锚点口径的 z 点，与参考系同域
 *   可直接比较；越界时在边缘画空心圆并标注「超出坐标范围」。
 *
 * 坐标方向与 Hz 空间一致：横轴 F2 z（左前 → 右后）、纵轴 F1 z（上闭 → 下开）。
 * 视野 = 数据 ∪ userPoint ∪ 两条轨迹 的 fittedView，无数据回落 ±3。
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { FormantTrajectory } from '@/api'
import {
  loadSpeakers,
  isCompoundVowel,
  isSimpleVowel,
  VOWEL_DISPLAY,
  type SpeakersFile,
  type Token,
  type VowelKey,
} from '@/data/corpus'
import {
  computeAnchorLobanovModel,
  convexHull,
  fittedView,
  makeAnchorZMapper,
  niceTicks,
  polygonArea,
  relaxLabels,
  tickLabel,
  type AnchorLobanovModel,
  type LabelBox,
  type Point2,
} from '@/utils/vowelSpaceStats'
import { f1ToFraction, f2ToFraction, fractionToCanvas } from '@/renderers/vowelSpace'
import { trajectoryAlpha, trajectoryRuns } from '@/utils/trajectoryRuns'

const props = withDefaults(
  defineProps<{
    /** 语料韵母键（corpusKeyOfFinal 的结果）；有值时画该音凸包/轨迹并高亮 */
    highlightFinal?: string | null
    /** z 空间用户点（横轴 F2 z，纵轴 F1 z；个人锚点口径，与参考系同域） */
    userPoint?: { x: number; y: number; f1Hz?: number; f2Hz?: number } | null
    /** 本次录音的用户轨迹（复合韵母关，个人锚点 z 空间；单韵母关不传） */
    userTrajectory?: FormantTrajectory | null
    /** 参考发音人基线轨迹（复合韵母关，参考 z 空间） */
    referenceTrajectory?: FormantTrajectory | null
    /** 画布 CSS 高度（px） */
    height?: number
  }>(),
  { highlightFinal: null, userPoint: null, userTrajectory: null, referenceTrajectory: null, height: 300 },
)

/* ------------------------------ 语料模型（一次性加载） ------------------------------ */

const file = ref<SpeakersFile | null>(null)
const model = ref<AnchorLobanovModel | null>(null)
const loadError = ref<string | null>(null)
let loaded = false

async function loadCorpus(): Promise<void> {
  if (loaded) return
  loaded = true
  try {
    const speakers = await loadSpeakers()
    file.value = speakers
    model.value = computeAnchorLobanovModel(speakers)
  } catch (err) {
    loadError.value = err instanceof Error ? err.message : '参考语料加载失败'
  }
  draw()
}

/* ------------------------------ 配色（与 VowelSpaceChart 同一蓝系色板） ------------------------------ */

const COLOR = {
  grid: '#dce8f4',
  frame: '#bfd2f5',
  text: '#7b849f',
  ink: '#1b3149',
  ellipseFill: 'rgba(30, 147, 232, 0.09)',
  ellipseEdge: 'rgba(30, 147, 232, 0.5)',
  labelStroke: 'rgba(255, 255, 255, 0.85)',
  tokenAlpha: 0.3,
  target: '#cb3a2e',
  targetFill: 'rgba(203, 58, 46, 0.12)',
  targetEdge: 'rgba(203, 58, 46, 0.6)',
  referenceTrajectory: '#1e93e8',
  userTrajectory: '#cb3a2e',
  user: '#e08a2e',
  userHalo: 'rgba(255, 255, 255, 0.92)',
} as const

/** 说话人配色（移植原型 palette.ts：女声暖色系、男声冷色系） */
const SPEAKER_COLORS: Record<string, string> = {
  FV1: '#d64848',
  FV2: '#e08a2e',
  FV3: '#b59a1d',
  MV1: '#12917c',
  MV2: '#2f6fe4',
  MV3: '#7c4dd8',
}

function speakerColor(id: string): string {
  return SPEAKER_COLORS[id] ?? '#64748b'
}

function withAlpha(hex: string, alpha: number): string {
  const value = hex.replace('#', '')
  const r = parseInt(value.slice(0, 2), 16)
  const g = parseInt(value.slice(2, 4), 16)
  const b = parseInt(value.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

const MARGIN = { left: 40, right: 16, top: 26, bottom: 40 }

const wrapEl = ref<HTMLDivElement | null>(null)
const canvasEl = ref<HTMLCanvasElement | null>(null)

let cssW = 0
let cssH = 0
let dpr = 1
let resizeObserver: ResizeObserver | null = null

function readCanvasSize(): void {
  const wrap = wrapEl.value
  const canvas = canvasEl.value
  if (!wrap || !canvas) return
  cssW = wrap.clientWidth
  cssH = props.height
  canvas.style.height = `${cssH}px`
  dpr = window.devicePixelRatio || 1
  canvas.width = Math.round(cssW * dpr)
  canvas.height = Math.round(cssH * dpr)
}

/* ------------------------------ 绘制 ------------------------------ */

interface PlotRect {
  left: number
  top: number
  width: number
  height: number
}

function draw(): void {
  const canvas = canvasEl.value
  const ctx = canvas?.getContext('2d')
  if (!canvas || !ctx || cssW === 0) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, cssW, cssH)

  ctx.font = '12px system-ui, sans-serif'
  ctx.textAlign = 'center'
  ctx.fillStyle = COLOR.text
  if (loadError.value) {
    ctx.fillText(`参考语料加载失败：${loadError.value}`, cssW / 2, cssH / 2)
    return
  }
  if (!file.value || !model.value) {
    ctx.fillText('正在加载参考语料…', cssW / 2, cssH / 2)
    return
  }
  if (model.value.speakers.length === 0) {
    ctx.fillText('语料中没有可用说话人', cssW / 2, cssH / 2)
    return
  }

  const plot: PlotRect = {
    left: MARGIN.left,
    top: MARGIN.top,
    width: Math.max(20, cssW - MARGIN.left - MARGIN.right),
    height: Math.max(20, cssH - MARGIN.top - MARGIN.bottom),
  }
  const view = buildView(model.value, props.userPoint, props.userTrajectory, props.referenceTrajectory)
  const xOf = (z2: number) => fractionToCanvas(f2ToFraction(z2, view, 'linear'), 0, plot).x
  const yOf = (z1: number) => fractionToCanvas(0, f1ToFraction(z1, view, 'linear'), plot).y

  drawGrid(ctx, plot, view)
  drawTokens(ctx, model.value, xOf, yOf)
  drawTemplates(ctx, plot, model.value, xOf, yOf)
  if (props.highlightFinal) {
    drawHighlight(ctx, plot, model.value, props.highlightFinal, xOf, yOf)
  }
  if (props.referenceTrajectory && hasTrajectoryPoints(props.referenceTrajectory)) {
    drawZTrajectory(ctx, plot, props.referenceTrajectory, COLOR.referenceTrajectory, xOf, yOf)
  }
  if (props.userTrajectory && hasTrajectoryPoints(props.userTrajectory)) {
    drawZTrajectory(ctx, plot, props.userTrajectory, COLOR.userTrajectory, xOf, yOf)
  }
  if (props.userPoint) drawUserPoint(ctx, plot, props.userPoint, xOf, yOf)
}

/** 视野 = token 点 ∪ 椭圆顶点 ∪ 用户点 ∪ 用户/参考轨迹 的 fittedView（空数据回落 ±3） */
function buildView(
  current: AnchorLobanovModel,
  userPoint: typeof props.userPoint,
  userTrajectory: typeof props.userTrajectory,
  referenceTrajectory: typeof props.referenceTrajectory,
) {
  const points: Array<{ x: number; y: number }> = []
  const mappers = new Map(current.speakers.map((s) => [s.speakerId, makeAnchorZMapper(s)]))
  for (const speaker of file.value?.speakers ?? []) {
    const mapper = mappers.get(speaker.id)
    if (!mapper) continue
    for (const vowel of Object.values(speaker.vowels)) {
      for (const token of vowel.tokens) points.push(unwrap(mapper(token.f1, token.f2)))
    }
  }
  for (const template of current.templates) {
    for (const [x, y] of template.ellipse) points.push({ x, y })
  }
  if (userPoint) points.push({ x: userPoint.x, y: userPoint.y })
  for (const traj of [userTrajectory, referenceTrajectory]) {
    for (const p of traj?.points ?? []) {
      if (p.f1 != null && p.f2 != null) points.push({ x: p.f2, y: p.f1 })
    }
  }
  return fittedView(points)
}

function unwrap(pair: readonly [number, number]): { x: number; y: number } {
  return { x: pair[0], y: pair[1] }
}

/** 坐标纸网格 + 刻度 + 轴标题（方向反转：F2 大在左、F1 小在上） */
function drawGrid(ctx: CanvasRenderingContext2D, plot: PlotRect, view: ReturnType<typeof fittedView>): void {
  ctx.strokeStyle = COLOR.frame
  ctx.lineWidth = 1.2
  ctx.strokeRect(plot.left, plot.top, plot.width, plot.height)

  ctx.strokeStyle = COLOR.grid
  ctx.lineWidth = 1
  ctx.font = '10px ui-monospace, Consolas, monospace'
  ctx.fillStyle = COLOR.text
  for (const tick of niceTicks(view.f1Min, view.f1Max, 5)) {
    const y = fractionToCanvas(0, f1ToFraction(tick, view, 'linear'), plot).y
    ctx.beginPath()
    ctx.moveTo(plot.left, y)
    ctx.lineTo(plot.left + plot.width, y)
    ctx.stroke()
    ctx.textAlign = 'right'
    ctx.fillText(tickLabel(tick, 'normalized'), plot.left - 5, y + 3)
  }
  for (const tick of niceTicks(view.f2Min, view.f2Max, 5)) {
    const x = fractionToCanvas(f2ToFraction(tick, view, 'linear'), 0, plot).x
    ctx.beginPath()
    ctx.moveTo(x, plot.top)
    ctx.lineTo(x, plot.top + plot.height)
    ctx.stroke()
    ctx.textAlign = 'center'
    ctx.fillText(tickLabel(tick, 'normalized'), x, plot.top + plot.height + 14)
  }

  ctx.fillStyle = COLOR.text
  ctx.font = '10.5px system-ui, sans-serif'
  ctx.textAlign = 'center'
  ctx.fillText('F2 z 分数 · 舌位前后：左前 → 右后', plot.left + plot.width / 2, cssH - 8)
  ctx.save()
  ctx.translate(12, plot.top + plot.height / 2)
  ctx.rotate(-Math.PI / 2)
  ctx.fillText('F1 z 分数 · 舌位高低：上闭 → 下开', 0, -4)
  ctx.restore()
}

/** 全部说话人 token 的淡色小点（锚点 z 空间） */
function drawTokens(
  ctx: CanvasRenderingContext2D,
  current: AnchorLobanovModel,
  xOf: (z2: number) => number,
  yOf: (z1: number) => number,
): void {
  const mappers = new Map(current.speakers.map((s) => [s.speakerId, makeAnchorZMapper(s)]))
  for (const speaker of file.value?.speakers ?? []) {
    const mapper = mappers.get(speaker.id)
    if (!mapper) continue
    ctx.fillStyle = withAlpha(speakerColor(speaker.id), COLOR.tokenAlpha)
    for (const vowel of Object.values(speaker.vowels)) {
      for (const token of vowel.tokens) {
        const [x, y] = mapper(token.f1, token.f2)
        ctx.beginPath()
        ctx.arc(xOf(x), yOf(y), 2.4, 0, Math.PI * 2)
        ctx.fill()
      }
    }
  }
}

/** 模板元音 67% 置信椭圆 + 质心 IPA 标签（防碰撞 + 白描边） */
function drawTemplates(
  ctx: CanvasRenderingContext2D,
  plot: PlotRect,
  current: AnchorLobanovModel,
  xOf: (z2: number) => number,
  yOf: (z1: number) => number,
): void {
  for (const template of current.templates) {
    ctx.beginPath()
    template.ellipse.forEach(([z1, z2], index) => {
      const px = xOf(z1)
      const py = yOf(z2)
      if (index === 0) ctx.moveTo(px, py)
      else ctx.lineTo(px, py)
    })
    ctx.closePath()
    ctx.fillStyle = COLOR.ellipseFill
    ctx.fill()
    ctx.strokeStyle = COLOR.ellipseEdge
    ctx.lineWidth = 1.2
    ctx.stroke()
  }

  interface TemplateBox extends LabelBox {
    label: string
  }
  const boxes: TemplateBox[] = current.templates.map((template) => {
    const cx = xOf(template.x)
    const cy = yOf(template.y)
    ctx.font = template.label.length > 2 ? '600 11px system-ui, sans-serif' : '600 12px system-ui, sans-serif'
    return {
      label: template.label,
      cx,
      cy,
      lx: cx,
      ly: cy - 13,
      halfW: Math.max(7, ctx.measureText(template.label).width / 2 + 2),
      halfH: 7.5,
    }
  })
  if (boxes.length === 0) return
  relaxLabels(boxes, {
    minX: plot.left + 2,
    maxX: plot.left + plot.width - 2,
    minY: plot.top + 2,
    maxY: plot.top + plot.height - 2,
  })
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.lineJoin = 'round'
  for (const box of boxes) {
    if (Math.hypot(box.lx - box.cx, box.ly - box.cy) > 6) {
      ctx.beginPath()
      ctx.arc(box.cx, box.cy, 1.6, 0, Math.PI * 2)
      ctx.fillStyle = COLOR.ink
      ctx.globalAlpha = 0.4
      ctx.fill()
      ctx.globalAlpha = 1
    }
    ctx.font = box.label.length > 2 ? '600 11px system-ui, sans-serif' : '600 12px system-ui, sans-serif'
    ctx.strokeStyle = COLOR.labelStroke
    ctx.lineWidth = 3
    ctx.strokeText(box.label, box.lx, box.ly)
    ctx.fillStyle = COLOR.ink
    ctx.fillText(box.label, box.lx, box.ly)
  }
  ctx.textBaseline = 'alphabetic'
}

/** 目标韵母高亮：单韵母合并凸包（附面积标注）；复合韵母各说话人轨迹 */
function drawHighlight(
  ctx: CanvasRenderingContext2D,
  plot: PlotRect,
  current: AnchorLobanovModel,
  finalKey: string,
  xOf: (z2: number) => number,
  yOf: (z1: number) => number,
): void {
  const mappers = new Map(current.speakers.map((s) => [s.speakerId, makeAnchorZMapper(s)]))
  const display = VOWEL_DISPLAY[finalKey as VowelKey] ?? finalKey
  ctx.save()
  ctx.beginPath()
  ctx.rect(plot.left, plot.top, plot.width, plot.height)
  ctx.clip()

  if (isSimpleVowel(finalKey)) {
    const points: Point2[] = []
    for (const speaker of file.value?.speakers ?? []) {
      const mapper = mappers.get(speaker.id)
      const vowel = speaker.vowels[finalKey]
      if (!mapper || !vowel) continue
      for (const token of vowel.tokens) points.push(mapper(token.f1, token.f2))
    }
    if (points.length >= 3) {
      const hull = convexHull(points)
      ctx.beginPath()
      hull.forEach(([xF2z, yF1z], index) => {
        const px = xOf(xF2z)
        const py = yOf(yF1z)
        if (index === 0) ctx.moveTo(px, py)
        else ctx.lineTo(px, py)
      })
      ctx.closePath()
      ctx.fillStyle = COLOR.targetFill
      ctx.fill()
      ctx.strokeStyle = COLOR.targetEdge
      ctx.lineWidth = 1.6
      ctx.lineJoin = 'round'
      ctx.stroke()
      ctx.fillStyle = COLOR.target
      ctx.font = '11px system-ui, sans-serif'
      ctx.textAlign = 'left'
      ctx.fillText(
        `目标音 ${display} · 说话人凸包 · 面积 ${polygonArea(hull).toFixed(1)} σ²`,
        plot.left + 8,
        plot.top + 14,
      )
    }
  } else if (isCompoundVowel(finalKey)) {
    for (const speaker of file.value?.speakers ?? []) {
      const mapper = mappers.get(speaker.id)
      const vowel = speaker.vowels[finalKey]
      if (!mapper || !vowel) continue
      for (const token of vowel.tokens) drawTrajectory(ctx, mapper, token, speakerColor(speaker.id), xOf, yOf)
    }
    ctx.fillStyle = COLOR.target
    ctx.font = '11px system-ui, sans-serif'
    ctx.textAlign = 'left'
    ctx.fillText(`目标音 ${display} · 复合韵母滑动轨迹（按说话人）`, plot.left + 8, plot.top + 14)
  }
  ctx.restore()
}

/** 复合韵母单条语料轨迹：渐显折线（起点淡、终点实）+ 终点箭头 + 起点圆点 */
function drawTrajectory(
  ctx: CanvasRenderingContext2D,
  mapper: (f1: number, f2: number) => readonly [number, number],
  token: Token,
  color: string,
  xOf: (z2: number) => number,
  yOf: (z1: number) => number,
): void {
  const traj = token.trajectory
  if (!traj || traj.points.length < 2) return
  const points = traj.points.map((p) => {
    const [xF2z, yF1z] = mapper(p.f1, p.f2)
    return { x: xOf(xF2z), y: yOf(yF1z) }
  })

  strokeFadingPolyline(ctx, points, color)

  const start = points[0]!
  ctx.beginPath()
  ctx.arc(start.x, start.y, 2.6, 0, Math.PI * 2)
  ctx.fillStyle = withAlpha(color, 0.85)
  ctx.fill()
}

/** 渐显折线（起点淡、终点实，α 0.3 → 0.95）+ 终点箭头；points 为画布坐标 */
function strokeFadingPolyline(ctx: CanvasRenderingContext2D, points: Array<{ x: number; y: number }>, color: string): void {
  if (points.length < 2) return
  for (let i = 0; i < points.length - 1; i += 1) {
    const alpha = trajectoryAlpha(i, points.length)
    ctx.beginPath()
    ctx.moveTo(points[i]!.x, points[i]!.y)
    ctx.lineTo(points[i + 1]!.x, points[i + 1]!.y)
    ctx.strokeStyle = withAlpha(color, alpha)
    ctx.lineWidth = 2.2
    ctx.lineCap = 'round'
    ctx.stroke()
  }

  const last = points[points.length - 1]!
  const prev = points[points.length - 2]!
  const angle = Math.atan2(last.y - prev.y, last.x - prev.x)
  ctx.beginPath()
  ctx.moveTo(last.x - 7 * Math.cos(angle - 0.45), last.y - 7 * Math.sin(angle - 0.45))
  ctx.lineTo(last.x, last.y)
  ctx.lineTo(last.x - 7 * Math.cos(angle + 0.45), last.y - 7 * Math.sin(angle + 0.45))
  ctx.strokeStyle = color
  ctx.lineWidth = 2.2
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  ctx.stroke()
}

function hasTrajectoryPoints(traj: FormantTrajectory): boolean {
  return (traj.points ?? []).some((p) => p.f1 != null && p.f2 != null)
}

/** z 空间轨迹（用户 / 参考基线）：时间升序，null 帧断线；逐段渐显折线 +
 *  终点箭头，每段起终点叠白晕 + 饱和圆心（与 RealtimeVowelSpace 同款圆点）。 */
function drawZTrajectory(
  ctx: CanvasRenderingContext2D,
  plot: PlotRect,
  traj: FormantTrajectory,
  color: string,
  xOf: (z2: number) => number,
  yOf: (z1: number) => number,
): void {
  ctx.save()
  ctx.beginPath()
  ctx.rect(plot.left, plot.top, plot.width, plot.height)
  ctx.clip()
  for (const run of trajectoryRuns(traj.points ?? [])) {
    const pts = run.map((p) => ({ x: xOf(p.f2 ?? 0), y: yOf(p.f1 ?? 0) }))
    strokeFadingPolyline(ctx, pts, color)
    haloDot(ctx, pts[0]!, color)
    haloDot(ctx, pts[pts.length - 1]!, color)
  }
  ctx.restore()
}

/** 轨迹端点圆点：白色晕圈 + 饱和圆心 + 细白描边（RealtimeVowelSpace 同款） */
function haloDot(ctx: CanvasRenderingContext2D, pt: { x: number; y: number }, color: string): void {
  ctx.beginPath()
  ctx.arc(pt.x, pt.y, 8, 0, Math.PI * 2)
  ctx.fillStyle = COLOR.userHalo
  ctx.fill()
  ctx.beginPath()
  ctx.arc(pt.x, pt.y, 5, 0, Math.PI * 2)
  ctx.fillStyle = color
  ctx.fill()
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.7)'
  ctx.lineWidth = 1
  ctx.stroke()
}

/** 用户点：白色晕圈 + 橙色大点（附 Hz 附注）；越界画边缘空心圆并标注 */
function drawUserPoint(
  ctx: CanvasRenderingContext2D,
  plot: PlotRect,
  userPoint: NonNullable<typeof props.userPoint>,
  xOf: (z2: number) => number,
  yOf: (z1: number) => number,
): void {
  const px = xOf(userPoint.x)
  const py = yOf(userPoint.y)
  if (px < plot.left || px > plot.left + plot.width || py < plot.top || py > plot.top + plot.height) {
    drawOffscreenPoint(ctx, px, py, plot, COLOR.user)
    return
  }
  ctx.beginPath()
  ctx.arc(px, py, 9, 0, Math.PI * 2)
  ctx.fillStyle = COLOR.userHalo
  ctx.fill()
  ctx.beginPath()
  ctx.arc(px, py, 5.5, 0, Math.PI * 2)
  ctx.fillStyle = COLOR.user
  ctx.fill()
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.7)'
  ctx.lineWidth = 1.2
  ctx.stroke()

  if (userPoint.f1Hz != null && userPoint.f2Hz != null) {
    ctx.font = '10.5px system-ui, sans-serif'
    ctx.textAlign = 'center'
    ctx.fillStyle = COLOR.user
    ctx.fillText(`F1 ${Math.round(userPoint.f1Hz)} · F2 ${Math.round(userPoint.f2Hz)} Hz`, px, py + 20)
  }
}

/** 超出视野的当前点在对应边缘显示空心标记（移植原型 renderers/offscreenPoint） */
function drawOffscreenPoint(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  plot: PlotRect,
  color: string,
): void {
  const right = plot.left + plot.width
  const bottom = plot.top + plot.height
  const markerX = Math.min(right - 7, Math.max(plot.left + 7, x))
  const markerY = Math.min(bottom - 7, Math.max(plot.top + 7, y))
  const labelOnRight = markerX < plot.left + plot.width / 2
  ctx.save()
  ctx.strokeStyle = color
  ctx.lineWidth = 2
  ctx.beginPath()
  ctx.arc(markerX, markerY, 5, 0, Math.PI * 2)
  ctx.stroke()
  ctx.font = '12px system-ui, sans-serif'
  ctx.textAlign = labelOnRight ? 'left' : 'right'
  ctx.textBaseline = 'middle'
  ctx.fillStyle = color
  ctx.fillText('超出坐标范围', markerX + (labelOnRight ? 9 : -9), markerY)
  ctx.restore()
}

/* ------------------------------ 生命周期 ------------------------------ */

function redraw(): void {
  readCanvasSize()
  draw()
}

onMounted(() => {
  redraw()
  void loadCorpus()
  if (wrapEl.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(redraw)
    resizeObserver.observe(wrapEl.value)
  }
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
})

watch(
  () => [props.highlightFinal, props.userPoint, props.userTrajectory, props.referenceTrajectory, props.height],
  () => draw(),
)
</script>

<template>
  <div ref="wrapEl" class="lobanov-wrap">
    <canvas ref="canvasEl" role="img" aria-label="参考说话人元音空间（Lobanov 归一化）"></canvas>
  </div>
</template>

<style scoped lang="sass">
.lobanov-wrap
  width: 100%

canvas
  display: block
  width: 100%
</style>
