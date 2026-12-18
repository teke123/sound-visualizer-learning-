<script setup lang="ts">
/**
 * ToneCurveChart：结果音高曲线（degree 1-5 五度坐标 / Hz 双视图，
 * 按音节分段拼接）。
 * - 「我的曲线」与「标准曲线」同屏叠加：原生网格帧、connectNulls:false，
 *   静音/清音缺口保持断开；可靠段实线、低置信度段同色点线（共享图例）。
 * - 嘎裂断线的显示层处理：时长 ≤120ms 且强度未跌出发声范围的缺口
 *   （「有声但测不出周期」）按两侧锚点连线补点，以低置信度点线呈现；
 *   其余缺口（过长/无声）保持断开并以浅色标注带说明「这段声音粗糙/偏弱」。
 *   分析数据与 null 语义不动，桥接只发生在绘图点列生成。
 * - 哼鸣 A/B 试听：听标准音高 / 听我的音高 / 按我的音域听标准，播放游标同步。
 * - 六人参考范围带（referenceBand）：六位发音人各自音域五度的均值±1标准差
 *   半透明色带（仅五度视图，tone-prototype 离散带口径），可开关。
 * 本组件由页面异步加载，echarts 不进首屏包（§9）。
 */
import { computed, onBeforeUnmount, onMounted, provide, ref } from 'vue'
import { use as echartsUse } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, MarkAreaComponent, MarkLineComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import VChart from 'vue-echarts'
import type { ResultCurve, SyllableCurveSide } from '@/api'
import { usePlayerStore } from '@/stores/player'
import { audioF0HumUrl, mediaF0HumUrl } from '@/api'
import { bridgeVoicedGaps, listPlotGaps, splitByConfidence, type CurvePlotPoint as Pt } from '@/utils/curveSegments'
import { BAND_FILL_COLOR, bandSeries } from '@/renderers/toneBand'

echartsUse([LineChart, GridComponent, TooltipComponent, MarkAreaComponent, MarkLineComponent, CanvasRenderer])

type ViewMode = 'degree' | 'hz'

const props = defineProps<{
  curve: ResultCurve
  /** 图表高度（px） */
  height?: number
  /** 用户录音 id（提供时显示「听我的音高」哼鸣） */
  audioId?: string
  recordingId?: string
}>()

provide('echartsTheme', undefined)

const player = usePlayerStore()
const view = ref<ViewMode>('degree')

/* 图表容器实测尺寸：卡片异步渲染 / 字体回填会改变宽度，
   仅在挂载时量一次会把绘图区画成很窄的一条，这里用 ResizeObserver 跟随容器重排 */
const wrapEl = ref<HTMLElement | null>(null)
const chartRef = ref<InstanceType<typeof VChart> | null>(null)
let resizeObserver: ResizeObserver | null = null

function resizeChart() {
  chartRef.value?.resize()
}

onMounted(() => {
  requestAnimationFrame(resizeChart)
  window.setTimeout(resizeChart, 150)
  if (wrapEl.value && typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(resizeChart)
    resizeObserver.observe(wrapEl.value)
  }
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
})

const chartHeight = computed(() => `${props.height ?? 320}px`)
const unavailable = computed(() => props.curve.status !== 'ok')

function sideRange(side: 'user' | 'reference'): { fLo: number; fHi: number } | null {
  const c = props.curve
  const r = side === 'user' ? c.userRange : c.referenceRange
  return r && typeof r.fLo === 'number' && typeof r.fHi === 'number' ? { fLo: r.fLo, fHi: r.fHi } : null
}

/** 单侧曲线 → 绘图点列（x = 音节序号 + 音节内相对时间 u） */
function sidePoints(segIndex: number, side: SyllableCurveSide | null | undefined, range: { fLo: number; fHi: number } | null): Pt[] {
  const s = side ?? null
  const frames = s?.frames
  if (!frames || !s || s.analysisStart == null || s.analysisEnd == null) return []
  const dur = Math.max(s.analysisEnd - s.analysisStart, 1e-6)
  return frames.map((fr) => {
    const u = (fr.t - s.analysisStart!) / dur
    let y: number | null = null
    if (fr.hz != null) {
      if (view.value === 'degree') y = fr.degree ?? null
      else y = fr.hz
    }
    return {
      x: segIndex + Math.min(Math.max(u, 0), 1),
      y,
      conf: fr.confidence ?? 0,
      src: fr.source ?? null,
      tSec: fr.t,
      intensityDb: fr.intensityDb ?? null,
    }
  })
}

