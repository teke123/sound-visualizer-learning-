<script setup lang="ts">
/**
 * VowelSpaceChart：声学元音空间图（F1–F2 共振峰空间，关卡页左栏参照卡）。
 * Canvas 2D 自绘（不引入新图表库），坐标轴按语音学惯例反转：
 * 横轴 F2 反向（前元音在左）、纵轴 F1 反向（闭/高元音在上）。
 * 内容：普通话单元音参考点（./vowelSpace，任务 02 烘焙的声道几何静态共振峰，
 * 柔光斑 + IPA 标签）与本关目标元音高亮。
 * 首版为静态参考系展示；实时共振峰尾迹为后续可选扩展。
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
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
  type VowelAxisScale,
  type VowelViewRange,
} from './vowelSpace'

const props = withDefaults(
  defineProps<{
    /** 目标韵母键（phonology.final.key）；在参考表内的单元音将被高亮 */
    targetFinal?: string | null
    /** 坐标轴刻度：线性（默认）或对数 */
    scale?: VowelAxisScale
  }>(),
  { targetFinal: null, scale: 'linear' },
)

const wrapEl = ref<HTMLDivElement | null>(null)
const canvasEl = ref<HTMLCanvasElement | null>(null)

const target = ref(vowelRefOfFinal(props.targetFinal))

watch(
  [() => props.targetFinal, () => props.scale],
  ([key]) => {
    target.value = vowelRefOfFinal(key)
    draw()
  },
)

/* ------------------------------ 绘制 ------------------------------ */

/** 配色取自 theme.sass 色板的固定色值（Canvas 不直接读 CSS 变量） */
const COLOR = {
  grid: '#dce8f4',
  frame: '#bfd2f5',
  text: '#7b849f',
  ink: '#1b3149',
  ref: '#9ec7ee',
  refRounded: '#22a7d8',
  refEdge: 'rgba(30, 147, 232, 0.55)',
  target: '#cb3a2e',
  targetSoft: 'rgba(203, 58, 46, 0.16)',
}

const MARGIN = { left: 40, right: 16, top: 26, bottom: 40 }

let cssW = 0
let cssH = 0
let dpr = 1
let resizeObserver: ResizeObserver | null = null

function readCanvasSize(): void {
  const wrap = wrapEl.value
  const canvas = canvasEl.value
  if (!wrap || !canvas) return
  cssW = wrap.clientWidth
  cssH = Math.round(cssW * 0.78)
  canvas.style.height = `${cssH}px`
  dpr = window.devicePixelRatio || 1
  canvas.width = Math.round(cssW * dpr)
  canvas.height = Math.round(cssH * dpr)
}

