<script setup lang="ts">
/**
 * QuizSection：听辨题组区（关卡页小测 AC07）。
 * 听辨型关卡（mode=listening，只听不说）本区即本关的核心检测环节；
 * 普通关卡挂载在关卡页底部作为听辨小测。作答状态与保存在本组件内闭环。
 */
import { computed, ref, watch } from 'vue'
import { identityApi, mediaUrl, type LevelDetail, type QuizProgress, type QuizQuestion } from '@/api'
import { useContextStore } from '@/stores/context'
import QuizPanel from '@/components/QuizPanel.vue'

const props = defineProps<{ level: LevelDetail }>()
const contextStore = useContextStore()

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
</script>

<template>
  <section class="quiz-block vs-card" aria-label="听辨小测">
    <h2>听辨小测</h2>
    <QuizPanel
      :questions="level.quizzes ?? []"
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
</template>

<style scoped lang="sass">
.quiz-block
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
</style>