/** 桥接后仍未补上的缺口（过长/无声）→ 标注带区间（画「声音粗糙/偏弱」底带） */
function unbridgedBands(pts: Pt[]): Array<[{ xAxis: number }, { xAxis: number }]> {
  return listPlotGaps(pts).map((gap) => [{ xAxis: gap.left.x }, { xAxis: gap.right.x }])
}

interface SegMeta {
  syllable: string
}

const segments = computed(() => {
  const out: { meta: SegMeta; user: Pt[]; ref: Pt[] }[] = []
  let idx = 0
  const userRange = sideRange('user')
  const refRange = sideRange('reference')
  for (const seg of props.curve.segments ?? []) {
    out.push({
      meta: { syllable: seg.syllable ?? '' },
      user: sidePoints(idx, seg.user, userRange),
      ref: sidePoints(idx, seg.reference, refRange ?? userRange),
    })
    idx += 1
  }
  return out
})

const showUser = ref(true)
const showRef = ref(true)
const showBand = ref(true)

/** 六人参考范围带（仅五度视图渲染；Hz 视图无五度语义） */
const hasBand = computed(() => !!props.curve.referenceBand?.segments?.length)
const band = computed(() => (view.value === 'degree'
  ? bandSeries(props.curve.referenceBand, props.curve.segments?.length ?? 0)
  : null))

const allY = computed(() => {
  const ys: number[] = []
  for (const s of segments.value) {
    for (const p of [...s.user, ...s.ref]) if (p.y != null) ys.push(p.y)
  }
  if (showBand.value) ys.push(...(band.value?.ys ?? []))
  return ys
})

const yMin = computed(() => {
  const ys = allY.value
  if (!ys.length) return 0.5
  return Math.min(0.5, Math.floor(Math.min(...ys) * 2) / 2)
})
const yMax = computed(() => {
  const ys = allY.value
  if (!ys.length) return 5.5
  return Math.max(5.5, Math.ceil(Math.max(...ys) * 2) / 2)
})

const DEGREE_LABELS = ['1（低）', '2（半低）', '3（中）', '4（半高）', '5（高）']

const option = computed(() => {
  if (unavailable.value) return undefined
  const nSeg = segments.value.length
  const userSolid: Array<[number, number] | null> = []
  const userDotted: Array<[number, number] | null> = []
  const refSolid: Array<[number, number] | null> = []
  const refDotted: Array<[number, number] | null> = []
  const markLines: Array<{ xAxis: number; label: { formatter: string } }> = []
  const gapBands: Array<[{ xAxis: number }, { xAxis: number }]> = []
  segments.value.forEach((s, i) => {
    if (i > 0) {
      userSolid.push(null); userDotted.push(null); refSolid.push(null); refDotted.push(null)
    }
    const userBridged = bridgeVoicedGaps(s.user)
    const u = splitByConfidence(userBridged)
    const r = splitByConfidence(bridgeVoicedGaps(s.ref))
    userSolid.push(...u.solid); userDotted.push(...u.dotted)
    refSolid.push(...r.solid); refDotted.push(...r.dotted)
    gapBands.push(...unbridgedBands(userBridged))
    markLines.push({ xAxis: i, label: { formatter: s.meta.syllable } })
  })
  markLines.push({ xAxis: nSeg, label: { formatter: '' } })

  const lineSeries = (
    name: string, data: Array<[number, number] | null>, color: string,
    dotted: boolean, dashedBase: boolean,
  ) => ({
    name,
    type: 'line' as const,
    data,
    showSymbol: false,
    smooth: false,
    connectNulls: false,
    lineStyle: {
      width: dashedBase ? 2.5 : 3,
      type: dotted ? 'dotted' : dashedBase ? 'dashed' : 'solid',
      color,
    },
    itemStyle: { color },
    emphasis: { disabled: true },
    silent: true,
  })

  const cursorX = humCursorX.value
  if (cursorX != null) {
    markLines.push({ xAxis: cursorX, label: { formatter: '' } })
  }

  return {
    animationDuration: 200,
    grid: { left: 52, right: 16, top: 34, bottom: 40 },
    tooltip: {
      trigger: 'axis' as const,
      valueFormatter: (value: unknown) =>
        view.value === 'hz' ? `${Number(value).toFixed(0)} Hz` : `五度 ${Number(value).toFixed(2)}`,
    },
    xAxis: {
      type: 'value' as const,
      name: '音节内相对时间',
      nameLocation: 'middle' as const,
      nameGap: 26,
      min: 0,
      max: Math.max(nSeg, 1),
      interval: 1,
      axisLabel: { show: false },
      splitLine: { show: false },
    },
    yAxis: (() => {
      if (view.value === 'hz') {
        return { type: 'log' as const, name: 'Hz（对数）', min: 50, max: 800, splitLine: { show: true, lineStyle: { color: '#e4eef7' } } }
      }
      return {
        type: 'value' as const, name: '五度值',
        min: yMin.value, max: yMax.value, interval: 1,
        axisLabel: {
          formatter: (v: number) => (DEGREE_LABELS[v - 1] ?? String(v)),
        },
      }
    })(),
    series: [
      ...(view.value === 'degree' && showBand.value && band.value ? [
        {
          name: '六人参考范围带',
          type: 'line' as const,
          data: band.value.lo,
          stack: 'reference-band',
          showSymbol: false,
          smooth: false,
          connectNulls: false,
          silent: true,
          lineStyle: { opacity: 0 },
          emphasis: { disabled: true },
          tooltip: { show: false },
        },
        {
          name: '六人参考范围带（填充）',
          type: 'line' as const,
          data: band.value.span,
          stack: 'reference-band',
          showSymbol: false,
          smooth: false,
          connectNulls: false,
          silent: true,
          lineStyle: { opacity: 0 },
          areaStyle: { color: BAND_FILL_COLOR },
          emphasis: { disabled: true },
          tooltip: { show: false },
        },
      ] : []),
      ...(showUser.value ? [lineSeries('我的曲线', userSolid, '#1e93e8', false, false)] : []),
      ...(showUser.value ? [lineSeries('我的曲线', userDotted, '#1e93e8', true, false)] : []),
      ...(showRef.value ? [lineSeries('标准曲线', refSolid, '#93a8c4', false, true)] : []),
      ...(showRef.value ? [lineSeries('标准曲线', refDotted, '#93a8c4', true, true)] : []),
      {
        name: '分隔',
        type: 'line' as const,
        data: [],
        markArea: gapBands.length
          ? {
              silent: true,
              itemStyle: { color: 'rgba(197, 140, 157, 0.15)' },
              data: gapBands,
            }
          : undefined,
        markLine: {
          silent: true,
          symbol: 'none',
          animation: false,
          lineStyle: { color: '#c9d6e6', type: 'solid', width: 1 },
          label: { position: 'insideEndTop', fontSize: 11, color: '#566a80' },
          data: markLines,
        },
      },
    ],
  }
})