function draw(): void {
  const canvas = canvasEl.value
  const ctx = canvas?.getContext('2d')
  if (!canvas || !ctx || cssW === 0) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, cssW, cssH)

  const range: VowelViewRange = DEFAULT_VOWEL_VIEW
  const scale = props.scale
  const plot = {
    left: MARGIN.left,
    top: MARGIN.top,
    width: cssW - MARGIN.left - MARGIN.right,
    height: cssH - MARGIN.top - MARGIN.bottom,
  }
  const xOf = (f2: number) => fractionToCanvas(f2ToFraction(f2, range, scale), 0, plot).x
  const yOf = (f1: number) => fractionToCanvas(0, f1ToFraction(f1, range, scale), plot).y

  // 绘图区边框与网格
  ctx.strokeStyle = COLOR.frame
  ctx.lineWidth = 1.2
  ctx.strokeRect(plot.left, plot.top, plot.width, plot.height)
  ctx.strokeStyle = COLOR.grid
  ctx.lineWidth = 1
  ctx.font = '10px system-ui, sans-serif'
  ctx.fillStyle = COLOR.text

  const f1Ticks = scale === 'log' ? logTicks(range.f1Min, range.f1Max) : linearTicks(range.f1Min, range.f1Max, 200)
  const f2Ticks = scale === 'log' ? logTicks(range.f2Min, range.f2Max) : linearTicks(range.f2Min, range.f2Max, 400)
  for (const tick of f1Ticks) {
    const y = yOf(tick)
    ctx.beginPath()
    ctx.moveTo(plot.left, y)
    ctx.lineTo(plot.left + plot.width, y)
    ctx.stroke()
    ctx.textAlign = 'right'
    ctx.fillText(String(tick), plot.left - 5, y + 3)
  }
  for (const tick of f2Ticks) {
    const x = xOf(tick)
    ctx.beginPath()
    ctx.moveTo(x, plot.top)
    ctx.lineTo(x, plot.top + plot.height)
    ctx.stroke()
    ctx.textAlign = 'center'
    ctx.fillText(String(tick), x, plot.top + plot.height + 14)
  }

  // 轴标题（含语音学方向说明）
  ctx.fillStyle = COLOR.text
  ctx.textAlign = 'center'
  ctx.font = '10.5px system-ui, sans-serif'
  ctx.fillText('F2 (Hz) · 舌位前后：左前 → 右后', plot.left + plot.width / 2, cssH - 8)
  ctx.save()
  ctx.translate(12, plot.top + plot.height / 2)
  ctx.rotate(-Math.PI / 2)
  ctx.fillText('F1 (Hz) · 舌位高低：上闭 → 下开', 0, -4)
  ctx.restore()

  // 参考元音：柔光斑 + IPA 标签（目标点最后画，突出显示）
  const drawRef = (ref: (typeof MANDARIN_VOWEL_REFS)[number], isTarget: boolean): void => {
    if (!isInView(ref, range)) return
    const x = xOf(ref.f2Hz)
    const y = yOf(ref.f1Hz)
    const blobColor = isTarget ? COLOR.target : ref.rounded ? COLOR.refRounded : COLOR.ref
    const radius = isTarget ? 16 : 13
    const gradient = ctx.createRadialGradient(x, y, 1, x, y, radius)
    gradient.addColorStop(0, isTarget ? COLOR.targetSoft : `${blobColor}55`)
    gradient.addColorStop(1, 'rgba(255, 255, 255, 0)')
    ctx.fillStyle = gradient
    ctx.beginPath()
    ctx.arc(x, y, radius, 0, Math.PI * 2)
    ctx.fill()

    ctx.fillStyle = blobColor
    ctx.strokeStyle = isTarget ? COLOR.target : COLOR.refEdge
    ctx.lineWidth = isTarget ? 2.4 : 1.2
    ctx.beginPath()
    ctx.arc(x, y, isTarget ? 5 : 3.5, 0, Math.PI * 2)
    ctx.fill()
    ctx.stroke()

    ctx.fillStyle = isTarget ? COLOR.target : COLOR.ink
    ctx.font = isTarget ? '600 13px system-ui, sans-serif' : '12px system-ui, sans-serif'
    ctx.textAlign = 'center'
    ctx.fillText(ref.ipa, x, y - 9)
  }

  for (const ref of MANDARIN_VOWEL_REFS) {
    if (target.value && ref.finalKey === target.value.finalKey) continue
    drawRef(ref, false)
  }
  if (target.value) drawRef(target.value, true)

  // 无目标元音时的提示
  if (!target.value) {
    ctx.fillStyle = COLOR.text
    ctx.font = '11px system-ui, sans-serif'
    ctx.textAlign = 'center'
    ctx.fillText('本关无单元音目标，展示普通话参考元音系', plot.left + plot.width / 2, plot.top + 16)
  }
}

function redraw(): void {
  readCanvasSize()
  draw()
}

onMounted(() => {
  redraw()
  if (wrapEl.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(redraw)
    resizeObserver.observe(wrapEl.value)
  }
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
})
</script>

<template>
  <figure class="vowel-space" aria-label="元音空间（F1-F2 共振峰空间）">
    <div ref="wrapEl" class="canvas-wrap">
      <canvas ref="canvasEl" role="img" aria-label="F1-F2 元音空间图：普通话参考元音与本关目标元音" />
    </div>
    <figcaption class="caption">
      <template v-if="target">
        本关目标元音 <span class="target-ipa">[{{ target.ipa }}]</span>（{{ target.label }}）已高亮：
        <span v-if="target.rounded">圆唇</span><span v-else>展唇</span>，
        F1 ≈ {{ target.f1Hz }} Hz、F2 ≈ {{ target.f2Hz }} Hz（参考点与三维构形同源于声道几何模型，教学示意）。
      </template>
      <template v-else>参考点为声道几何模型（与三维构形同源）的单元音共振峰值（教学示意）。</template>
    </figcaption>
  </figure>
</template>

<style scoped lang="sass">
.vowel-space
  margin: 0
  width: 100%
  max-width: 420px
  margin-inline: auto

.canvas-wrap
  width: 100%

canvas
  display: block
  width: 100%

.caption
  margin: 8px 0 0
  font-size: 12.5px
  color: var(--vs-sub)
  line-height: 1.6

.target-ipa
  font-family: var(--font-ipa)
  font-weight: 600
  color: var(--vs-coffee)
</style>
