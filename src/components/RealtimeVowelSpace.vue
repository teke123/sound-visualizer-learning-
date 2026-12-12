<script setup lang="ts">
/**
 * RealtimeVowelSpace：录音面板的实时元音空间画布（移植自实时声学原型
 * references/vowel-space-prototype 的 src/components/RealtimeVowelSpace.vue）。
 *
 * - 四种坐标空间随时切换：Hz / Bark 差值（逐点换算，取 F3 中值）/ Lobanov z
 *   （本次录音累积现算的临时口径）/ 个人空间（服务端标定的锚点口径 z 分数，
 *   叠加语料 6 元音模板点 + 67% 椭圆与最近元音读数）；已标定时默认进入
 *   个人空间。坐标换算委托 utils/realtimeSpace 的 mapToSpace。
 * - 数据层（demo 同款画法）：约 1 秒渐隐尾迹 + 实时圆点（白色晕圈保证任意
 *   背景可读 + 饱和圆心 + 同色细描边），清晰度不足或静音段置灰；无效帧由
 *   父组件保持末值并让置信度线性衰减；当前点超出视野时在边缘画空心标记。
 * - 录音中每帧重绘（尾迹渐隐需要动画循环）；停止后定格整段轨迹（按新近度
 *   渐显的彗尾），切空间可回看同一录音在其他空间的位置。
 * - 参考系皮肤沿用主项目清透蓝色板（与原型 grid 风格同一套色值）。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { VOWEL_CLARITY_GATE } from '@/utils/formantEstimator'
import {
  REALTIME_SPACE_INFO,
  REALTIME_SPACES,
  REALTIME_TRAIL_MS,
  REALTIME_VIEWS,
  mapToSpace,
  type LobanovStats,
  type PersonalLobanovStats,
  type RealtimeFrame,
  type RealtimeSpaceId,
} from '@/utils/realtimeSpace'
import { nearestTemplate, relaxLabels, tickLabel, niceTicks, type LabelBox, type TemplateMatch, type VowelTemplatePoint } from '@/utils/vowelSpaceStats'
import { MANDARIN_VOWEL_REFS, f1ToFraction, f2ToFraction, fractionToCanvas, type VowelViewRange } from '@/renderers/vowelSpace'

const props = withDefaults(
  defineProps<{
    /** 录音全程的渐隐尾迹帧（父组件持有并逐帧追加，数组身份稳定） */
    frames: RealtimeFrame[]
    /** 最新一帧（静音超时后为 null，实时圆点随之隐藏） */
    current: RealtimeFrame | null
    /** 本次录音累积的 Lobanov 统计（lobanov 空间用） */
    stats: LobanovStats
    /** 录音进行中；false 时定格整段轨迹回看 */
    active: boolean
    /** 个人标定统计量（服务端 vowelSpaceGlobal；未标定时个人空间不定位） */
    personal: PersonalLobanovStats | null
    /** 语料 z 空间元音模板（personalLobanov 参考图层） */
    templates?: VowelTemplatePoint[]
    /** 画布 CSS 高度（px） */
    height?: number
  }>(),
  { templates: () => [], height: 320 },
)

/** 实时点配色：有声 = 蓝（与品牌选中高亮同族），置信不足 = 灰 */
const LIVE_COLOR = '#2563eb'
const GRAY_COLOR = '#9ca3af'

/** 皮肤：与主项目清透蓝主题同族的坐标纸色板 */
const GRID_SKIN = {
  grid: '#dce8f4',
  frame: '#bfd2f5',
  text: '#7b849f',
  ink: '#1b3149',
  ref: '#9ec7ee',
  refRounded: '#22a7d8',
  refEdge: 'rgba(30, 147, 232, 0.55)',
} as const

const MARGIN = { left: 46, right: 18, top: 26, bottom: 46 }

