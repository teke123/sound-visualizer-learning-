<script setup lang="ts">
/**
 * FeedbackScriptCompare：P09 现象反馈统一卡（验收项 AC01）。
 * 左栏规则模板四步；右栏大模型产出：四步话术 + 按音节发音建议；
 * 卡片底部为发音证据区（声学产物，高分跳过大模型时仍然显示）。
 * 大模型话术未生成或不可用时，右栏回落规则模板并明确标注，不编文字、不改字段。
 * ≥1024px 两栏并排；窄屏用页签切换；skipped（高分跳过）时只显示左栏单列。
 */
import { computed, ref } from 'vue'
import { QSpinner } from 'quasar'
import type { AssessmentResult, FourStep, PronunciationAdviceResult } from '@/api'
import FeedbackScriptCard from './FeedbackScriptCard.vue'

const props = defineProps<{
  /** 规则模板产出的四步（后端 fourSteps） */
  ruleSteps: FourStep[]
  /** 大模型生成的四步；未生成时为 null */
  llmSteps?: FourStep[] | null
  /** 大模型状态：ready 已就绪 / pending 生成中 / unavailable 不可用（回落规则）/ skipped 高分跳过 */
  llmStatus?: 'ready' | 'pending' | 'unavailable' | 'skipped'
  /** 按音节发音建议（与大模型话术同一次任务产出，状态独立） */
  advice?: PronunciationAdviceResult
  /** 发音证据（声学测量图像与数据，随评估结果同步返回） */
  evidence?: AssessmentResult['pronunciationEvidence']
  headingLevel?: 'h2' | 'h3'
}>()

const view = ref<'rule' | 'llm'>('rule')

const status = computed(() => props.llmStatus ?? (props.llmSteps?.length ? 'ready' : 'unavailable'))

const skipped = computed(() => status.value === 'skipped')

const llmFallback = computed(() => status.value !== 'ready' || !props.llmSteps?.length)

const llmTitle = computed(() => (llmFallback.value ? '大模型话术（回落规则模板）' : '大模型话术'))

const llmLabel = computed(() => {
  if (llmFallback.value) return '已回落规则模板'
  return '大模型生成'
})

const llmNotice = computed(() => {
  if (status.value === 'pending') return '大模型反馈正在生成，先按规则模板显示。'
  if (status.value === 'unavailable') return '这次没能生成大模型反馈，按规则模板显示。'
  return '大模型基于现象与录音生成，讲法与规则模板可能不同。'
})

const adviceState = computed(() => props.advice?.status ?? 'unavailable')
const adviceItems = computed(() => props.advice?.items ?? [])

const parts = { initial: '声母', final: '韵母', tone: '声调' }
const reasons = {
  poor_audio: '这次录音里听不清这个部位，可以在安静一点的地方再录一次。',
  insufficient_evidence: '这次录音还不足以判断具体偏差，可以再读一遍。',
  conflicting_evidence: '这次还无法可靠判断具体偏差，可以再录一次。',
}

function download(kind: 'measurements' | 'llm_input') {
  const evidence = props.evidence
  if (!evidence) return
  // llm_input 即后端在线链路发给大模型的实际输入（system + context + 音频说明 + 面板图像）
  const value = kind === 'measurements' ? evidence.measurements : evidence.llm_input
  if (!value) return
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${kind}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
</script>

<template>
  <section class="cmp" aria-label="四步话术：规则模板与大模型生成" data-testid="four-step-compare">
    <header class="cmp-head">
      <component :is="headingLevel ?? 'h2'">四步话术</component>
      <p class="cmp-intro">
        同一份检测结论两种写法：规则模板一栏、大模型生成的另一栏，窄屏用页签切换。高分达标时只保留规则话术。
      </p>
    </header>

    <div v-if="!skipped" class="cmp-tabs" role="tablist" aria-label="切换话术来源" data-testid="script-tabs">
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

    <div class="cmp-grid" :class="[skipped ? 'single' : `view-${view}`]">
      <div class="cmp-col col-rule" data-testid="col-rule">
        <FeedbackScriptCard
          :steps="ruleSteps"
          title="规则话术"
          heading-level="h3"
          :show-intro="false"
        />
      </div>
      <div v-if="!skipped" class="cmp-col col-llm" data-testid="col-llm">
        <FeedbackScriptCard
          :steps="llmFallback ? ruleSteps : llmSteps ?? ruleSteps"
          :title="llmTitle"
          :source-label="llmLabel"
          :notice="llmNotice"
          heading-level="h3"
          :show-intro="false"
        />

        <div v-if="adviceState === 'pending'" class="llm-adv-loading" role="status" aria-live="polite">
          <QSpinner class="llm-adv-spinner" size="18px" color="primary" aria-hidden="true" />
          <span>正在生成发音建议…</span>
        </div>
        <template v-else>
          <p v-if="adviceState === 'unavailable' || !adviceItems.length" class="llm-adv-state">
            这次暂无按音节的发音建议。
          </p>
          <div v-else class="llm-adv">
            <p class="llm-adv-title">按音节发音建议</p>
            <ul class="llm-adv-items">
              <li v-for="item in adviceItems" :key="`${item.index}-${item.part}`">
                <strong>{{ item.text }}（{{ item.pinyin }}）· {{ parts[item.part] }}</strong>
                <template v-if="item.status === 'explained'">
                  <p><b>偏误分析：</b>{{ item.analysis }}</p>
                  <p><b>下次怎么做：</b>{{ item.nextAction }}</p>
                </template>
                <p v-else>{{ reasons[item.reasonCode] }}</p>
              </li>
            </ul>
          </div>
        </template>
      </div>
    </div>

    <details v-if="evidence" class="cmp-evidence">
      <summary>查看发音分析图像与数据</summary>
      <p v-if="evidence.status === 'unavailable'">分析状态：{{ evidence.reason }}</p>
      <template v-else>
        <div class="cmp-evidence-downloads">
          <button type="button" @click="download('measurements')">下载测量数据</button>
          <button type="button" @click="download('llm_input')">下载大模型反馈材料</button>
        </div>
        <figure v-for="image in evidence.images" :key="image.name">
          <img :src="image.data_url" :alt="image.name" loading="lazy" />
          <a :href="image.data_url" :download="image.name">下载图像</a>
        </figure>
      </template>
    </details>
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

.cmp-grid.single
  grid-template-columns: 1fr

.llm-adv
  margin-top: 14px

.llm-adv-title
  margin: 0 0 8px
  font-weight: 700
  font-size: 14px

.llm-adv-loading
  display: flex
  align-items: center
  gap: 8px
  margin-top: 14px
  font-size: 13.5px
  color: var(--vs-sub)

.llm-adv-spinner
  flex-shrink: 0

.llm-adv-state, .llm-adv-items p
  margin: 4px 0 0
  line-height: 1.65

.llm-adv-items
  display: grid
  gap: 12px
  list-style: none
  margin: 0
  padding: 0
  font-size: 13.5px
  overflow-wrap: anywhere

.cmp-evidence
  margin-top: 16px
  padding: 14px 16px
  border: 1px solid var(--vs-line, #d6dfe3)
  border-radius: 8px
  overflow-wrap: anywhere

  summary
    cursor: pointer
    font-weight: 600

  .cmp-evidence-downloads
    display: flex
    gap: 12px
    flex-wrap: wrap

  button
    padding: 8px 12px
    cursor: pointer

  figure
    margin: 16px 0

  img
    display: block
    width: 100%
    background: white

  p
    line-height: 1.7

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
