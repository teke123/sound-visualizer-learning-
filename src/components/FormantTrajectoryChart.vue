<script setup lang="ts">
/**
 * FormantTrajectoryChart：F1–F4 共振峰轨迹图（Canvas 2D，四个纵向堆叠面板）。
 *
 * 移植自原型 references/vowel-space-prototype 的同名组件，裁剪了快速追踪
 * 算法叠加、说话人轨迹叠加与开关项：只画「语料参考带 + 本次轨迹」。
 *
 * - 参考带：mean ± 1sd 填充带 + 均值线（21 点，横轴 0–100% 均分）。
 *   z 模式用 meanZ/sdZ；Hz 模式用 meanHz/sdHz（语料只有 F1–F3 的 Hz 曲线，
 *   F4 面板只画本次轨迹）。
 * - 本次轨迹：frames 为真实时间戳帧（后端 Praat 轨迹或实时追踪帧），
 *   归一化时逐共振峰做 (Hz − μ)/σ（anchors 缺失时按 Hz 显示并提示）；
 *   null 帧断线；live 时末点画圆点标记当前进度。
 * - 横轴映射：发音中（live）用语料中位时长预估；结束后按本次首末有效帧对齐。
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { FormantTrajectoryFrame } from '@/api'
import type { FourFormantAnchorStats } from '@/utils/personalSpace'
import type { FormantZSeries } from '@/data/corpus'

/** 语料参考曲线（z 分数序列 + Hz 序列 + 中位时长） */
interface TrajectoryReference {
  meanZ: FormantZSeries
  sdZ: FormantZSeries
  /** Hz 域参考曲线（语料只有 F1–F3；Hz 模式画参考带用） */
  meanHz: Array<ReadonlyArray<number>>
  sdHz: Array<ReadonlyArray<number>>
  /** 语料中位时长（秒；live 横轴预估用） */
  durationSeconds: number
}

const props = withDefaults(
  defineProps<{
    /** 语料参考曲线（z 分数序列）；null 时只画本次轨迹 */
    reference: TrajectoryReference | null
    /** 本次轨迹帧（真实时间戳；null 帧断线） */
    frames: ReadonlyArray<FormantTrajectoryFrame | null>
    /** 个人锚点 μ/σ（归一化用）；缺失时按 Hz 显示 */
    anchors: FourFormantAnchorStats | null
    /** 录音中：横轴用语料中位时长预估，末点画圆点 */
    live?: boolean
    /** true = 画 z 分数（需 anchors）；false = 画 Hz */
    normalized?: boolean
    /** 画布 CSS 高度（px） */
    height?: number
  }>(),
  { live: false, normalized: false, height: 440 },
)

const canvasEl = ref<HTMLCanvasElement | null>(null)

/** 四个面板的 Hz 域显示范围（z 域按数据自适应） */
const panels = [
  { field: 'f1Hz', label: 'F1', min: 0, step: 400 },
  { field: 'f2Hz', label: 'F2', min: 0, step: 900 },
  { field: 'f3Hz', label: 'F3', min: 800, step: 1000 },
  { field: 'f4Hz', label: 'F4', min: 1600, step: 1000 },
] as const

/** 配色（与项目蓝系主题一致；「我的数据」用品牌红） */
const COLOR = {
  grid: '#dce8f4',
  text: '#7b849f',
  band: 'rgba(30, 147, 232, 0.12)',
  mean: '#1e93e8',
  track: '#cb3a2e',
} as const

let cssW = 0
let cssH = 0
let dpr = 1
let resizeObserver: ResizeObserver | null = null

function readCanvasSize(): void {
  const canvas = canvasEl.value
  if (!canvas) return
  cssW = canvas.clientWidth || canvas.parentElement?.clientWidth || 0
  cssH = props.height
  canvas.style.height = `${cssH}px`
  dpr = window.devicePixelRatio || 1
  canvas.width = Math.round(cssW * dpr)
  canvas.height = Math.round(cssH * dpr)
}

