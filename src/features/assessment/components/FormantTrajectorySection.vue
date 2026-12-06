<script setup lang="ts">
/**
 * FormantTrajectorySection：结果页共振峰轨迹数据区（自取数据）。
 * 组合三路数据后渲染 FormantTrajectoryChart：
 * - 语料参考曲线（corpus.ts 的 formant-references.json，按 韵母+声调 取用）；
 * - 后端共振峰轨迹帧（GET /audio/{id}/formant-trajectory，Praat Burg 口径）；
 * - 个人锚点全局统计（GET /pitch-calibration 的 vowelSpaceGlobal）作 z 归一化。
 * 加载中 / 失败 / 缺锚点 / 缺参考 / 无轨迹帧各自给一行说明，不伪造图表。
 */
import { computed, ref, watch } from 'vue'
import { detectionApi, type FormantTrajectoryFrame, type VowelSpaceGlobalStats } from '@/api'
import { loadFormantReferences, referenceOf, type FormantZSeries } from '@/data/corpus'
import FormantTrajectoryChart from '@/components/FormantTrajectoryChart.vue'

const props = defineProps<{
  /** 本次录音音频：后端轨迹取数用 */
  audioId: string
  /** 语料韵母键（corpusKeyOfFinal 的结果） */
  trajectoryVowel?: string | null
  /** 目标声调（参考曲线按 韵母+声调 取用；缺失回落 1） */
  trajectoryTone?: number
}>()

const loading = ref(true)
const failed = ref(false)
const frames = ref<Array<FormantTrajectoryFrame | null>>([])
const anchors = ref<VowelSpaceGlobalStats | null>(null)
const reference = ref<{
  meanZ: FormantZSeries
  sdZ: FormantZSeries
  meanHz: Array<ReadonlyArray<number>>
  sdHz: Array<ReadonlyArray<number>>
  durationSeconds: number
} | null>(null)

const hasVowel = computed(() => Boolean(props.trajectoryVowel))
const referenceReady = computed(() => reference.value !== null)
const framesReady = computed(() => frames.value.some((frame) => frame !== null))

async function load(): Promise<void> {
  loading.value = true
  failed.value = false
  frames.value = []
  anchors.value = null
  reference.value = null
  if (!hasVowel.value) {
    loading.value = false
    return
  }
  try {
    const [file, trajectory, calibration] = await Promise.all([
      loadFormantReferences(),
      detectionApi.getFormantTrajectory(props.audioId),
      detectionApi.getCalibration(),
    ])
    const ref_ = referenceOf(file, props.trajectoryVowel!, props.trajectoryTone ?? 1)
    reference.value = ref_
      ? { meanZ: ref_.meanZ, sdZ: ref_.sdZ, meanHz: ref_.meanHz, sdHz: ref_.sdHz, durationSeconds: ref_.durationSeconds }
      : null
    frames.value = [...trajectory.data.frames]
    anchors.value = calibration.data.vowelSpaceGlobal ?? null
  } catch {
    failed.value = true
  }
  loading.value = false
}

watch(
  () => [props.audioId, props.trajectoryVowel, props.trajectoryTone],
  () => void load(),
  { immediate: true },
)
</script>

<template>
  <div class="trajectory-section">
    <p v-if="loading" class="section-note">正在读取共振峰轨迹…</p>
    <p v-else-if="failed" class="section-note">共振峰轨迹暂时读取不到，可刷新页面重试。</p>
    <template v-else-if="hasVowel">
      <p v-if="!referenceReady" class="section-note">这个韵母或声调暂无语料参考曲线，无法画归一化轨迹对比。</p>
      <p v-else-if="!framesReady" class="section-note">本次录音没有提取到足够的共振峰轨迹（发音可能太短或不够稳定）。</p>
      <FormantTrajectoryChart
        v-else
        :reference="reference"
        :frames="frames"
        :anchors="anchors"
        :live="false"
        :normalized="true"
        :height="440"
      />
    </template>
  </div>
</template>

<style scoped lang="sass">
.section-note
  margin: 0
  font-size: 13px
  color: var(--vs-mute)
  text-align: center
  padding: 14px 8px
  background: var(--vs-panel)
  border: 1px dashed var(--vs-line2)
  border-radius: 8px
</style>
