<script setup lang="ts">
/**
 * FormantChart：共振峰对比散点图（仅单韵母关，FR-1005）。
 * 按本人元音空间归一化；不可用时显示原因，不伪造。
 * 参考区域 = 归一化平面上的 67% 置信椭圆（后端下发的顶点列 points，
 * 首尾不闭合，渲染时补首顶点闭合成面）；我的位置为单点。
 * 坐标系与元音舌位图一致：横轴 F2（inverse，从右往左增大 = 舌位后→前），
 * 纵轴 F1（inverse，从上往下增大 = 舌位高→低/开口闭→开）。
 * referenceRegion 的 center 与 points 均为 [f1Norm, f2Norm] 序
 * （backend usecases._reference_region），绘图时 x 取第 2 列（F2）、y 取第 1 列（F1）。
 */
import { computed } from 'vue'
import { use as echartsUse } from 'echarts/core'
import { LineChart, ScatterChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import VChart from 'vue-echarts'
import type { ResultFormants } from '@/api'

echartsUse([ScatterChart, LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const props = defineProps<{
  formants: ResultFormants
  height?: number
}>()

const unavailable = computed(() => props.formants.status !== 'ok' || !props.formants.user)

/** 参考区置信椭圆顶点闭合成环。points = [f1Norm, f2Norm][]，返回 [x=f2, y=f1][] */
function regionEllipse(): Array<[number, number]> {
  const points = props.formants.referenceRegion?.points ?? []
  if (points.length === 0) return []
  const ring = points.map(([f1, f2]) => [f2, f1] as [number, number])
  const first = ring[0]!
  return [...ring, [first[0], first[1]]]
}

const option = computed(() => {
  if (unavailable.value) return undefined
  const user = props.formants.user!
  const f1 = user.f1 ?? 0
  const f2 = user.f2 ?? 0
  const userPoint: Array<[number, number]> = [[f2, f1]]
  const ellipse = regionEllipse()
  const xs = [...ellipse.map((p) => p[0]), f2]
  const ys = [...ellipse.map((p) => p[1]), f1]
  const pad = 0.5
  return {
    animationDuration: 200,
    grid: { left: 52, right: 20, top: 40, bottom: 40 },
    legend: { data: ['我的位置', '参考区域'], top: 4, textStyle: { fontSize: 12 } },
    tooltip: {
      trigger: 'item',
      formatter: (params: { seriesName: string; data: [number, number] }) =>
        `${params.seriesName}<br/>F2: ${params.data[0].toFixed(2)} · F1: ${params.data[1].toFixed(2)}`,
    },
    xAxis: {
      name: '舌位前后（← 前 · F2 · 后 →）',
      inverse: true,
      nameLocation: 'middle',
      nameGap: 28,
      min: Math.min(...xs) - pad,
      max: Math.max(...xs) + pad,
    },
    yAxis: {
      name: '舌位高低（↑ 高/闭 · F1 · 低/开 ↓）',
      inverse: true,
      min: Math.min(...ys) - pad,
      max: Math.max(...ys) + pad,
    },
    series: [
      ...(ellipse.length > 0
        ? [
            {
              name: '参考区域',
              type: 'line' as const,
              data: ellipse,
              showSymbol: false,
              lineStyle: { width: 2, color: '#7d94b3' },
              areaStyle: { color: 'rgba(147, 168, 196, 0.16)' },
              itemStyle: { color: '#7d94b3' },
              silent: true,
              z: 2,
            },
          ]
        : []),
      {
        name: '我的位置',
        type: 'scatter',
        data: userPoint,
        symbolSize: 18,
        itemStyle: { color: '#cb3a2e', borderColor: '#98241c', borderWidth: 2 },
        z: 10,
      },
    ],
  }
})
</script>

<template>
  <div class="formant-chart">
    <div v-if="unavailable" class="formant-unavailable">
      <p>本次没有可用的共振峰对比。</p>
      <p class="reason">
        {{ formants.note ?? '共振峰需要先完成元音空间标定。' }}
      </p>
    </div>
    <VChart v-else :option="option" :style="{ height: `${height ?? 300}px`, width: '100%' }" autoresize />
    <p v-if="!unavailable && formants.referenceRegion?.vowel" class="formant-region-note">
      半透明区域为参考发音人「{{ formants.referenceRegion.vowel }}」元音的 67% 置信范围（按元音空间归一化）。
    </p>
    <p v-if="!unavailable && formants.deviation != null" class="formant-region-note">
      我的位置到参考区域中心的距离约为 {{ formants.deviation }}（z 单位，数值越小越接近）。
    </p>
  </div>
</template>

<style scoped lang="sass">
.formant-chart
  width: 100%

.formant-unavailable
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

.formant-region-note
  font-size: 12px
  color: var(--vs-mute)
  margin: 6px 0 0
</style>
