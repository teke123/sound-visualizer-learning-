<script setup lang="ts">
/** ProcessingStage：检查录音 / 评分中 / 分析曲线（FR-906 / D-19） */
import { computed } from 'vue'
import { QSpinner } from 'quasar'

const props = defineProps<{
  stage?: string | null
}>()

const STAGE_LABELS: Record<string, string> = {
  queued: '排队中',
  signal_check: '检查录音',
  scoring: '评分中',
  analyzing: '分析曲线',
}

const label = computed(() => (props.stage ? STAGE_LABELS[props.stage] ?? '处理中' : '处理中'))
</script>

<template>
  <div class="processing-stage" role="status" aria-live="polite">
    <QSpinner class="stage-spinner" size="32px" color="primary" aria-hidden="true" />
    <div class="stage-text">
      <p class="stage-label">{{ label }}</p>
      <p class="stage-sub muted">结果会保留在声音档案</p>
    </div>
  </div>
</template>

<style scoped lang="sass">
.processing-stage
  display: flex
  align-items: center
  gap: 16px
  padding: 28px 18px
  border: 1px solid var(--vs-line)
  border-radius: 12px
  background: var(--vs-card)

.stage-spinner
  flex-shrink: 0

.stage-label
  margin: 0
  font-size: 17px
  font-weight: 700
  color: var(--vs-coffee)

.stage-sub
  margin: 4px 0 0
  font-size: 13px
  color: var(--vs-mute)
  &.muted
    color: var(--vs-mute-2)
</style>
