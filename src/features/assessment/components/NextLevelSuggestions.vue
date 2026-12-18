<script setup lang="ts">
import { computed } from 'vue'
import type { AssessmentResult, LevelSummary } from '@/api'
import { entryQuery } from '@/features/entry/source'
import { useLevelsStore } from '@/stores/levels'
import { useProgressStore } from '@/stores/progress'

const props = defineProps<{ result: AssessmentResult }>()
const levels = useLevelsStore()
const progress = useProgressStore()

interface Suggestion {
  levelId: string
  title: string
  pinyin: string
  state: 'open' | 'closed'
  reasonCode: 'error_initial' | 'error_final' | 'error_tone' | 'weak_level' | 'confusable' | 'next_in_order' | 'first_level'
  reason: string
}

function card(level: LevelSummary, reasonCode: Suggestion['reasonCode'], reason: string): Suggestion {
  return {
    levelId: level.id, title: level.title, pinyin: level.pinyin,
    state: level.availability, reasonCode, reason,
  }
}

// 只认评测明确列出的错音。音高偏平等提示不能直接判为读错。
const errors = new Map<string, Suggestion['reasonCode']>([
  ['initial_error', 'error_initial'], ['final_error', 'error_final'], ['tone_error', 'error_tone'],
])

const suggestion = computed<Suggestion | null>(() => {
  const { levelId, score, phenomena, quality } = props.result
  const current = levels.byId.get(levelId) ?? levels.skeletons.find((item) => item.id === levelId)
  const open = levels.published
  const first = open[0]
  if (!first || !current) return null

  const error = phenomena?.map(({ tag }) => errors.get(tag)).find(Boolean)
  const overall = score?.overall
  const hasError = error || quality.reading?.replaced?.length
  // 读不熟优先于高分。只能推荐关卡库中已有且开放的易混对。
  if (hasError || (overall != null && overall < 70)) {
    for (const { a, b } of levels.confusablePairs) {
      const otherId = a === levelId ? b : b === levelId ? a : null
      if (!otherId || otherId === levelId) continue
      const other = open.find((item) => item.id === otherId)
      if (other) {
        return card(other, error ?? 'confusable', `「${current.targetSound}」和「${other.targetSound}」容易混，先并排听一次`)
      }
    }
  }

  // 读熟（70 至不足 90 分）及无易混对的低分关，按开放顺序向后走。
  if (overall == null || overall < 90) {
    const next = open.find((item) => item.order > current.order)
    if (next) return card(next, 'next_in_order', '下一关，接着往上走')
  }

  // 练熟（90 分起）或已到末关。本次提交可能尚未同步到进度，排除当前关。
  const untried = open.find((item) => item.id !== levelId && !progress.isCompleted(item))
  if (!untried) return card(first, 'first_level', '开放关都练过了，回第一关复习')
  const mastered = overall != null && overall >= 90 && !hasError
  return card(untried, 'weak_level', mastered ? '这一关稳了，换一关试试' : '换一关，试试还没练过的音')
})
</script>

<template>
  <section v-if="suggestion" class="vs-card suggestion" aria-labelledby="suggestion-heading">
    <h2 id="suggestion-heading">下一步练什么</h2>
    <p>{{ suggestion.reason }}</p>
    <RouterLink
      v-if="suggestion.state === 'open'"
      class="vs-btn"
      :to="{ path: `/learn/${suggestion.levelId}`, query: entryQuery('result') }"
    >
      去练习 · {{ suggestion.title }}
    </RouterLink>
    <span v-else>{{ suggestion.title }} 暂未开放</span>
  </section>
</template>

<style scoped lang="sass">
.suggestion
  padding: 20px
  h2
    font-size: 1.125rem
    margin: 0
  p
    margin: 8px 0 16px
</style>