function draw(): void {
  const canvas = canvasEl.value
  const ctx = canvas?.getContext('2d')
  if (!canvas || !ctx || cssW < 100 || cssH < 100) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, cssW, cssH)

  const left = 50
  const right = cssW - 18
  const gap = 30
  const panelHeight = (cssH - 48 - (panels.length - 1) * gap) / panels.length
  const x = (progress: number) => left + progress * (right - left)

  // 归一化需要锚点统计；缺失时内部回落 Hz（父级另行给出说明文案）
  const zAxis = props.normalized && props.anchors !== null
  const anchors = props.anchors
  const validFrames = props.frames.filter((frame) => frame !== null)
  // 发音结束前用语料时长预估横轴；结束后按本次首末有效帧对齐（原型口径）
  const start = validFrames[0]?.t ?? 0
  const end = validFrames.at(-1)?.t ?? 0
  const span = validFrames.length > 0 ? end - start : 0
  const duration = props.live ? Math.max(span, props.reference?.durationSeconds ?? 0) : span

  ctx.font = '12px system-ui, sans-serif'
  ctx.textBaseline = 'middle'
  panels.forEach(({ field, label, min: minHz, step: hzStep }, index) => {
    const top = 22 + index * (panelHeight + gap)
    const bottom = top + panelHeight
    const formant = (index + 1) as 1 | 2 | 3 | 4
    const means = (zAxis ? props.reference?.meanZ : props.reference?.meanHz)?.[index] ?? []
    const deviations = (zAxis ? props.reference?.sdZ : props.reference?.sdHz)?.[index] ?? []
    const referencePoints = means.map((mean, i) => {
      const sd = deviations[i]
      return mean == null || sd == null ? null : { mean, low: mean - sd, high: mean + sd }
    })
    const toPlotValue = (frame: FormantTrajectoryFrame | null): number | null => {
      const hz = frame?.[field]
      if (!frame || hz == null) return null
      if (!zAxis) return hz
      return (hz - anchors![`mean${formant}`]) / anchors![`std${formant}`]
    }
    const trackValues = props.frames.map(toPlotValue)

    // 纵轴范围：z 域覆盖参考带与本次轨迹后对称展开；Hz 域按面板固定
    const extent: number[] = []
    for (const point of referencePoints) {
      if (point) extent.push(point.low, point.high)
    }
    for (const value of trackValues) {
      if (value !== null) extent.push(value)
    }
    const step = zAxis ? Math.ceil(Math.max(3, ...extent.map(Math.abs))) / 2 : hzStep
    const min = zAxis ? -2 * step : minHz
    const y = (value: number) => bottom - ((value - min) / (4 * step)) * panelHeight
    const sampleX = (i: number) => x(i / Math.max(1, means.length - 1))

    ctx.fillStyle = COLOR.text
    ctx.textAlign = 'left'
    ctx.fillText(`${label}（${zAxis ? 'z 分数' : 'Hz'}）`, left, top - 12)
    ctx.strokeStyle = COLOR.grid
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.textAlign = 'right'
    for (let tick = 0; tick <= 4; tick += 1) {
      const value = min + tick * step
      ctx.moveTo(left, y(value))
      ctx.lineTo(right, y(value))
      ctx.fillText(zAxis ? String(Math.round(value * 10) / 10) : String(value), left - 8, y(value))
    }
    ctx.textAlign = 'center'
    for (let tick = 0; tick <= 4; tick += 1) {
      const position = x(tick / 4)
      ctx.moveTo(position, top)
      ctx.lineTo(position, bottom)
      if (index === panels.length - 1) ctx.fillText(`${tick * 25}%`, position, bottom + 14)
    }
    ctx.stroke()

    ctx.save()
    ctx.beginPath()
    ctx.rect(left - 3, top, right - left + 6, panelHeight)
    ctx.clip()

    // 参考带（mean ± 1sd 填充）+ 均值线
    if (referencePoints.length > 0) {
      let startIndex = 0
      while (startIndex < referencePoints.length) {
        if (!referencePoints[startIndex]) {
          startIndex += 1
          continue
        }
        let stopIndex = startIndex + 1
        while (referencePoints[stopIndex]) stopIndex += 1
        ctx.beginPath()
        for (let i = startIndex; i < stopIndex; i += 1) ctx.lineTo(sampleX(i), y(referencePoints[i]!.high))
        for (let i = stopIndex - 1; i >= startIndex; i -= 1) ctx.lineTo(sampleX(i), y(referencePoints[i]!.low))
        ctx.closePath()
        ctx.fillStyle = COLOR.band
        ctx.fill()
        startIndex = stopIndex
      }
      ctx.strokeStyle = COLOR.mean
      ctx.lineWidth = 2
      ctx.beginPath()
      let connected = false
      referencePoints.forEach((point, i) => {
        if (!point) {
          connected = false
          return
        }
        if (connected) ctx.lineTo(sampleX(i), y(point.mean))
        else ctx.moveTo(sampleX(i), y(point.mean))
        connected = true
      })
      ctx.stroke()
    }

    // 本次轨迹：null 帧断线；live 时末点画圆点
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.beginPath()
    ctx.lineWidth = 2.5
    ctx.strokeStyle = COLOR.track
    let connected = false
    let lastX = 0
    let lastY = 0
    let hasPoint = false
    for (let i = 0; i < trackValues.length; i += 1) {
      const value = trackValues[i]
      if (value == null) {
        connected = false
        continue
      }
      const pointX = x(duration > 0 ? (props.frames[i]!.t - start) / duration : 0)
      const pointY = y(value)
      if (connected) ctx.lineTo(pointX, pointY)
      else ctx.moveTo(pointX, pointY)
      lastX = pointX
      lastY = pointY
      hasPoint = true
      connected = true
    }
    ctx.stroke()
    if (props.live && hasPoint) {
      ctx.beginPath()
      ctx.arc(lastX, lastY, 3, 0, 2 * Math.PI)
      ctx.fillStyle = COLOR.track
      ctx.fill()
    }
    ctx.restore()
  })

  // 归一化请求了但锚点缺失：右上角一行提示（内部回落 Hz 的说明）
  if (props.normalized && !zAxis) {
    ctx.fillStyle = COLOR.text
    ctx.font = '11px system-ui, sans-serif'
    ctx.textAlign = 'right'
    ctx.fillText('未提供个人锚点统计：按 Hz 显示', cssW - 18, 10)
  }
}

function redraw(): void {
  readCanvasSize()
  draw()
}

onMounted(() => {
  redraw()
  if (canvasEl.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(redraw)
    resizeObserver.observe(canvasEl.value.parentElement ?? canvasEl.value)
  }
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
})

watch(
  () => [props.reference, props.frames, props.anchors, props.live, props.normalized, props.height],
  () => draw(),
)
</script>

<template>
  <div class="trajectory-wrap">
    <canvas ref="canvasEl" role="img" :aria-label="normalized ? 'F1–F4 的 z 分数随发音进度的轨迹' : 'F1–F4 的频率随发音进度的轨迹（Hz）'"></canvas>
    <p class="axis-label">发音进度</p>
  </div>
</template>

<style scoped lang="sass">
.trajectory-wrap
  width: 100%

canvas
  display: block
  width: 100%

.axis-label
  margin: 2px 0 0
  padding-left: 32px
  text-align: center
  font-size: 12px
  color: var(--vs-mute)
</style>
