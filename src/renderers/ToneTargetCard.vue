<script setup lang="ts">
/**
 * ToneTargetCard：目标调型参考卡（关卡页左栏参照卡）。
 * 展示关卡目标音的六位参考发音人五度离散带（referenceBand，保存关卡时由后端
 * 按 demos 六人各自音域折算五度、逐比较点均值 ±1 总体标准差算得，与结果页
 * 「六人范围」色带同源同口径）：色带为范围、实线为均值。
 * 五度轴 5 度在上、1 度在下（带值越界时纵轴按半度外扩），右侧以项目现有
 * 五度↔半音↔Hz 换算口径标注各度参考频率；无障碍文本随声调信息生成。
 */
import { computed } from 'vue'
import { TONE_BY_INDEX } from '@/phonology/mandarin'
import {
  rangeDegreeToSemitone,
  semitoneToHz,
  type PitchRangeHz,
  type ToneValue,
} from '@/utils/realtimeAcoustics'
import type { ReferenceBand } from '@/api'

const props = withDefaults(
  defineProps<{
    /** 关卡目标音的六人五度离散带（LevelDetail.referenceBand）；缺省不渲染图表 */
    band: ReferenceBand | null
    /** 声调号（1–4，关卡拼音声调符号）：仅用于下方调值说明；轻声/无声调为 null */
    tone?: ToneValue | null
    /** 五度 → Hz 换算显示的参考音域；缺省用教学默认音域 */
    rangeHz?: PitchRangeHz | null
  }>(),
  { tone: null, rangeHz: null },
)

const toneInfo = computed(() => (props.tone ? TONE_BY_INDEX.get(props.tone) ?? null : null))

/* --------------------------- SVG 坐标映射 --------------------------- */

/** 画布用户坐标（viewBox 单位） */
const WIDTH = 340
const HEIGHT = 150
const PLOT = { left: 30, right: 46, top: 10, bottom: 22 }

/** 带值域：网格恒含 1–5 度，带值越界时按半度外扩（与结果页曲线同规则） */
const yDomain = computed(() => {
  let min = 1
  let max = 5
  for (const seg of props.band?.segments ?? []) {
    for (let p = 0; p < (seg.mean?.length ?? 0); p += 1) {
      const mean = seg.mean?.[p]
      const sd = seg.sd?.[p]
      if (mean == null || sd == null) continue
      min = Math.min(min, mean - sd)
      max = Math.max(max, mean + sd)
    }
  }
  return { min: Math.min(0.5, Math.floor(min * 2) / 2), max: Math.max(5.5, Math.ceil(max * 2) / 2) }
})

/** 五度值 → y（度数上限在上） */
function degreeToY(degree: number): number {
  const { min, max } = yDomain.value
  const plotH = HEIGHT - PLOT.top - PLOT.bottom
  return PLOT.top + ((max - degree) / (max - min)) * plotH
}

/** 全局时间（音节序号 + 音节内相对进度 u）→ x */
function tToX(t: number): number {
  const nSeg = Math.max(props.band?.segments?.length ?? 1, 1)
  const plotW = WIDTH - PLOT.left - PLOT.right
  return PLOT.left + (t / nSeg) * plotW
}

/** 教学展示用的默认参考音域（Hz）：仅作五度刻度的 Hz 换算显示 */
const DEFAULT_TONE_RANGE_HZ: PitchRangeHz = { fLo: 85, fHi: 320 }

/** 五度网格线与两侧刻度（度数 + 该度参考频率；带值越界时补越界内整度） */
const gridLines = computed(() => {
  const range = props.rangeHz ?? DEFAULT_TONE_RANGE_HZ
  const lines: Array<{ degree: number; y: number; hz: number }> = []
  for (let degree = Math.ceil(yDomain.value.min); degree <= Math.floor(yDomain.value.max); degree += 1) {
    lines.push({
      degree,
      y: degreeToY(degree),
      hz: Math.round(semitoneToHz(rangeDegreeToSemitone(range, degree))),
    })
  }
  return lines
})

/** 带内逐比较点的统计值（null = 断口，保持断开） */
interface BandPoint {
  x: number
  lo: number
  hi: number
  mean: number
}

const bandRuns = computed<BandPoint[][]>(() => {
  const runs: BandPoint[][] = []
  let current: BandPoint[] = []
  const segments = props.band?.segments ?? []
  segments.forEach((seg, si) => {
    const points = seg.mean?.length ?? 0
    if (si > 0) {
      // 分段之间本就断开（音节界）：先收前一段的收尾 run
      if (current.length) runs.push(current)
      current = []
    }
    for (let p = 0; p < points; p += 1) {
      const mean = seg.mean?.[p]
      const sd = seg.sd?.[p]
      if (mean == null || sd == null) {
        if (current.length) runs.push(current)
        current = []
        continue
      }
      current.push({
        x: tToX(si + p / Math.max(points - 1, 1)),
        lo: degreeToY(mean + sd),
        hi: degreeToY(mean - sd),
        mean: degreeToY(mean),
      })
    }
  })
  if (current.length) runs.push(current)
  return runs
})

/** 色带填充路径：上缘向右、下缘向左合拢 */
function bandPath(run: BandPoint[]): string {
  const upper = run.map((pt, i) => `${i === 0 ? 'M' : 'L'}${pt.x.toFixed(1)} ${pt.lo.toFixed(1)}`)
  const lower = [...run].reverse().map((pt) => `L${pt.x.toFixed(1)} ${pt.hi.toFixed(1)}`)
  return `${upper.join(' ')} ${lower.join(' ')} Z`
}

/** 均值折线路径（按断口分段） */
const meanPaths = computed(() =>
  bandRuns.value.map((run) =>
    run.map((pt, i) => `${i === 0 ? 'M' : 'L'}${pt.x.toFixed(1)} ${pt.mean.toFixed(1)}`).join(' '),
  ),
)
</script>

<template>
  <figure class="tone-target" aria-label="目标调型（六人参考范围带）">
    <svg
      class="chart"
      xmlns="http://www.w3.org/2000/svg"
      :viewBox="`0 0 ${WIDTH} ${HEIGHT}`"
      role="img"
      aria-labelledby="tone-target-title"
    >
      <title id="tone-target-title">
        {{ toneInfo ? `目标调型：${toneInfo.name}，六位发音人的五度范围（均值 ±1 标准差）` : '目标调型：六位发音人的五度范围（均值 ±1 标准差）' }}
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

      <!-- 六人范围色带（逐点均值 ±1 标准差；测量断口保持断开） -->
      <path v-for="(path, i) in bandRuns" :key="`band-${i}`" class="band" :d="bandPath(path)" />
      <!-- 六人均值线 -->
      <path v-for="(path, i) in meanPaths" :key="`mean-${i}`" class="mean-line" :d="path" />
    </svg>

    <p class="band-note">色带＝六位发音人同文朗读的五度范围（均值 ±1 标准差，各自音域锚定）；实线＝六人均值。</p>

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

.band
  fill: var(--vs-brand)
  fill-opacity: 0.14
  stroke: none

.mean-line
  fill: none
  stroke: var(--vs-brand)
  stroke-width: 2.4
  stroke-linecap: round
  stroke-linejoin: round

.band-note
  margin: 6px 0 0
  font-size: 12px
  color: var(--vs-mute)
  line-height: 1.6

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
