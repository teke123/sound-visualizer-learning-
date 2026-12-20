<script setup lang="ts">
/**
 * FeedbackScriptCard：P09 现象反馈统一卡（验收项 AC01）。
 * 四步话术（大模型版可用时优先展示，否则规则模板版）+ 按音节发音建议；
 * 卡片底部为发音证据区（声学产物，高分跳过大模型时仍然显示）。
 * 四步结构固定为「① 现象 → ② 可能环节 → ③ 可感知提示 → ④ 安全短练习」，
 * 与后端 FourStep 的 phenomenon / possibleCause / cue / practice 一一对应。
 * skipped（高分跳过）时不显示发音建议区。
 * 建议就绪时显示「对照上一轮重录」入口（emit retake，由宿主页决定去向：
 * 页内回录音区、独立结果页跳关卡页），并提供对照重录标识。
 */
import { computed } from 'vue'
import { QSpinner } from 'quasar'
import type { AssessmentResult, FourStep, PronunciationAdviceResult } from '@/api'

const props = defineProps<{
  /** 规则模板产出的四步（后端 fourSteps） */
  ruleSteps: FourStep[]
  /** 大模型生成的四步；未生成时为 null */
  llmSteps?: FourStep[] | null
  /** 大模型状态：ready 已就绪 / pending 生成中 / unavailable 不可用 / skipped 高分跳过 */
  llmStatus?: 'ready' | 'pending' | 'unavailable' | 'skipped'
  /** 按音节发音建议 */
  advice?: PronunciationAdviceResult
  /** 发音证据（声学测量图像与数据，随评估结果同步返回） */
  evidence?: AssessmentResult['pronunciationEvidence']
  headingLevel?: 'h2' | 'h3'
  /** 本条录音 id：对照重录交接用（缺省时不显示对照入口） */
  recordingId?: string
  /** 关卡 id：对照重录交接用（缺省时不显示对照入口） */
  levelId?: string
}>()

const emit = defineEmits<{ (e: 'retake'): void }>()

const status = computed(() => props.llmStatus ?? (props.llmSteps?.length ? 'ready' : 'unavailable'))

const skipped = computed(() => status.value === 'skipped')

const llmReady = computed(() => status.value === 'ready' && (props.llmSteps?.length ?? 0) > 0)

/** 展示的四步：大模型版可用时用它，否则用规则模板版 */
const steps = computed(() => (llmReady.value ? props.llmSteps! : props.ruleSteps))

const adviceState = computed(() => props.advice?.status ?? 'unavailable')
const adviceItems = computed(() => props.advice?.items ?? [])

/** 对照重录入口：大模型建议已就绪且宿主页给了录音/关卡标识时可用 */
const canRetake = computed(() =>
  adviceState.value === 'ready' && Boolean(props.recordingId && props.levelId))

/** 本条录音是否为对照重录（提交时携带了上一条录音） */
const followUpOf = computed(() => props.advice?.followUpOf ?? null)

function onRetake() {
  emit('retake')
}

const parts = { initial: '声母', final: '韵母', tone: '声调' }
const reasons = {
  poor_audio: '这次录音里听不清这个部位，可以在安静一点的地方再录一次。',
  insufficient_evidence: '这次录音还不足以判断具体偏差，可以再读一遍。',
  conflicting_evidence: '这次还无法可靠判断具体偏差，可以再录一次。',
}

const FIELDS: Array<{
  key: 'phenomenon' | 'possibleCause' | 'cue' | 'practice'
  index: string
  label: string
}> = [
  { key: 'phenomenon', index: '①', label: '现象' },
  { key: 'possibleCause', index: '②', label: '可能环节' },
  { key: 'cue', index: '③', label: '可感知提示' },
  { key: 'practice', index: '④', label: '安全短练习' },
]

