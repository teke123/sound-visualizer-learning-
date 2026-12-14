<script setup lang="ts">
/**
 * CalibrationVowelMap：标定元音空间图（渐进式建模画布）。
 * 从第一个元音第 1 条录音起始终显示：无已采纳数据时为默认大范围
 * （DEFAULT_VOWEL_VIEW），此后视野拟合「所有已采纳点 ∪ 当前元音阈值
 * 参照框」，随新点/新元音加入平滑扩张或收拢（requestAnimationFrame
 * 缓出插值，首次挂载直接落位不播动画）。已标定元音的锚点不随换任务
 * 消失：当前元音 = 绿色叉丝 + 阈值虚线框 + 实时读数点，其它元音 =
 * 实心点 + 拼音标签；待决断条目画琥珀色空心点。
 * 坐标投影与视野拟合见 features/calibrationMap.ts（纯函数，单测覆盖）。
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { CalibrationVowelProgress } from '@/api'
import type { VowelViewRange } from '@/renderers/vowelSpace'
import type { LiveVowelReading } from '@/features/calibration'
import { buildCalibrationMap, fitCalibrationView } from '@/features/calibrationMap'

const props = withDefaults(defineProps<{
  /** 会话全部元音进度（含各条测量与中位数） */
  vowels: CalibrationVowelProgress[]
  /** 当前任务元音（null = 静态总览：短文任务或标定完成） */
  currentVowelKey: string | null
  /** 实时读数（定格读数沿用最后一帧；短文任务传 null） */
  live?: LiveVowelReading | null
  /** 待决断条目的本次测量 */
  pending?: { f1: number; f2: number } | null
  ariaLabel?: string
}>(), {
  live: null,
  pending: null,
  ariaLabel: '元音空间标定图',
})

const MAP_W = 320
const MAP_H = 220
/** 视野过渡时长（缓出插值） */
const ANIMATE_MS = 350

/** 目标视野随会话进度与当前任务重算 */
const targetView = computed(() => fitCalibrationView(props.vowels, props.currentVowelKey))

/** 当前动画视野（挂载时直接等于目标，不播动画） */
const view = ref<VowelViewRange>(targetView.value)
let rafId = 0

watch(targetView, (target) => {
  cancelAnimationFrame(rafId)
  const from = { ...view.value }
  const startAt = performance.now()
  const easeOut = (t: number): number => 1 - (1 - t) ** 3
  const step = (now: number): void => {
    const t = Math.min(1, (now - startAt) / ANIMATE_MS)
    const k = easeOut(t)
    view.value = {
      f1Min: from.f1Min + (target.f1Min - from.f1Min) * k,
      f1Max: from.f1Max + (target.f1Max - from.f1Max) * k,
      f2Min: from.f2Min + (target.f2Min - from.f2Min) * k,
      f2Max: from.f2Max + (target.f2Max - from.f2Max) * k,
    }
    if (t < 1) rafId = requestAnimationFrame(step)
  }
  rafId = requestAnimationFrame(step)
})

onBeforeUnmount(() => cancelAnimationFrame(rafId))

const layout = computed(() => buildCalibrationMap({
  vowels: props.vowels,
  currentVowelKey: props.currentVowelKey,
  live: props.live,
  pending: props.pending,
  view: view.value,
  width: MAP_W,
  height: MAP_H,
}))

/** 其它元音锚点的标签位置：靠右缘时文字改左置，避免溢出画布 */
const anchorLabels = computed(() => layout.value.anchors
  .filter((a) => !a.current)
  .map((a) => ({
    ...a,
    nearRight: a.x > MAP_W - 42,
  })))

const viewText = computed(() => {
  const v = view.value
  return `F1 ${Math.round(v.f1Min)}–${Math.round(v.f1Max)} Hz · F2 ${Math.round(v.f2Min)}–${Math.round(v.f2Max)} Hz`
})
</script>

