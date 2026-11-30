<script setup lang="ts">
/**
 * VocalTractProfileView：VTL 声道单帧剖面视图（FR-603 构形内容媒体，component = 'vtl-profile'）。
 * 渲染全音素静态构型（public/articulation/mandarin-vtl-jd2，任务 02 离线烘焙）中的单个构型帧：
 * 面朝左正中矢状面 SVG 剖面 + 声学/解剖读数（最小口腔截面积与闭合状态、鼻咽口面积与软腭状态、
 * 理论共振峰 F1–F3、下颌位姿）。
 *
 * 数据来源：构型键 → 索引校验（mandarin-vtl-jd2-index.json）→ 数据文件懒加载（进程级缓存）。
 * 构型键来源：props.poseKey（外部驱动）或经 ArticulationFigure 注册表挂载时媒体条目的
 * mediaId 载荷 `vtl-pose:<构型键>`（约定见 vocalTractData.ts 模块头）。
 * 几何与路径计算在 ./vocalTractRenderer（纯 TS），SVG 场景复用 ./VocalTractScene.vue。
 */
import { computed, onMounted, ref, shallowRef } from 'vue'
import {
  loadRegisteredHead,
  loadStaticPose,
  poseKeyFromMediaId,
  type VtlStaticPose,
} from './vocalTractData'
import { buildVocalTractPaths, type VtlHeadContext, type VocalTractPaths } from './vocalTractRenderer'
import VocalTractScene from './VocalTractScene.vue'

const props = defineProps<{
  /** 构型键（如 initial:m、final:a:1）；缺省时按 mediaId 载荷解析 */
  poseKey?: string
  /** 媒体条目 mediaId（注册表挂载时携带 `vtl-pose:<构型键>` 载荷） */
  mediaId?: string
  /** 无障碍说明（媒体条目的 altText） */
  label?: string
}>()

const status = ref<'loading' | 'ready' | 'error'>('loading')
const errorMessage = ref('')
const headCtx = shallowRef<VtlHeadContext | null>(null)
const pose = shallowRef<VtlStaticPose | null>(null)

const resolvedPoseKey = computed(() => props.poseKey ?? poseKeyFromMediaId(props.mediaId))

onMounted(async () => {
  if (!resolvedPoseKey.value) {
    status.value = 'error'
    errorMessage.value = '未指定构型键（媒体条目 mediaId 需为 vtl-pose:<构型键> 载荷）'
    return
  }
  try {
    const [head, poseData] = await Promise.all([loadRegisteredHead(), loadStaticPose(resolvedPoseKey.value)])
    headCtx.value = head
    pose.value = poseData
    status.value = 'ready'
  } catch (error) {
    status.value = 'error'
    errorMessage.value = error instanceof Error ? error.message : '声道剖面数据加载失败'
  }
})

const paths = computed<VocalTractPaths | null>(() => {
  if (!headCtx.value || !pose.value) return null
  return buildVocalTractPaths(pose.value, headCtx.value)
})

/* ------------------------------ 读数 ------------------------------ */

/** 构型键 → 展示名（声母/韵母 + 相位） */
const poseDisplay = computed(() => {
  const key = resolvedPoseKey.value ?? ''
  const phaseSuffix = key.endsWith(':closure') ? '（闭塞持阻）' : key.endsWith(':release') ? '（除阻释放）' : ''
  const bare = key.replace(/:(closure|release)$/, '')
  if (bare.startsWith('initial:')) return `声母 ${bare.slice('initial:'.length)} ${phaseSuffix}`
  if (bare.startsWith('final:')) return `韵母 ${bare.slice('final:'.length)} ${phaseSuffix}`
  return bare + phaseSuffix
})

const aminNote = computed(() => {
  const amin = pose.value?.amin_cm2 ?? 0
  if (amin <= 0.01) return { text: '口腔完全成阻闭合', closed: true }
  if (amin < 0.35) return { text: '口腔较窄（近闭或高元音）', closed: false }
  return { text: '口腔通道畅通', closed: false }
})

