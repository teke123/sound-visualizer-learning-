<script setup lang="ts">
/**
 * ResultBody：检测结果完成态的公共主体（FR-1001–1008）。
 * 关卡页内嵌结果区（InlineResultSection）与独立结果页（ResultPage）共用，
 * 避免同一展示结构两处复制维护：
 *   质量 → 分数 → 音高曲线 / 共振峰 / 元音空间与轨迹 / VOT / 频谱图 → 现象与四步。
 * 两页的少量差异经展示参数与插槽消化，不加行为开关：
 *   headingLevel——区块标题层级（独立页 h2、页内 h3）；
 *   formantHeight——共振峰图高度（页内取紧凑值，独立页用图表默认）；
 *   trajectoryVowel / trajectoryTone——调用方从关卡内容推导的语料韵母键与
 *   声调，提供时追加「元音空间（Lobanov 归一化）」与「共振峰轨迹」两卡；
 *   #after-quality 插槽——独立结果页的未标定引导插在质量提示与分数之间（原位置）；
 *   #score-actions 插槽——页内结果在分数旁并排放回放按钮（提供时分数区为横排）。
 * 回放按钮与底部行动区两页摆放位置不同（页内在分数旁、独立页在「回放与下一步」），
 * 由各页自行保留；处理中/失败/404 分支属页面外围，也不在此组件内。
 */
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { useDocumentVisibility } from '@vueuse/core'
import { QCard, QCardSection } from 'quasar'
import {
  DEFAULT_RETRY_AFTER_MS, detectionApi, audioFileUrl, audioSpectrogramPngUrl, mediaUrl,
  type AssessmentResult, type FourStep, type PronunciationAdviceResult,
} from '@/api'
import { isCompoundVowel } from '@/data/corpus'
import QualityVerdict from './QualityVerdict.vue'
import ScoreCard from './ScoreCard.vue'
import PhenomenaList from './PhenomenaList.vue'
import FeedbackScriptCard from './FeedbackScriptCard.vue'
import LobanovVowelSpace from '@/components/LobanovVowelSpace.vue'
import FormantTrajectorySection from './FormantTrajectorySection.vue'

const ToneCurveChart = defineAsyncComponent(() => import('@/renderers/ToneCurveChart.vue'))
const FormantChart = defineAsyncComponent(() => import('@/renderers/FormantChart.vue'))
const VotWaveformChart = defineAsyncComponent(() => import('@/renderers/VotWaveformChart.vue'))

const props = defineProps<{
  /** 检测结果（useRecordingResult 的 result，完成态非空） */
  result: AssessmentResult
  /** 本次录音音频：频谱图与 VOT 波形取数用 */
  audioId: string
  /** 录音记录 id：音高曲线的片段试听等回跳用 */
  recordingId: string
  /** 区块标题层级：独立结果页 h2（默认）、页内结果 h3 */
  headingLevel?: 'h2' | 'h3'
  /** 共振峰图高度（px）：页内结果取紧凑值，独立页用图表默认 */
  formantHeight?: number
  /** 语料韵母键（corpusKeyOfFinal 的结果）：提供时显示 Lobanov 元音空间与轨迹卡 */
  trajectoryVowel?: string | null
  /** 目标声调（轨迹参考曲线按 韵母+声调 取用） */
  trajectoryTone?: number
}>()

/** 对照重录入口（建议区「对照上一轮重录」）：转发给宿主页决定去向 */
const emit = defineEmits<{ (e: 'retake'): void }>()

/* Lobanov 元音空间的用户点：个人锚点口径 z 分数（F2 z 横轴、F1 z 纵轴）；
   raw.f1Mean / f2Mean 作 Hz 附注。无 ok 数据时不画用户点。
   复合韵母关为滑动语义：不画单点，改画用户轨迹（红色）与参考基线轨迹（蓝色）；
   单韵母关维持单点，即使后端同样下发了轨迹字段。 */
const userPoint = computed(() => {
  const formants = props.result.formants
  if (formants?.status !== 'ok' || !formants.user) return null
  return {
    x: formants.user.f2 ?? 0,
    y: formants.user.f1 ?? 0,
    f1Hz: formants.user.raw?.f1Mean ?? undefined,
    f2Hz: formants.user.raw?.f2Mean ?? undefined,
  }
})
const hasUserPoint = computed(() => userPoint.value !== null)
const compoundFinal = computed(() => isCompoundVowel(props.trajectoryVowel ?? ''))
const userTrajectory = computed(() => {
  const formants = props.result.formants
  if (!compoundFinal.value || formants?.status !== 'ok') return null
  const traj = formants.userTrajectory
  return traj && (traj.points?.length ?? 0) > 0 ? traj : null
})
const referenceTrajectory = computed(() => {
  const formants = props.result.formants
  if (!compoundFinal.value || formants?.status !== 'ok') return null
  const traj = formants.referenceTrajectory
  return traj && (traj.points?.length ?? 0) > 0 ? traj : null
})
/* 单点共振峰对比仅对单韵母关成立：复合韵母 ok 报告只有轨迹（user 为空），
   该卡让位给元音空间图上的轨迹对比。 */