<template>
  <div class="cal-map">
    <svg
      :width="MAP_W"
      :height="MAP_H"
      :viewBox="`0 0 ${MAP_W} ${MAP_H}`"
      class="cal-map-svg"
      role="img"
      :aria-label="ariaLabel"
    >
      <rect
        v-if="layout.passBox"
        class="pass-box"
        :x="layout.passBox.x"
        :y="layout.passBox.y"
        :width="layout.passBox.w"
        :height="layout.passBox.h"
      />
      <circle
        v-for="(p, idx) in layout.dots"
        :key="`dot-${idx}`"
        class="adopted-dot"
        :class="{ 'is-other': !p.current }"
        :cx="p.x"
        :cy="p.y"
        :r="p.current ? 3 : 2.5"
      />
      <g v-for="a in anchorLabels" :key="`anchor-${a.key}`">
        <circle class="anchor-dot" :cx="a.x" :cy="a.y" r="4" />
        <text
          class="anchor-label"
          :x="a.nearRight ? a.x - 7 : a.x + 7"
          :y="a.y + 4"
          :text-anchor="a.nearRight ? 'end' : 'start'"
        >{{ a.label }}</text>
      </g>
      <g
        v-for="a in layout.anchors.filter((item) => item.current)"
        :key="`cross-${a.key}`"
        class="median-mark"
      >
        <line :x1="a.x - 6" :x2="a.x + 6" :y1="a.y" :y2="a.y" />
        <line :x1="a.x" :x2="a.x" :y1="a.y - 6" :y2="a.y + 6" />
      </g>
      <circle v-if="layout.pending" class="pending-dot" :cx="layout.pending.x" :cy="layout.pending.y" r="5" />
      <circle
        v-if="layout.live"
        class="live-dot"
        :class="{ 'is-off': !layout.live.ok }"
        :cx="layout.live.x"
        :cy="layout.live.y"
        r="5"
      />
      <text class="axis-label" :x="4" :y="12">← 前</text>
      <text class="axis-label" :x="MAP_W - 4" :y="12" text-anchor="end">后 →</text>
      <text class="axis-label" :x="4" :y="18">闭 ↑</text>
      <text class="axis-label" :x="4" :y="MAP_H - 4">↓ 开</text>
    </svg>
    <p class="cal-map-caption">
      叉丝 = 当前元音目标（跨条中位数），小圆点 = 已采纳条目，大圆点 = 当前读数（进入虚线框 ≈ 差异在阈值内）。
    </p>
    <p class="cal-map-caption">横轴 F2（左前→右后）· 纵轴 F1（上闭→下开）· 视野 {{ viewText }}</p>
  </div>
</template>

<style scoped lang="sass">
.cal-map
  margin-top: 10px
  display: flex
  flex-direction: column
  align-items: center
  gap: 4px

.cal-map-svg
  background: var(--vs-card)
  border: 1px solid var(--vs-line2)
  border-radius: 8px

  .pass-box
    fill: rgba(18, 166, 123, 0.06)
    stroke: rgba(18, 166, 123, 0.55)
    stroke-dasharray: 4 3

  .adopted-dot
    fill: rgba(20, 38, 57, 0.55)
    &.is-other
      fill: rgba(20, 38, 57, 0.28)

  .anchor-dot
    fill: rgba(18, 166, 123, 0.75)

  .anchor-label
    font-size: 11px
    fill: var(--vs-ink2)

  .median-mark
    stroke: #12a67b
    stroke-width: 1.6

  .pending-dot
    fill: none
    stroke: #e08a2e
    stroke-width: 1.6

  .live-dot
    fill: #12a67b
    &.is-off
      fill: #e08a2e

  .axis-label
    font-size: 10px
    fill: var(--vs-mute)

.cal-map-caption
  margin: 0
  font-size: 12px
  color: var(--vs-mute)
  text-align: center
</style>
