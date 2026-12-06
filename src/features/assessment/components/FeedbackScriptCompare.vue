<script setup lang="ts">
/**
 * FeedbackScriptCompare：P09 四步话术的并排视图（验收项 AC01）。
 * 左栏规则模板、右栏大模型改写；两栏是同一份结论字段
 * （phenomenon / possibleCause / cue / practice），只有文字来源不同。
 * 大模型话术未接入或不可用时，右栏回落规则模板并明确标注，不编文字、不改字段。
 * ≥1024px 两栏并排；窄屏用页签切换，保证一屏只读一栏。
 */
import { computed } from 'vue'
import { ref } from 'vue'
import type { FourStep } from '@/api'
import FeedbackScriptCard from './FeedbackScriptCard.vue'

const props = defineProps<{
  /** 规则模板产出的四步（后端 fourSteps） */
  ruleSteps: FourStep[]
  /** 大模型改写后的四步；接口未接入时为 null */
  llmSteps?: FourStep[] | null
  /** 大模型话术状态：ready 已就绪 / pending 生成中 / unavailable 不可用（回落规则） */
  llmStatus?: 'ready' | 'pending' | 'unavailable'
  headingLevel?: 'h2' | 'h3'
}>()

const view = ref<'rule' | 'llm'>('rule')

const status = computed(() => props.llmStatus ?? (props.llmSteps?.length ? 'ready' : 'unavailable'))

const llmFallback = computed(() => status.value !== 'ready' || !props.llmSteps?.length)

const llmTitle = computed(() => (llmFallback.value ? '大模型话术（回落规则模板）' : '大模型话术'))

const llmLabel = computed(() => {
  if (llmFallback.value) return '已回落规则模板'
  return '大模型改写'
})

const llmNotice = computed(() => {
  if (status.value === 'pending') return '大模型话术正在生成，先按规则模板显示；生成完成后只替换文字，四步字段不变。'
  if (status.value === 'unavailable') return '大模型话术接口暂未接入，按规则模板显示；接入后只替换文字，四步字段保持不变。'
  return '大模型只改写文字，结论字段与规则话术一致。'
})
</script>

<template>
  <section class="cmp" aria-label="四步话术：规则模板与大模型改写" data-testid="four-step-compare">
    <header class="cmp-head">
      <component :is="headingLevel ?? 'h2'">四步话术</component>
      <p class="cmp-intro">
        同一份检测结论两种写法：规则模板一栏、大模型改写的另一栏，窄屏用页签切换。结论字段不变，只换说法。
      </p>
    </header>

    <div class="cmp-tabs" role="tablist" aria-label="切换话术来源" data-testid="script-tabs">
      <button
        type="button"
        role="tab"
        class="cmp-tab"
        :aria-selected="view === 'rule'"
        :class="{ on: view === 'rule' }"
        @click="view = 'rule'"
      >
        规则话术
      </button>
      <button
        type="button"
        role="tab"
        class="cmp-tab"
        :aria-selected="view === 'llm'"
        :class="{ on: view === 'llm' }"
        @click="view = 'llm'"
      >
        大模型话术
      </button>
    </div>

    <div class="cmp-grid" :class="[`view-${view}`]">
      <div class="cmp-col col-rule" data-testid="col-rule">
        <FeedbackScriptCard
          :steps="ruleSteps"
          title="规则话术"
          heading-level="h3"
          :show-intro="false"
        />
      </div>
      <div class="cmp-col col-llm" data-testid="col-llm">
        <FeedbackScriptCard
          :steps="llmFallback ? ruleSteps : llmSteps ?? ruleSteps"
          :title="llmTitle"
          :source-label="llmLabel"
          :notice="llmNotice"
          heading-level="h3"
          :show-intro="false"
        />
      </div>
    </div>
  </section>
</template>

<style scoped lang="sass">
.cmp-head
  h2, h3
    margin: 0
    font-weight: 900
    letter-spacing: -0.3px
  h2
    font-size: 20px
  h3
    font-size: 17px

.cmp-intro
  margin: 8px 0 0
  font-size: 13px
  color: var(--vs-sub)
  line-height: 1.7

.cmp-tabs
  display: none
  gap: 4px
  padding: 4px
  margin-top: 12px
  border-radius: 999px
  background: var(--vs-brand-soft)
  align-self: flex-start

.cmp-tab
  flex: 1
  border: none
  cursor: pointer
  border-radius: 999px
  padding: 7px 14px
  font-family: inherit
  font-size: 13px
  font-weight: 700
  color: var(--vs-brand-d)
  background: transparent
  transition: background 0.18s var(--vs-ease), color 0.18s var(--vs-ease), box-shadow 0.18s var(--vs-ease)

.cmp-tab.on
  background: #fff
  color: var(--vs-ink)
  box-shadow: var(--vs-sh-1)

.cmp-grid
  display: grid
  grid-template-columns: 1fr 1fr
  gap: 16px
  margin-top: 12px
  align-items: start

@media (max-width: 1023px)
  .cmp-tabs
    display: flex

  .cmp-grid
    grid-template-columns: 1fr

  .cmp-grid.view-rule .col-llm
    display: none

  .cmp-grid.view-llm .col-rule
    display: none
</style>