const hasFormantPoint = computed(() => {
  const formants = props.result.formants
  return Boolean(formants && (formants.status !== 'ok' || formants.user))
})

// 频谱图按 audioId 读取派生图片，加载失败时给说明而不是留破图；
// 结果（录音）变化时组件内自动重置，免去各页各自处理
const spectrogramError = ref(false)
watch(
  () => props.audioId,
  () => {
    spectrogramError.value = false
  },
)

/**
 * 大模型反馈（AC01）：话术与按音节建议由后端同一次任务异步产出
 * （GET /recordings/{id}/pronunciation-advice），result.llmStatus 为 pending 时
 * 在此轮询，数据经 props 进统一反馈卡；skipped（高分）与 unavailable 不轮询。
 */
type LlmStatus = NonNullable<AssessmentResult['llmStatus']>

const llmSteps = ref<FourStep[] | null>(null)
const llmStatus = ref<LlmStatus>('unavailable')
const advice = ref<PronunciationAdviceResult>({
  status: 'unavailable', items: [], scriptStatus: 'unavailable', script: null,
})
const visibility = useDocumentVisibility()

watch(() => props.result, (r) => {
  const s = r?.llmStatus ?? 'unavailable'
  llmStatus.value = s
  llmSteps.value = null
  const init: PronunciationAdviceResult['status'] = s === 'pending' ? 'pending' : 'unavailable'
  advice.value = { status: init, items: [], scriptStatus: init, script: null }
}, { immediate: true })

watch([() => props.recordingId, visibility, () => llmStatus.value], ([id, docState], _, onCleanup) => {
  if (docState !== 'visible' || llmStatus.value !== 'pending') return
  const controller = new AbortController()
  let timer: number | undefined
  onCleanup(() => {
    controller.abort()
    window.clearTimeout(timer)
  })

  async function fetchFeedback() {
    try {
      const { data } = await detectionApi.getPronunciationAdvice(id, controller.signal)
      if (controller.signal.aborted) return
      advice.value = data
      llmSteps.value = data.script ?? null
      llmStatus.value = data.scriptStatus
      if (data.status === 'pending' || data.scriptStatus === 'pending') {
        timer = window.setTimeout(() => void fetchFeedback(), DEFAULT_RETRY_AFTER_MS)
      }
    } catch {
      if (!controller.signal.aborted) {
        advice.value = { status: 'unavailable', items: [], scriptStatus: 'unavailable', script: null }
        llmStatus.value = 'unavailable'
      }
    }
  }

  void fetchFeedback()
}, { immediate: true })
</script>