/** Hz 空间参考光斑：主项目烘焙的普通话单元音参考点（与原型 REALTIME_REFS 同源） */
const REF_POINTS = MANDARIN_VOWEL_REFS.map((ref) => ({ label: ref.ipa, x: ref.f2Hz, y: ref.f1Hz, rounded: ref.rounded }))

/* ------------------------------ 空间切换 ------------------------------ */

const space = ref<RealtimeSpaceId>('hz')
/** 用户手动选过空间后，标定数据就绪不再自动切换 */
const spaceTouched = ref(false)

function selectSpace(id: RealtimeSpaceId): void {
  spaceTouched.value = true
  space.value = id
}

/** 已标定时默认进入个人空间（demo 同款默认口径） */
watch(
  () => props.personal,
  (personal) => {
    if (spaceTouched.value || !personal || personal.std1 < 1e-9 || personal.std2 < 1e-9) return
    space.value = 'personalLobanov'
  },
  { immediate: true },
)

const spaceInfo = computed(() => REALTIME_SPACE_INFO[space.value])

/** 实时状态：静音（无输出帧）/ 置信不足（低于清晰度门限）/ 有声；定格显示回看 */
const liveState = computed<'silent' | 'low' | 'voiced'>(() => {
  if (!props.current) return 'silent'
  return props.current.clarity >= VOWEL_CLARITY_GATE ? 'voiced' : 'low'
})
const stateText = computed(() => {
  if (!props.active) return '已定格'
  return liveState.value === 'voiced' ? '有声' : liveState.value === 'low' ? '置信不足' : '静音'
})

/** 个人空间的最近元音反馈（其他空间为 null） */
const nearest = computed<TemplateMatch | null>(() => {
  if (space.value !== 'personalLobanov' || !props.current) return null
  const pos = mapToSpace('personalLobanov', props.current.f1Hz, props.current.f2Hz, props.current.f3Hz, {
    stats: props.stats,
    personal: props.personal,
  })
  if (!pos) return null
  return nearestTemplate({ templates: props.templates }, pos[0], pos[1])
})

const mappingContext = computed(() => ({ stats: props.stats, personal: props.personal }))

/* ------------------------------ 画布尺寸与动画循环 ------------------------------ */

const wrapEl = ref<HTMLDivElement | null>(null)
const canvasEl = ref<HTMLCanvasElement | null>(null)

let cssW = 0
let cssH = 0
let dpr = 1
let resizeObserver: ResizeObserver | null = null
let rafHandle = 0

function readCanvasSize(): boolean {
  const wrap = wrapEl.value
  const canvas = canvasEl.value
  if (!wrap || !canvas || wrap.clientWidth === 0) return false
  cssW = wrap.clientWidth
  cssH = props.height
  dpr = window.devicePixelRatio || 1
  const pw = Math.round(cssW * dpr)
  const ph = Math.round(cssH * dpr)
  if (canvas.width !== pw || canvas.height !== ph) {
    canvas.width = pw
    canvas.height = ph
    canvas.style.height = `${cssH}px`
    return true
  }
  return false
}

interface PlotRect {
  left: number
  top: number
  width: number
  height: number
}

function currentPlot(): PlotRect {
  return {
    left: MARGIN.left,
    top: MARGIN.top,
    width: Math.max(20, cssW - MARGIN.left - MARGIN.right),
    height: Math.max(20, cssH - MARGIN.top - MARGIN.bottom),
  }
}

function tick(): void {
  readCanvasSize()
  draw()
  rafHandle = requestAnimationFrame(tick)
}

/** 录音中跑动画循环（渐隐需要）；定格后静态重绘一次即可 */
watch(
  () => props.active,
  (active) => {
    if (active) {
      if (rafHandle === 0) rafHandle = requestAnimationFrame(tick)
    } else {
      if (rafHandle !== 0) cancelAnimationFrame(rafHandle)
      rafHandle = 0
      draw()
    }
  },
  { immediate: true },
)