/** 哼鸣试听（docs §5.2）：三个按钮 + 播放游标同步 */
const sampleMediaId = computed(() => props.curve.sampleMediaId ?? null)
const userRange = computed(() => sideRange('user'))
const humReady = computed(
  () => !!(sampleMediaId.value || props.audioId),
)

function referenceHumUrl(remap?: { fLo: number; fHi: number }): string {
  if (props.audioId && props.recordingId) {
    return audioF0HumUrl(props.audioId, { recordingId: props.recordingId, side: 'reference', remap })
  }
  return mediaF0HumUrl(sampleMediaId.value!, remap)
}

function playHum(kind: 'ref' | 'user' | 'ref-remap') {
  if (kind === 'user' && props.audioId) {
    void player.play({ key: 'hum:user', url: audioF0HumUrl(props.audioId, { recordingId: props.recordingId }), label: '我的音高哼鸣' })
  } else if (kind === 'ref' && sampleMediaId.value) {
    void player.play({ key: 'hum:ref', url: referenceHumUrl(), label: '标准音高哼鸣' })
  } else if (kind === 'ref-remap' && sampleMediaId.value && userRange.value) {
    void player.play({
      key: 'hum:ref-remap',
      url: referenceHumUrl(userRange.value),
      label: '按我的音域听标准',
    })
  }
}

const HUM_KEYS = new Set(['hum:user', 'hum:ref', 'hum:ref-remap'])

/** 播放哼鸣时：currentTime（秒）→ 图表游标 x（音节序号 + u） */
const humCursorX = computed<number | null>(() => {
  const key = player.current?.key ?? ''
  if (!HUM_KEYS.has(key) || player.state !== 'playing') return null
  const t = player.currentTime
  const isUser = key === 'hum:user'
  for (let i = 0; i < segments.value.length; i += 1) {
    const seg = props.curve.segments?.[i]
    if (!seg) continue
    const side = (isUser ? seg.user : seg.reference) ?? null
    if (!side) continue
    const { analysisStart, analysisEnd } = side
    if (analysisStart == null || analysisEnd == null) continue
    if (t >= analysisStart - 0.02 && t <= analysisEnd + 0.02) {
      const u = (t - analysisStart) / Math.max(analysisEnd - analysisStart, 1e-6)
      return i + Math.min(Math.max(u, 0), 1)
    }
  }
  return null
})
</script>