<template>
  <!-- 录音质量提示（不拦截评分与可视化） -->
  <QualityVerdict v-if="result.quality" :quality="result.quality" />

  <!-- 页面专属插入位：独立结果页的未标定引导（保持在质量提示与分数之间） -->
  <slot name="after-quality" />

  <!-- 分数：页内结果经 #score-actions 在分数旁并排操作（否则独立页单独满宽展示） -->
  <div v-if="result.score && $slots['score-actions']" class="score-row">
    <ScoreCard :score="result.score" />
    <slot name="score-actions" />
  </div>
  <ScoreCard v-else-if="result.score" :score="result.score" />

  <!-- 图表区：宽屏两列（曲线｜频谱、元音空间｜共振峰轨迹），窄屏单列 -->
  <div class="chart-grid">
  <!-- 音高曲线对比 -->
  <QCard v-if="result.curve" flat bordered class="result-section chart-curve" aria-label="音高曲线对比">
    <QCardSection>
      <component :is="headingLevel ?? 'h2'">音高曲线对比</component>
      <p class="curve-note">曲线按本次音域换算为五度值，展示各音节的音高变化。</p>
      <ToneCurveChart :curve="result.curve" :audio-id="audioId" :recording-id="recordingId" />
    </QCardSection>
  </QCard>

  <!-- 共振峰（单韵母关单点对比；复合韵母关只有轨迹报告，由元音空间图呈现） -->
  <QCard v-if="hasFormantPoint" flat bordered class="result-section chart-formants" aria-label="共振峰对比">
    <QCardSection>
      <component :is="headingLevel ?? 'h2'">共振峰对比</component>
      <FormantChart :formants="result.formants!" :height="formantHeight" />
    </QCardSection>
  </QCard>

  <!-- 元音空间（Lobanov 归一化）：参考说话人语料 + 本次位置/轨迹（个人锚点口径 z 分数） -->
  <QCard v-if="trajectoryVowel" flat bordered class="result-section chart-vowel" aria-label="元音空间">
    <QCardSection>
      <component :is="headingLevel ?? 'h2'">元音空间</component>
      <p class="curve-note">
        淡色小点为各发音人录音，椭圆为每个元音的主要分布范围，橙色点为本次录音的位置，可直接与参考范围比较。
        <template v-if="userTrajectory">
          复合韵母看滑动轨迹：红色折线为本次发音（圆点为起止点，箭头指向收尾元音），
          蓝色折线为示范发音人的基线轨迹，彩色细线为语料各说话人的轨迹。
        </template>
      </p>
      <p v-if="!hasUserPoint && !userTrajectory" class="curve-note">本次结果没有可用的元音位置测量。</p>
      <LobanovVowelSpace
        :highlight-final="trajectoryVowel ?? null"
        :user-point="userPoint"
        :user-trajectory="userTrajectory"
        :reference-trajectory="referenceTrajectory"
        :height="300"
      />
    </QCardSection>
  </QCard>

  <!-- 共振峰轨迹（Lobanov 归一化）：后端轨迹帧 vs 语料参考带（数据由分区组件自取） -->
  <QCard v-if="trajectoryVowel" flat bordered class="result-section chart-track" aria-label="共振峰轨迹">
    <QCardSection>
      <component :is="headingLevel ?? 'h2'">共振峰轨迹</component>
      <p class="curve-note">本次发音各共振峰随时间的变化（蓝色带为参考说话人的均值 ± 1 个标准差范围）。</p>
      <FormantTrajectorySection
        :audio-id="audioId"
        :trajectory-vowel="trajectoryVowel ?? null"
        :trajectory-tone="trajectoryTone"
      />
    </QCardSection>
  </QCard>

  <!-- 送气段波形对比（声母关） -->
  <QCard v-if="result.vot" flat bordered class="result-section chart-vot" aria-label="送气段波形对比">    <QCardSection>
      <component :is="headingLevel ?? 'h2'">送气段波形对比（VOT）</component>
      <p class="curve-note">横轴是时间，高亮区域是清辅音（送气/摩擦）噪声段，竖线是嗓音起始；两者间隔即 VOT——送气声母这段明显更长。</p>
      <VotWaveformChart
        :vot="result.vot"
        :user-audio-url="audioFileUrl(audioId)"
        :reference-audio-url="result.vot.referenceMediaId ? mediaUrl(result.vot.referenceMediaId) : undefined"
      />
    </QCardSection>
  </QCard>

  <!-- 频谱图 -->
  <QCard flat bordered class="result-section chart-spec" aria-label="频谱图">
    <QCardSection>
      <component :is="headingLevel ?? 'h2'">频谱图</component>
      <p class="curve-note">横轴是时间，纵轴是频率，颜色越亮表示这一时刻该频率的能量越强，用来整体查看这次录音的频率能量分布。</p>
      <img
        v-if="!spectrogramError"
        :src="audioSpectrogramPngUrl(audioId)"
        alt="本次录音频谱图（时间×频率热力图）"
        loading="lazy"
        class="spectrogram-img"
        @error="spectrogramError = true"
      />
      <p v-else class="curve-note">频谱图暂时读取不到，可刷新页面重试。</p>
    </QCardSection>
  </QCard>
  </div>

  <!-- 现象与统一反馈卡（AC01）：四步话术 + 按音节发音建议，卡片底部为发音证据区 -->
  <PhenomenaList v-if="result.phenomena" :phenomena="result.phenomena" />

  <FeedbackScriptCard
    v-if="result.fourSteps"
    :rule-steps="result.fourSteps"
    :llm-steps="llmSteps"
    :llm-status="llmStatus"
    :advice="advice"
    :evidence="result.pronunciationEvidence"
    :heading-level="headingLevel ?? 'h2'"
    :recording-id="recordingId"
    :level-id="result.levelId"
    @retake="emit('retake')"
  />
</template>

<style scoped lang="sass">
.result-section
  h2
    font-size: 20px
    font-weight: 900
    letter-spacing: -0.3px
    margin: 0 0 10px
  h3
    font-size: 17px
    font-weight: 800
    letter-spacing: -0.2px
    margin: 0 0 8px

.curve-note
  font-size: 13px
  color: var(--vs-sub)
  margin: 0 0 8px
  line-height: 1.7

.score-row
  display: flex
  align-items: center
  gap: 16px
  flex-wrap: wrap

.spectrogram-img
  max-width: 100%
  border-radius: 8px
  background: var(--vs-card)

/* 图表区：默认单列（等同改造前）；≥1200 两列只并排「曲线｜频谱」，
   元音空间与共振峰轨迹先通栏；≥1440 这两张也并排，整页少滚约一屏。 */
.chart-grid
  display: flex
  flex-direction: column
  gap: 16px

@media (min-width: 1200px)
  .chart-grid
    display: grid
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr)
    gap: 16px
    align-items: start

  .chart-curve
    grid-column: 1
    grid-row: 1

  .chart-spec
    grid-column: 2
    grid-row: 1

  .chart-vowel
    grid-column: 1 / -1
    grid-row: 2

  .chart-track
    grid-column: 1 / -1
    grid-row: 3

  .chart-formants
    grid-column: 1 / -1
    grid-row: 4

  .chart-vot
    grid-column: 1 / -1
    grid-row: 5

@media (min-width: 1440px)
  .chart-vowel
    grid-column: 1
    grid-row: 2

  .chart-track
    grid-column: 2
    grid-row: 2

  .chart-formants
    grid-row: 3

  .chart-vot
    grid-row: 4

</style>