// 定格状态下切换空间 / 模板就绪 / 帧排空时重绘
watch([space, () => props.templates, () => props.current, () => props.frames.length], () => {
  if (!props.active) draw()
})

onMounted(() => {
  readCanvasSize()
  if (!props.active) draw()
  if (wrapEl.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => readCanvasSize())
    resizeObserver.observe(wrapEl.value)
  }
})

onBeforeUnmount(() => {
  if (rafHandle !== 0) cancelAnimationFrame(rafHandle)
  rafHandle = 0
  resizeObserver?.disconnect()
  resizeObserver = null
})

/* ------------------------------ 绘制 ------------------------------ */

interface Mapping {
  xOf: (xValue: number) => number
  yOf: (yValue: number) => number
}

function draw(): void {
  const canvas = canvasEl.value
  const ctx = canvas?.getContext('2d')
  if (!canvas || !ctx || cssW === 0) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, cssW, cssH)

  const info = REALTIME_SPACE_INFO[space.value]
  const view: VowelViewRange = REALTIME_VIEWS[space.value]
  const plot = currentPlot()
  const refs = info.refsOn ? REF_POINTS : []

  const mapping = drawGridBackdrop(ctx, plot, view, info.xLabel, info.yLabel, info.tickSpace, refs)
  if (props.templates.length > 0) drawTemplateLayer(ctx, mapping, plot)
  drawRealtimeLayer(ctx, mapping, plot, performance.now())
}

/** grid 风格背景：坐标纸网格 + 刻度 + 轴标题 + 参考柔光斑（demo 同款画法） */
function drawGridBackdrop(
  ctx: CanvasRenderingContext2D,
  plot: PlotRect,
  view: VowelViewRange,
  xLabel: string,
  yLabel: string,
  tickSpace: 'hz' | 'normalized',
  refs: ReadonlyArray<{ label: string; x: number; y: number; rounded: boolean }>,
): Mapping {
  const xOf = (xValue: number) => fractionToCanvas(f2ToFraction(xValue, view, 'linear'), 0, plot).x
  const yOf = (yValue: number) => fractionToCanvas(0, f1ToFraction(yValue, view, 'linear'), plot).y

  ctx.strokeStyle = GRID_SKIN.frame
  ctx.lineWidth = 1.2
  ctx.strokeRect(plot.left, plot.top, plot.width, plot.height)

  ctx.strokeStyle = GRID_SKIN.grid
  ctx.lineWidth = 1
  ctx.font = '10px ui-monospace, Consolas, monospace'
  ctx.fillStyle = GRID_SKIN.text
  for (const tickValue of niceTicks(view.f1Min, view.f1Max, 5)) {
    const y = yOf(tickValue)
    ctx.beginPath()
    ctx.moveTo(plot.left, y)
    ctx.lineTo(plot.left + plot.width, y)
    ctx.stroke()
    ctx.textAlign = 'right'
    ctx.fillText(tickLabel(tickValue, tickSpace), plot.left - 5, y + 3)
  }
  for (const tickValue of niceTicks(view.f2Min, view.f2Max, 6)) {
    const x = xOf(tickValue)
    ctx.beginPath()
    ctx.moveTo(x, plot.top)
    ctx.lineTo(x, plot.top + plot.height)
    ctx.stroke()
    ctx.textAlign = 'center'
    ctx.fillText(tickLabel(tickValue, tickSpace), x, plot.top + plot.height + 14)
  }

  ctx.fillStyle = GRID_SKIN.text
  ctx.font = '10.5px system-ui, sans-serif'
  ctx.textAlign = 'center'
  ctx.fillText(xLabel, plot.left + plot.width / 2, cssH - 8)
  ctx.save()
  ctx.translate(12, plot.top + plot.height / 2)
  ctx.rotate(-Math.PI / 2)
  ctx.fillText(yLabel, 0, -4)
  ctx.restore()

  // 参考柔光斑 + IPA 标签（带防碰撞），与原型 grid 风格同画法
  if (refs.length > 0) {
    const boxes: Array<LabelBox & { ref: (typeof refs)[number] }> = []
    for (const ref of refs) {
      if (ref.x < view.f2Min || ref.x > view.f2Max || ref.y < view.f1Min || ref.y > view.f1Max) continue
      const x = xOf(ref.x)
      const y = yOf(ref.y)
      const blobColor = ref.rounded ? GRID_SKIN.refRounded : GRID_SKIN.ref
      const gradient = ctx.createRadialGradient(x, y, 1, x, y, 13)
      gradient.addColorStop(0, `${blobColor}55`)
      gradient.addColorStop(1, 'rgba(255, 255, 255, 0)')
      ctx.fillStyle = gradient
      ctx.beginPath()
      ctx.arc(x, y, 13, 0, Math.PI * 2)
      ctx.fill()

      ctx.fillStyle = blobColor
      ctx.strokeStyle = GRID_SKIN.refEdge
      ctx.lineWidth = 1.2
      ctx.beginPath()
      ctx.arc(x, y, 3.5, 0, Math.PI * 2)
      ctx.fill()
      ctx.stroke()

      ctx.font = ref.label.length > 2 ? '600 10.5px system-ui, sans-serif' : '12px system-ui, sans-serif'
      boxes.push({
        ref,
        cx: x,
        cy: y,
        lx: x,
        ly: y - 9,
        halfW: Math.max(6, ctx.measureText(ref.label).width / 2 + 1.5),
        halfH: 7,
      })
    }
    if (boxes.length > 0) {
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
          ctx.arc(box.cx, box.cy, 1.5, 0, Math.PI * 2)
          ctx.fillStyle = GRID_SKIN.ink
          ctx.globalAlpha = 0.45
          ctx.fill()
          ctx.globalAlpha = 1
        }
        ctx.font = box.ref.label.length > 2 ? '600 10.5px system-ui, sans-serif' : '12px system-ui, sans-serif'
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.85)'
        ctx.lineWidth = 2.6
        ctx.strokeText(box.ref.label, box.lx, box.ly)
        ctx.fillStyle = GRID_SKIN.ink
        ctx.fillText(box.ref.label, box.lx, box.ly)
      }
      ctx.textBaseline = 'alphabetic'
    }
  }
  return { xOf, yOf }
}