const nasalNote = computed(() => {
  const nasal = pose.value?.nasal_cm2 ?? 0
  return nasal > 0.02
    ? { text: '软腭下降，鼻咽通道开放', open: true }
    : { text: '软腭抬升，鼻咽通道闭合', open: false }
})

const formantsText = computed(() => {
  const formants = pose.value?.formants_hz ?? []
  return formants.length ? formants.map((v, idx) => `F${idx + 1} ${Math.round(v)}`).join(' · ') + ' Hz' : '-'
})

const captionTitle = computed(() => `${poseDisplay.value}${pose.value ? ` [${pose.value.ipa}]` : ''}`)
const captionSub = computed(() => {
  if (!pose.value) return ''
  const fStr = pose.value.formants_hz.length ? pose.value.formants_hz.map((v) => Math.round(v)).join('/') : '-'
  return `Amin=${pose.value.amin_cm2.toFixed(3)} cm² | Nasal=${pose.value.nasal_cm2.toFixed(3)} cm² | F1/F2/F3=${fStr} Hz`
})
</script>

<template>
  <figure class="vt-profile" :aria-label="label ?? '声道剖面（VTL 构型）'">
    <div v-if="status === 'loading'" class="vt-state">声道剖面数据加载中……</div>
    <div v-else-if="status === 'error'" class="vt-state is-error">{{ errorMessage }}</div>
    <template v-else-if="paths && pose">
      <VocalTractScene :paths="paths" :nasal-path="headCtx!.nasalPath" :title="captionTitle" :sub="captionSub" :label="label" />

      <figcaption class="readouts">
        <div class="readout">
          <span class="readout-label">构型</span>
          <span class="readout-value">{{ captionTitle }}</span>
        </div>
        <div class="readout">
          <span class="readout-label">最小口腔截面积</span>
          <span class="readout-value">{{ pose.amin_cm2.toFixed(3) }} cm²</span>
          <span class="readout-note" :class="{ closed: aminNote.closed, open: !aminNote.closed }">{{ aminNote.text }}</span>
        </div>
        <div class="readout">
          <span class="readout-label">鼻咽口面积</span>
          <span class="readout-value">{{ pose.nasal_cm2.toFixed(3) }} cm²</span>
          <span class="readout-note" :class="{ open: nasalNote.open }">{{ nasalNote.text }}</span>
        </div>
        <div class="readout">
          <span class="readout-label">理论共振峰</span>
          <span class="readout-value">{{ formantsText }}</span>
          <span class="readout-note">VTL 传递函数求解（48 kHz）</span>
        </div>
        <div class="readout">
          <span class="readout-label">下颌开合角 / 前伸</span>
          <span class="readout-value">{{ pose.ja.toFixed(2) }}° / {{ pose.jx.toFixed(2) }} cm</span>
        </div>
      </figcaption>
    </template>
  </figure>
</template>

<style scoped lang="sass">
.vt-profile
  margin: 0
  max-width: 560px
  width: 100%
  margin-inline: auto

.vt-state
  padding: 24px 0
  text-align: center
  color: var(--vs-sub)
  font-size: 13.5px
  &.is-error
    color: var(--vs-danger-ink)

.readouts
  display: grid
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr))
  gap: 8px
  margin: 10px 0 4px

.readout
  display: flex
  flex-direction: column
  gap: 1px
  background: var(--vs-soft-2)
  border: 1px solid var(--vs-line)
  border-radius: 8px
  padding: 7px 10px

.readout-label
  font-size: 11.5px
  color: var(--vs-sub)

.readout-value
  font-family: Consolas, 'Courier New', monospace
  font-size: 13px
  font-weight: 600
  color: var(--vs-ink)
  overflow-wrap: anywhere

.readout-note
  font-size: 11.5px
  color: var(--vs-sub)
  &.closed
    color: var(--vs-danger-ink)
    font-weight: 600
  &.open
    color: var(--vs-green-d)
    font-weight: 600
</style>
