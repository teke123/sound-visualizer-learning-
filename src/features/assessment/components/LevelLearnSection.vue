<script setup lang="ts">
/**
 * LevelLearnSection：关卡页内容区（level 已就绪，P05 = 学习与录音检测一体，FR-609）。
 * 在此一次性建立 quiz / practice / assessment 流程（level 引用稳定）。
 */
import { computed, onBeforeUnmount, ref, toRef, watch } from 'vue'
import {
  detectionApi, identityApi, mediaUrl, type LevelDetail, type QuizProgress,
  type QuizQuestion, type VowelSpaceGlobalStats,
} from '@/api'
import { useAssessmentFlow } from '@/features/assessment'
import { useContextStore } from '@/stores/context'
import { useRecorderStore } from '@/stores/recorder'
import LevelView from '@/renderers/LevelView.vue'
import LevelNav from '@/components/LevelNav.vue'
import QuizPanel from '@/components/QuizPanel.vue'
import CompactReferenceBar from '@/components/CompactReferenceBar.vue'
import RecorderPanel from './RecorderPanel.vue'
import CalibrationPanel from './CalibrationPanel.vue'
import FeedbackWidget from '@/components/FeedbackWidget.vue'
import InlineResultSection from './InlineResultSection.vue'
import { toneNumberOf, isPureVowelFinal } from '@/phonology/mandarin'
import { corpusKeyOfFinal } from '@/data/corpus'
import { toneOfPinyin, type PitchRangeHz } from '@/utils/realtimeAcoustics'

const props = defineProps<{ level: LevelDetail }>()
const emit = defineEmits<{ (e: 'reload'): void }>()

const recorder = useRecorderStore()
const contextStore = useContextStore()

const levelRef = toRef(props, 'level')
const quizProgress = ref<QuizProgress>()
const quizSaving = ref(false)
const quizError = ref(false)
const localAnswers = ref<Record<string, boolean>>({})
const localCorrect = computed(() => Object.values(localAnswers.value).filter(Boolean).length)
const localAnswered = computed(() => Object.keys(localAnswers.value).length)

watch(() => contextStore.context.accountId, async (accountId, _, onCleanup) => {
  quizProgress.value = undefined
  quizError.value = false
  if (!accountId || !props.level.quizzes?.length) return
  let active = true
  onCleanup(() => { active = false })
  try {
    const response = await identityApi.progress()
    if (active && !quizSaving.value && !quizProgress.value) {
      quizProgress.value = response.data.levels.find((item) => item.levelId === props.level.id)?.quizProgress ?? undefined
    }
  } catch {
    // 单次加载失败不阻止小测，本次作答返回最新进度。
  }
}, { immediate: true })

async function onQuizAnswer({ question, choiceIndex, correct }: {
  question: QuizQuestion; choiceIndex: number; correct: boolean
}) {
  localAnswers.value[question.id] = correct
  const accountId = contextStore.context.accountId
  if (quizSaving.value || !accountId) return
  quizSaving.value = true
  quizError.value = false
  try {
    const response = await identityApi.saveQuizAnswer(props.level.id, question.id, { choiceIndex })
    if (contextStore.context.accountId === accountId) quizProgress.value = response.data.progress
  } catch {
    if (contextStore.context.accountId === accountId) quizError.value = true
  } finally {
    quizSaving.value = false
  }
}

/** 页内结果区当前展示的记录（null = 未提交/已重录，隐藏结果区） */
const activeRecordingId = ref<string | null>(null)

const flow = useAssessmentFlow({
  level: levelRef,
  reloadLevel: async () => {
    emit('reload')
  },
  // 页内结果闭环（docs §3.2）：提交成功不跳转，结果区原地展开并滚动到录音区附近
  onSubmitted: (recordingId) => {
    activeRecordingId.value = recordingId
    document.getElementById('record')?.scrollIntoView({ behavior: 'smooth' })
  },
})

/** 「再录一次」：收起页内结果，回到待录状态 */
function onReRecord() {
  activeRecordingId.value = null
  flow.reRecord()
}

const calibrating = computed(() => flow.state.value === 'calibrating')

/**
 * 录音入口的登录判定：/api/me/context 返回前先按「可录音」渲染，
 * 避免已登录用户在第一帧看到「登录后录音」；真正未登录的点击会被流程拦到登录引导。
 */
const canRecord = computed(() => !contextStore.loaded || contextStore.isAuthenticated)

/** 实时反馈主视图按关卡层聚焦：声母关看送气/摩擦包络，纯元音韵母关（单韵母
 * 与 ai/ao 等复韵母，layer 'vowel' 或 'final'）看元音空间，其余看音高轨迹（FR-907） */
const realtimeFocus = computed<'pitch' | 'onset' | 'vowel'>(() => {
  if (props.level.layer === 'initial') return 'onset'
  if (isPureVowelFinal(props.level.targetSound)) return 'vowel'
  return 'pitch'
})
/** 目标调型：从关卡 pinyin 声调符号推导，推不出则不画五度刻度 */
const realtimeTargetTone = computed(() => toneOfPinyin(props.level.pinyin))

/** 共振峰轨迹图参数：语料韵母键 + 声调（复合韵母关同样有参考曲线） */
const trajectoryVowel = computed(() => corpusKeyOfFinal(props.level.targetSound))
const trajectoryTone = computed(() => toneNumberOf(props.level.pinyin) || 1)