<template>
  <div ref="wrapEl" class="tone-curve-chart">
    <div v-if="unavailable" class="curve-unavailable">
      <p>本次没有可用的音高曲线。</p>
      <p class="reason">{{ curve.note ?? '这条录音没有提取到有效音高。' }}</p>
    </div>
    <template v-else>
      <div class="chart-toolbar">
        <div class="view-switch" role="tablist" aria-label="纵轴坐标切换">
          <button
            v-for="m in (['degree', 'hz'] as const)"
            :key="m"
            type="button"
            class="view-btn"
            :class="{ active: view === m }"
            @click="view = m"
          >
            {{ m === 'degree' ? '五度值 (1–5)' : '频率 (Hz)' }}
          </button>
        </div>
        <div class="legend-chips">
          <button type="button" class="chip user" :class="{ off: !showUser }" @click="showUser = !showUser">
            <span class="chip-line solid" /> 我的曲线
          </button>
          <button type="button" class="chip ref" :class="{ off: !showRef }" @click="showRef = !showRef">
            <span class="chip-line dashed" /> 标准曲线
          </button>
          <button v-if="hasBand" type="button" class="chip band" :class="{ off: !showBand }" @click="showBand = !showBand">
            <span class="chip-line band" /> 六人范围
          </button>
        </div>
      </div>

      <VChart ref="chartRef" :option="option" :style="{ height: chartHeight, width: '100%' }" autoresize />

      <p class="curve-note">实线＝可靠测量；点线＝低置信度或短缺口补全（嘎裂等弱周期段按邻近走势虚线连接）；浅色底带＝声音粗糙或偏弱、测不出音高的段落，常见于三声/四声低音段，属正常发声现象。<span v-if="hasBand">蓝色半透明色带＝六位参考发音人同文朗读的五度范围（均值 ±1 标准差，各自音域锚定）。</span></p>

      <div v-if="humReady" class="hum-row">
        <button
          v-if="sampleMediaId" type="button" class="hum-btn"
          @click="playHum('ref')"
        >
          {{ player.isCurrent('hum:ref') ? '⏸ 停止' : '🎵 听标准音高' }}
        </button>
        <button
          v-if="audioId" type="button" class="hum-btn"
          @click="playHum('user')"
        >
          {{ player.isCurrent('hum:user') ? '⏸ 停止' : '🎵 听我的音高' }}
        </button>
        <button
          v-if="sampleMediaId && userRange" type="button" class="hum-btn"
          @click="playHum('ref-remap')"
        >
          {{ player.isCurrent('hum:ref-remap') ? '⏸ 停止' : '🎵 按我的音域听标准' }}
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped lang="sass">
.tone-curve-chart
  width: 100%

.curve-unavailable
  padding: 20px 12px
  text-align: center
  color: var(--vs-sub)
  background: var(--vs-panel)
  border: 1px dashed var(--vs-line2)
  border-radius: 8px
  p
    margin: 4px 0
  .reason
    font-size: 13px
    color: var(--vs-mute)

.chart-toolbar
  display: flex
  align-items: center
  justify-content: space-between
  gap: 10px
  flex-wrap: wrap
  margin-bottom: 6px

.view-switch
  display: inline-flex
  border: 1px solid var(--vs-line2)
  border-radius: 999px
  overflow: hidden

.view-btn
  border: none
  background: var(--vs-card)
  color: var(--vs-sub)
  font-size: 12px
  padding: 6px 12px
  cursor: pointer
  &.active
    background: var(--vs-brand)
    color: var(--vs-card)
  & + &
    border-left: 1px solid var(--vs-line2)

.legend-chips
  display: inline-flex
  gap: 8px

.chip
  display: inline-flex
  align-items: center
  gap: 6px
  border: 1px solid var(--vs-line)
  background: var(--vs-card)
  border-radius: 999px
  padding: 4px 10px
  font-size: 12px
  color: var(--vs-ink)
  cursor: pointer
  &.off
    opacity: 0.4
  .chip-line
    display: inline-block
    width: 18px
    height: 0
    border-top: 2.5px solid var(--vs-brand)
    &.dashed
      border-top: 2.5px dashed #93a8c4
    &.band
      height: 8px
      border: none
      background: rgba(11, 114, 185, 0.13)
      border-radius: 2px

.hum-row
  display: flex
  align-items: center
  gap: 8px
  flex-wrap: wrap
  margin-top: 8px

.curve-note
  margin: 8px 0 0
  font-size: 12px
  color: var(--vs-mute)

.hum-btn
  min-height: 36px
  padding: 4px 14px
  border-radius: 999px
  border: 1px solid var(--vs-sand)
  background: var(--vs-soft)
  color: var(--vs-coffee)
  font-size: 13px
  cursor: pointer
</style>