/** 个人空间参考图层：67% 置信椭圆（细描边闭合曲线）+ 模板点（空心点 + 标签） */
function drawTemplateLayer(
  ctx: CanvasRenderingContext2D,
  mapping: Mapping,
  plot: PlotRect,
): void {
  ctx.save()
  ctx.beginPath()
  ctx.rect(plot.left, plot.top, plot.width, plot.height)
  ctx.clip()

  ctx.strokeStyle = 'rgba(30, 147, 232, 0.35)'
  ctx.lineWidth = 1.2
  for (const template of props.templates) {
    const ellipse = template.ellipse
    if (ellipse.length === 0) continue
    ctx.beginPath()
    for (let i = 0; i < ellipse.length; i += 1) {
      const x = mapping.xOf(ellipse[i]![0])
      const y = mapping.yOf(ellipse[i]![1])
      if (i === 0) ctx.moveTo(x, y)
      else ctx.lineTo(x, y)
    }
    ctx.closePath()
    ctx.stroke()
  }

  for (const template of props.templates) {
    const x = mapping.xOf(template.x)
    const y = mapping.yOf(template.y)
    if (x < plot.left || x > plot.left + plot.width || y < plot.top || y > plot.top + plot.height) continue
    ctx.beginPath()
    ctx.arc(x, y, 4, 0, Math.PI * 2)
    ctx.fillStyle = 'rgba(255, 255, 255, 0.85)'
    ctx.fill()
    ctx.strokeStyle = GRID_SKIN.refEdge
    ctx.lineWidth = 1.4
    ctx.stroke()

    ctx.font = '600 11.5px system-ui, sans-serif'
    ctx.textAlign = 'center'
    ctx.lineJoin = 'round'
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.85)'
    ctx.lineWidth = 2.6
    ctx.strokeText(template.label, x, y - 8)
    ctx.fillStyle = GRID_SKIN.ink
    ctx.fillText(template.label, x, y - 8)
  }
  ctx.restore()
}