/** 个人音域与元音空间全局统计（已标定时读一次并冻结，练习期间不重建；docs §1/§6.1） */
const realtimeRangeHz = ref<PitchRangeHz | null>(null)
const realtimeVowelSpaceGlobal = ref<VowelSpaceGlobalStats | null>(null)
function loadRealtimeRange() {
  if (!contextStore.isAuthenticated) return Promise.resolve()
  return detectionApi
    .getCalibration()
    .then((info) => {
      const r = info.data.pitchRange
      if (r && typeof r.fLo === 'number' && typeof r.fHi === 'number' && r.fLo < r.fHi) {
        realtimeRangeHz.value = { fLo: r.fLo, fHi: r.fHi }
      }
      realtimeVowelSpaceGlobal.value = info.data.vowelSpaceGlobal ?? null
    })
    .catch(() => {
      /* 未标定/读取失败：回落自适应窗口 */
    })
}
const rangeReady = loadRealtimeRange()

async function startRecording() {
  await rangeReady
  await flow.startRecording()
}

/** 一键直录入口：先等音域数据就绪（通常挂载时已加载完），再走 begin 授权并自动开播 */
async function beginRecording() {
  await rangeReady
  await flow.begin()
}

async function onCalibrationDone() {
  await loadRealtimeRange()
  await flow.onCalibrationDone()
}

/** 直接关闭标定（× / 去登录）：回到待录状态，不进入录音流程 */
function onCalibrationDismiss() {
  flow.reRecord()
}

onBeforeUnmount(() => recorder.release())

</script>

<template>
  <div class="level-learn" :class="{ 'has-quiz': Boolean(level.quizzes?.length) }">
    <!-- 窄屏（<1024px）滚动到 #record 时的顶部紧凑参照栏（docs §3.1 响应式退化），自身 fixed 定位 -->
    <CompactReferenceBar :level="level" />

    <LevelView
      :level="level"
      :media-resolver="mediaUrl"
      :has-result="Boolean(activeRecordingId)"
      :range-hz="realtimeRangeHz"
      :page-scroll="Boolean(level.quizzes?.length)"
    >
      <template #assessment>
        <RecorderPanel
          :state="flow.state.value"
          :recorder-status="recorder.status"
          :elapsed-ms="recorder.elapsedMs"
          :blob-url="recorder.blobUrl"
          :has-take="recorder.hasPendingTake"
          :error="flow.flowError.value"
          :busy="flow.busy.value"
          :recorder-error="recorder.error"
          :authenticated="canRecord"
          :focus="realtimeFocus"
          :target-tone="realtimeTargetTone"
          :range-hz="realtimeRangeHz"
          :trajectory-vowel="trajectoryVowel"
          :trajectory-tone="trajectoryTone"
          :anchors="realtimeVowelSpaceGlobal"
          @begin="beginRecording"
          @login="flow.goLogin"
          @retry-mic="flow.requestMic"
          @start="startRecording"
          @stop="flow.stopRecording"
          @re-record="flow.reRecord"
          @submit="flow.submit"
        />
      </template>

      <template #result>
        <InlineResultSection
          v-if="activeRecordingId"
          :recording-id="activeRecordingId"
          :level-id="level.id"
          :trajectory-vowel="trajectoryVowel"
          :trajectory-tone="trajectoryTone"
          @re-record="onReRecord"
        />
      </template>
    </LevelView>

    <section v-if="level.quizzes?.length" class="quiz-block vs-card" aria-label="听辨小测">
      <h2>听辨小测</h2>
      <QuizPanel
        :questions="level.quizzes"
        :media-resolver="mediaUrl"
        :saving="quizSaving"
        @answer="onQuizAnswer"
      />
      <p v-if="quizError" class="quiz-score" role="alert">作答未保存，请重新选一次。</p>
      <p v-else-if="quizProgress" class="quiz-score" aria-live="polite">
        已完成 {{ quizProgress.answered }} / {{ quizProgress.total }} 题，答对 {{ quizProgress.correct }} 题
      </p>
      <p v-else-if="localAnswered > 0" class="quiz-score" aria-live="polite">
        本次答对 {{ localCorrect }} / {{ localAnswered }} 题
      </p>
      <p v-if="!contextStore.isAuthenticated" class="quiz-lead">登录后可保存小测完成度。</p>
    </section>

    <LevelNav :level="level" />

    <FeedbackWidget :source-page="`/learn/${level.id}`" :level-id="level.id" />

    <CalibrationPanel
      :open="calibrating"
      @done="onCalibrationDone"
      @cancel="flow.onCalibrationCancel"
      @dismiss="onCalibrationDismiss"
    />
  </div>
</template>

<style scoped lang="sass">
.level-learn
  padding-bottom: 4px

/* 听辨小测（AC07）：题目区在底部，独立成卡片 */
.quiz-block
  margin-top: 16px
  padding: 18px 20px

  h2
    margin: 0 0 8px
    font-size: 18px
    font-weight: 900
    letter-spacing: -0.2px

.quiz-lead
  margin: 12px 0 0
  font-size: 13px
  color: var(--vs-sub)
  line-height: 1.7

.quiz-score
  margin: 12px 0 0
  font-size: 13px
  font-weight: 700
  color: var(--vs-brand-d)

/* 桌面工作台：整页高度固定为一屏，LevelView 占满剩余高度，
   下一关与反馈入口留在底部；滚动只发生在 LevelView 右栏内部。 */
@media (min-width: 1024px)
  .level-learn
    height: calc(100dvh - 64px)
    display: flex
    flex-direction: column
    padding-bottom: 0

  .level-learn > :not(.level-view)
    flex: none

  /* 有小测时工作台不再锁一屏：否则小测会把两栏挤扁，改为整页可滚，工作台保底一屏 */
  .level-learn.has-quiz
    height: auto
    min-height: calc(100dvh - 64px)

  .level-learn.has-quiz > .level-view
    min-height: calc(100dvh - 240px)
</style>