function download(kind: 'measurements' | 'llm_input') {
  const evidence = props.evidence
  if (!evidence) return
  // llm_input 即后端在线链路发给大模型的实际输入（system + context + 音频说明
  // + 面板图像快照 + imageNames 顺序）；类别图数据随证据载荷 images 下发，合并即完整输入
  const value = kind === 'measurements' ? evidence.measurements
    : evidence.llm_input ? { ...evidence.llm_input, images: evidence.images } : null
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
  <section class="script-card vs-card" aria-label="四步话术" data-testid="four-step-card">
    <component :is="headingLevel ?? 'h2'" class="script-title">四步话术</component>

    <p class="script-intro">
      按四步给出：先说你听到了什么，再指可能相关的环节，给一个当场能感觉到的提示，最后是一个安全的短练习。
    </p>

    <p v-if="!steps.length" class="script-empty" data-testid="script-empty">
      这次没有发现需要改进的发音。
    </p>

    <ol v-else class="script-list">
      <li
        v-for="(step, index) in steps"
        :key="index"
        class="script-item"
        data-testid="script-item"
        :data-index="index"
      >
        <p class="script-index">第 {{ index + 1 }} 条</p>
        <div
          v-for="field in FIELDS"
          :key="field.key"
          class="script-row"
          data-testid="script-row"
          :data-field="field.key"
        >
          <span class="script-label">{{ field.index }} {{ field.label }}</span>
          <p class="script-text">{{ step[field.key] || '（这一项本次没有内容）' }}</p>
        </div>
      </li>
    </ol>

    <div v-if="!skipped" class="script-advice">
      <div v-if="adviceState === 'pending'" class="adv-loading" role="status" aria-live="polite">
        <QSpinner class="adv-spinner" size="18px" color="primary" aria-hidden="true" />
        <span>正在生成发音建议…</span>
      </div>
      <template v-else>
        <p v-if="adviceState === 'unavailable' || !adviceItems.length" class="adv-state">
          这次暂无按音节的发音建议。
        </p>
        <div v-else class="adv">
          <p class="adv-title">
            按音节发音建议
            <span v-if="followUpOf" class="adv-followup" data-testid="advice-followup">
              对照重录 · 对比上一条录音
            </span>
          </p>
          <ul class="adv-items">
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
      <div v-if="canRetake" class="adv-retake">
        <button type="button" data-testid="retake-follow-up" @click="onRetake">
          对照上一轮重录
        </button>
        <span class="adv-retake-hint">重录后，大模型会对比两轮的数据、图像与上一轮回复给出反馈。</span>
      </div>
    </div>

    <details v-if="evidence && evidence.status !== 'unavailable'" class="script-evidence">
      <summary>查看发音分析图像与数据</summary>
      <div class="evidence-downloads">
        <button type="button" @click="download('measurements')">下载测量数据</button>
        <button type="button" @click="download('llm_input')">下载大模型反馈材料</button>
      </div>
      <figure v-for="image in evidence.images" :key="image.name">
        <img :src="image.data_url" :alt="image.name" loading="lazy" />
        <a :href="image.data_url" :download="image.name">下载图像</a>
      </figure>
    </details>
  </section>
</template>

<style scoped lang="sass">
.script-card
  padding: 20px

.script-title
  margin: 0
  font-weight: 900
  letter-spacing: -0.3px
  font-size: 20px

.script-intro
  margin: 8px 0 0
  font-size: 13px
  color: var(--vs-sub)
  line-height: 1.7

.script-empty
  margin: 12px 0 0
  font-size: 13.5px
  color: var(--vs-sub)

.script-list
  list-style: none
  margin: 12px 0 0
  padding: 0
  display: flex
  flex-direction: column
  gap: 14px

.script-item
  border-top: 1px solid var(--vs-line)
  padding-top: 12px

.script-item:first-child
  border-top: none
  padding-top: 0

.script-index
  margin: 0 0 6px
  font-size: 12.5px
  font-weight: 700
  color: var(--vs-mute)

.script-row
  display: flex
  gap: 10px
  align-items: baseline
  margin-bottom: 6px

.script-row:last-child
  margin-bottom: 0

.script-label
  flex: none
  width: 6.6em
  font-size: 13px
  font-weight: 700
  color: var(--vs-ink)

.script-text
  margin: 0
  font-size: 13.5px
  color: var(--vs-ink2)
  line-height: 1.7

.adv
  margin-top: 14px

.adv-title
  margin: 0 0 8px
  font-weight: 700
  font-size: 14px

.adv-loading
  display: flex
  align-items: center
  gap: 8px
  margin-top: 14px
  font-size: 13.5px
  color: var(--vs-sub)

.adv-spinner
  flex-shrink: 0

.adv-state, .adv-items p
  margin: 4px 0 0
  line-height: 1.65

.adv-title
  display: flex
  align-items: baseline
  gap: 10px
  flex-wrap: wrap

.adv-followup
  font-size: 12px
  font-weight: 700
  color: var(--vs-primary, #1976d2)
  border: 1px solid currentColor
  border-radius: 999px
  padding: 1px 10px

.adv-retake
  margin-top: 14px
  display: flex
  align-items: baseline
  gap: 10px
  flex-wrap: wrap

.adv-retake button
  padding: 6px 14px
  border: 1px solid var(--vs-line, #d6dfe3)
  border-radius: 8px
  background: var(--vs-card, white)
  cursor: pointer
  font-family: inherit
  font-size: 13.5px
  font-weight: 700
  color: var(--vs-ink, #1c2a30)
  &:hover
    border-color: var(--vs-primary, #1976d2)
    color: var(--vs-primary, #1976d2)

.adv-retake-hint
  font-size: 12.5px
  color: var(--vs-sub)

.adv-items
  display: grid
  gap: 12px
  list-style: none
  margin: 0
  padding: 0
  font-size: 13.5px
  overflow-wrap: anywhere

.script-evidence
  margin-top: 16px
  padding: 14px 16px
  border: 1px solid var(--vs-line, #d6dfe3)
  border-radius: 8px
  overflow-wrap: anywhere

  summary
    cursor: pointer
    font-weight: 600

  .evidence-downloads
    display: flex
    gap: 12px
    flex-wrap: wrap

  button
    padding: 0
    border: none
    background: none
    cursor: pointer
    font-family: inherit
    font-size: 12.5px
    color: var(--vs-mute)
    text-decoration: underline
    text-underline-offset: 2px
    &:hover
      color: var(--vs-ink2)

  figure
    margin: 16px 0

  img
    display: block
    width: 100%
    background: white
</style>