/** 数据层：渐隐尾迹 + 实时圆点（demo 同款：白色晕圈 + 饱和圆心 + 同色描边） */
function drawRealtimeLayer(
  ctx: CanvasRenderingContext2D,
  mapping: Mapping,
  plot: PlotRect,
  now: number,
): void {
  ctx.save()
  ctx.beginPath()
  ctx.rect(plot.left, plot.top, plot.width, plot.height)
  ctx.clip()

  const total = props.frames.length
  for (let i = 0; i < total; i += 1) {
    const frame = props.frames[i]!
    let alpha: number
    if (props.active) {
      const age = now - frame.wallMs
      if (age >= REALTIME_TRAIL_MS) continue
      alpha = 0.7 * (1 - age / REALTIME_TRAIL_MS)
    } else {
      // 定格整段回看：按新近度渐显的彗尾（与录音画布定格画法同口径）
      alpha = 0.12 + 0.55 * ((i + 1) / total)
    }
    const pos = mapToSpace(space.value, frame.f1Hz, frame.f2Hz, frame.f3Hz, mappingContext.value)
    if (!pos) continue
    const x = mapping.xOf(pos[0])
    const y = mapping.yOf(pos[1])
    if (x < plot.left || x > plot.left + plot.width || y < plot.top || y > plot.top + plot.height) continue
    const color = frame.clarity >= VOWEL_CLARITY_GATE ? LIVE_COLOR : GRAY_COLOR
    ctx.beginPath()
    ctx.arc(x, y, 3.2, 0, Math.PI * 2)
    ctx.fillStyle = withAlpha(color, alpha)
    ctx.fill()
  }

  const uncalibrated = space.value === 'personalLobanov' && !props.personal
  if (props.current) {
    const pos = mapToSpace(space.value, props.current.f1Hz, props.current.f2Hz, props.current.f3Hz, mappingContext.value)
    if (pos) {
      const x = mapping.xOf(pos[0])
      const y = mapping.yOf(pos[1])
      const confident = props.current.clarity >= VOWEL_CLARITY_GATE
      if (drawOffscreenPoint(ctx, x, y, plot, confident ? LIVE_COLOR : GRAY_COLOR)) {
        ctx.restore()
        return
      }
      // 白色晕圈保证任意背景上的可读性（demo 同款圆点样式）
      ctx.beginPath()
      ctx.arc(x, y, 10, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(255, 255, 255, 0.9)'
      ctx.fill()
      ctx.beginPath()
      ctx.arc(x, y, 5.5, 0, Math.PI * 2)
      ctx.fillStyle = confident ? LIVE_COLOR : GRAY_COLOR
      ctx.fill()
      ctx.strokeStyle = confident ? 'rgba(37, 99, 235, 0.5)' : 'rgba(156, 163, 175, 0.6)'
      ctx.lineWidth = 1.4
      ctx.stroke()
    } else if (uncalibrated) {
      drawEmptyHint(ctx, plot)
    }
  } else if (total === 0) {
    drawEmptyHint(ctx, plot)
  }

  ctx.restore()
}

/** 空态提示：个人空间未标定 / 尚未发声 / 本次未录到有效元音 */
function drawEmptyHint(ctx: CanvasRenderingContext2D, plot: PlotRect): void {
  ctx.fillStyle = GRID_SKIN.text
  ctx.font = '12px system-ui, sans-serif'
  ctx.textAlign = 'center'
  const emptyText =
    space.value === 'personalLobanov' && !props.personal
      ? '个人空间尚未标定：完成 a/i/u/ü 标定后可用'
      : props.active
        ? '对着麦克风发音，发音点会落到对应的参考光斑附近'
        : '本次未录到有效元音'
  ctx.fillText(emptyText, plot.left + plot.width / 2, plot.top + plot.height / 2)
}

/** 超出视野的当前点在对应边缘显示空心标记（移植自原型 renderers/offscreenPoint） */
function drawOffscreenPoint(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  plot: PlotRect,
  color: string,
): boolean {
  const { left, top, width, height } = plot
  const right = left + width
  const bottom = top + height
  if (x >= left && x <= right && y >= top && y <= bottom) return false

  const markerX = Math.min(right - 7, Math.max(left + 7, x))
  const markerY = Math.min(bottom - 7, Math.max(top + 7, y))
  const labelOnRight = markerX < left + width / 2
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
  return true
}

function withAlpha(hex: string, alpha: number): string {
  const value = hex.replace('#', '')
  const r = parseInt(value.slice(0, 2), 16)
  const g = parseInt(value.slice(2, 4), 16)
  const b = parseInt(value.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

const ariaLabel = computed(() =>
  props.active
    ? `实时元音空间（${spaceInfo.value.label}）：当前发音点位置`
    : `刚才录音的元音空间轨迹（${spaceInfo.value.label}，已定格）`,
)
</script>

<template>
  <div ref="wrapEl" class="rt-vs">
    <div class="rt-vs-bar">
      <div class="rt-vs-chips">
        <button
          v-for="id in REALTIME_SPACES"
          :key="id"
          type="button"
          class="vs-chip rt-vs-chip"
          :class="{ 'is-on': space === id }"
          :aria-pressed="space === id"
          @click="selectSpace(id)"
        >
          {{ REALTIME_SPACE_INFO[id].label }}
        </button>
      </div>
      <span class="rt-vs-state" :class="active ? `is-${liveState}` : 'is-frozen'">{{ stateText }}</span>
    </div>
    <canvas ref="canvasEl" role="img" :aria-label="ariaLabel" />
    <p class="rt-vs-note">
      {{ spaceInfo.note }}
      <span v-if="nearest" class="rt-vs-near">最近元音 {{ nearest.label }} · 偏差 {{ nearest.distSigma.toFixed(1) }}σ</span>
    </p>
  </div>
</template>

<style scoped lang="sass">
.rt-vs
  width: 100%

.rt-vs-bar
  display: flex
  align-items: center
  justify-content: space-between
  gap: 8px
  margin-bottom: 8px
  flex-wrap: wrap

.rt-vs-chips
  display: flex
  flex-wrap: wrap
  gap: 6px

/* 紧凑化主题圆角片：仅缩小尺寸，配色沿用全局 .vs-chip */
.rt-vs-chip
  height: 28px
  padding: 0 12px
  font-size: 12px

.rt-vs-state
  font-size: 12px
  border-radius: 999px
  padding: 2px 12px
  border: 1px solid var(--vs-line)
  color: var(--vs-mute)
  background: var(--vs-card)
  font-variant-numeric: tabular-nums
  &.is-voiced
    color: var(--vs-green-d)
    border-color: var(--vs-green-line)
    background: var(--vs-green-soft)
  &.is-low
    color: var(--vs-amber-ink)
    border-color: transparent
    background: var(--vs-amber-soft)
  &.is-frozen
    color: var(--vs-sub)
    background: var(--vs-soft)

.rt-vs canvas
  display: block
  width: 100%
  background: var(--vs-card)
  border: 1px solid var(--vs-line)
  border-radius: 8px

.rt-vs-note
  margin: 6px 0 0
  font-size: 12px
  color: var(--vs-mute)

.rt-vs-near
  margin-left: 8px
  color: var(--vs-brand-d)
  font-weight: 600
</style>
