<script setup lang="ts">
/**
 * ToneTargetCard：目标调型（赵氏五度）曲线卡（关卡页左栏参照卡）。
 * 输入声调号 1–4，由 ./toneTarget 纯计算模块生成起/中/尾三个控制点并经
 * 保单调 PCHIP（Fritsch–Carlson 边界条件）平滑为五度曲线；五度轴 5 度在上、
 * 1 度在下，右侧以项目现有五度↔半音↔Hz 换算口径标注各度参考频率。
 * 只读展示（本关目标调型示意），不含编辑能力；无障碍文本随 props.label。
 */
import { computed } from 'vue'
import { TONE_BY_INDEX } from '@/phonology/mandarin'
import type { PitchRangeHz, ToneValue } from '@/utils/realtimeAcoustics'
import {
  DEFAULT_TONE_RANGE_HZ,
  sampleToneCurve,
  toneControlPoints,
  toneDegreeToHz,
} from './toneTarget'

const props = withDefaults(
  defineProps<{
    /** 声调号（1–4），由关卡音系匹配（phonology.tones）解析 */
    tone: ToneValue
    /** 五度 → Hz 换算显示的参考音域；缺省用教学默认音域 */
    rangeHz?: PitchRangeHz | null
  }>(),
  { rangeHz: null },
)

const range = computed(() => props.rangeHz ?? DEFAULT_TONE_RANGE_HZ)
const points = computed(() => toneControlPoints(props.tone))
const curve = computed(() => sampleToneCurve(points.value))
const toneInfo = computed(() => TONE_BY_INDEX.get(props.tone))

/* --------------------------- SVG 坐标映射 --------------------------- */

/** 画布用户坐标（viewBox 单位） */
const WIDTH = 340
const HEIGHT = 150
const PLOT = { left: 30, right: 46, top: 10, bottom: 22 }

/** 五度值 → y（5 度在上、1 度在下） */
function degreeToY(degree: number): number {
  const plotH = HEIGHT - PLOT.top - PLOT.bottom
  return PLOT.top + ((5 - degree) / 4) * plotH
}

/** 归一化时间 → x */
function tToX(t: number): number {
  const plotW = WIDTH - PLOT.left - PLOT.right
  return PLOT.left + t * plotW
}

const curvePath = computed(() =>
  curve.value.map((p, i) => `${i === 0 ? 'M' : 'L'}${tToX(p.t).toFixed(1)} ${degreeToY(p.degree).toFixed(1)}`).join(' '),
)

const controlDots = computed(() =>
  points.value.map((p) => ({ x: tToX(p.t), y: degreeToY(p.degree), t: p.t, degree: p.degree })),
)

/** 五度网格线与两侧刻度（度数 + 该度参考频率） */
const gridLines = computed(() =>
  [5, 4, 3, 2, 1].map((degree) => ({
    degree,
    y: degreeToY(degree),
    hz: Math.round(toneDegreeToHz(range.value, degree)),
  })),
)
</script>

<template>
  <figure class="tone-target" aria-label="目标调型（赵氏五度）">
    <svg
      class="chart"
      xmlns="http://www.w3.org/2000/svg"
      :viewBox="`0 0 ${WIDTH} ${HEIGHT}`"
      role="img"
      aria-labelledby="tone-target-title"
    >
      <title id="tone-target-title">
        {{ toneInfo ? `目标调型：${toneInfo.name}，调值 ${toneInfo.value}（${toneInfo.shape}）` : '目标调型曲线' }}
      </title>

      <!-- 五度网格与刻度 -->
      <g aria-hidden="true">
        <line
          v-for="line in gridLines"
          :key="line.degree"
          class="grid"
          :x1="PLOT.left"
          :x2="WIDTH - PLOT.right"
          :y1="line.y"
          :y2="line.y"
        />
        <text v-for="line in gridLines" :key="line.degree" class="degree" :x="PLOT.left - 8" :y="line.y + 3.5" text-anchor="end">
          {{ line.degree }}
        </text>
        <text v-for="line in gridLines" :key="line.degree" class="hz" :x="WIDTH - PLOT.right + 6" :y="line.y + 3.5" text-anchor="start">
          {{ line.hz }}
        </text>
        <!-- 纵轴标题 -->
        <text class="axis-title" :x="PLOT.left - 8" :y="PLOT.top - 2" text-anchor="end">五度</text>
        <text class="axis-title" :x="WIDTH - PLOT.right + 6" :y="PLOT.top - 2" text-anchor="start">Hz</text>
        <!-- 时间轴提示 -->
        <text class="axis-title" :x="PLOT.left" :y="HEIGHT - 6" text-anchor="start">起</text>
        <text class="axis-title" :x="PLOT.left + (WIDTH - PLOT.left - PLOT.right) / 2" :y="HEIGHT - 6" text-anchor="middle">音节时长</text>
        <text class="axis-title" :x="WIDTH - PLOT.right" :y="HEIGHT - 6" text-anchor="end">尾</text>
      </g>

      <!-- 平滑五度曲线 -->
      <path class="curve" :d="curvePath" />

      <!-- 起/中/尾控制点 -->
      <g aria-hidden="true">
        <circle v-for="dot in controlDots" :key="dot.t" class="dot" :cx="dot.x" :cy="dot.y" r="3.4" />
        <text
          v-for="(dot, i) in controlDots"
          :key="dot.t"
          class="dot-label"
          :x="dot.x"
          :y="dot.y - 8"
          text-anchor="middle"
        >{{ ['起', '中', '尾'][i] }} {{ dot.degree }}</text>
      </g>
    </svg>

    <figcaption v-if="toneInfo" class="caption">
      <span class="tone-value">{{ toneInfo.value }}</span>
      <span class="tone-ipa">{{ toneInfo.ipa }}</span>
      <span>{{ toneInfo.name }} · {{ toneInfo.shape }}：{{ toneInfo.example }}（{{ toneInfo.examplePinyin }}）</span>
    </figcaption>
  </figure>
</template>

<style scoped lang="sass">
.tone-target
  margin: 0
  width: 100%
  max-width: 420px
  margin-inline: auto

.chart
  width: 100%
  height: auto
  display: block

.grid
  stroke: var(--vs-line2)
  stroke-width: 1
  stroke-dasharray: 4 4

.degree
  fill: var(--vs-ink2)
  font-size: 11px
  font-weight: 600

.hz
  fill: var(--vs-mute)
  font-size: 10px

.axis-title
  fill: var(--vs-mute)
  font-size: 10px

.curve
  fill: none
  stroke: var(--vs-brand)
  stroke-width: 2.6
  stroke-linecap: round
  stroke-linejoin: round

.dot
  fill: var(--vs-card)
  stroke: var(--vs-brand-d)
  stroke-width: 2

.dot-label
  fill: var(--vs-coffee)
  font-size: 10.5px
  font-weight: 600

.caption
  margin: 8px 0 0
  font-size: 13px
  color: var(--vs-sub)
  line-height: 1.6
  display: flex
  align-items: baseline
  gap: 8px
  flex-wrap: wrap

.tone-value
  font-size: 17px
  font-weight: 800
  color: var(--vs-coffee)

.tone-ipa
  font-family: var(--font-ipa)
  font-size: 15px
  color: var(--vs-ink2)
</style>
