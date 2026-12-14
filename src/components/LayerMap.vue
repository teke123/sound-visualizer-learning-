<script setup lang="ts">
/**
 * LayerMap：P03 闯关定位图（FR-401/402/404，FD-13）。
 * 分层按关卡数据生成（单韵母 → 声母 → 拼读 → 韵母），有几层数据渲染几层；
 * 已开放可点进（仅完成标记），骨架仅身份 + 「未开放」；
 * 不承载专业说明与 IPA；完成标记来自进度门面。
 */
import { computed } from 'vue'
import type { LevelSkeleton, LevelSummary } from '@/api'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = withDefaults(
  defineProps<{
    levels: LevelSummary[]
    skeletons?: LevelSkeleton[]
    completedIds?: ReadonlySet<string>
  }>(),
  { skeletons: () => [], completedIds: () => new Set<string>() },
)

interface MapNode {
  id: string
  label: string
  order: number
  published: boolean
  completed: boolean
}

const LAYER_META: Record<string, { name: string }> = {
  vowel: { name: '单韵母' },
  initial: { name: '声母' },
  syllable: { name: '拼读' },
  final: { name: '韵母' },
}

const LAYER_ORDER = ['vowel', 'initial', 'syllable', 'final']

const layers = computed(() => {
  const keys = Array.from(
    new Set([...props.levels, ...props.skeletons].map((item) => String(item.layer))),
  ).sort((a, b) => {
    const ia = LAYER_ORDER.indexOf(a)
    const ib = LAYER_ORDER.indexOf(b)
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib)
  })

  return keys.map((key, index) => {
    const meta = LAYER_META[key] ?? { name: key }
    const published: MapNode[] = [...props.levels]
      .filter((level) => String(level.layer) === key)
      .sort((a, b) => a.order - b.order)
      .map((level) => ({
        id: level.id,
        label: level.targetSound,
        order: level.order,
        published: true,
        completed: props.completedIds.has(level.id),
      }))
    const skeleton: MapNode[] = props.skeletons
      .filter((item) => String(item.layer) === key)
      .sort((a, b) => a.order - b.order)
      .map((item) => ({
        id: item.id,
        label: item.targetSound,
        order: item.order,
        published: false,
        completed: false,
      }))
    const nodes = [...published, ...skeleton].sort((a, b) => a.order - b.order)
    return { key, index, ...meta, nodes }
  })
})
</script>

<template>
  <div class="layer-map">
    <section
      v-for="(layer, index) in layers"
      :key="layer.key"
      class="map-layer"
      :aria-label="layer.name"
    >
      <header class="layer-head">
        <span class="vs-tag">第 {{ index + 1 }} 层</span>
        <h2>{{ layer.name }}</h2>
      </header>
      <div class="layer-nodes">
        <template v-for="node in layer.nodes" :key="node.id">
          <RouterLink
            v-if="node.published"
            :to="{ path: `/learn/${node.id}`, query: { from: 'home' } }"
            class="node"
            :class="{ completed: node.completed }"
            :aria-label="`${node.label}${node.completed ? '（已完成）' : ''}`"
          >
            <span class="node-sound">{{ node.label }}</span>
            <small v-if="node.completed">
              <AppIcon name="check" size="sm" />
              已完成
            </small>
          </RouterLink>
          <span v-else class="node locked" aria-label="未开放">
            <span class="node-sound">{{ node.label }}</span>
            <small>未开放</small>
          </span>
        </template>
      </div>
    </section>
  </div>
</template>

<style scoped lang="sass">
.layer-map
  display: flex
  flex-direction: column
  gap: 16px

.map-layer
  background: var(--vs-card)
  border: 1px solid var(--vs-line)
  border-radius: 8px
  padding: 24px
  box-shadow: var(--vs-sh-1)

.layer-head
  display: flex
  align-items: center
  gap: 8px
  flex-wrap: wrap
  h2
    font-size: 22px
    font-weight: 900
    letter-spacing: -0.3px
    margin: 0

.layer-nodes
  display: flex
  flex-wrap: wrap
  gap: 8px
  margin-top: 16px

.node
  border: 1px solid var(--vs-line2)
  background: var(--vs-card)
  color: var(--vs-ink)
  cursor: pointer
  border-radius: 8px
  padding: 8px 12px
  font-size: 15px
  font-weight: 700
  display: flex
  flex-direction: column
  align-items: flex-start
  justify-content: center
  min-width: 72px
  line-height: 1.4
  text-decoration: none
  transition: border-color 0.16s var(--vs-ease), background 0.16s var(--vs-ease)

.node small
  font-weight: 400
  font-size: 11px
  color: var(--vs-sub)
  display: inline-flex
  align-items: center
  gap: 2px

.node:hover
  border-color: var(--vs-line-strong)
  background: var(--vs-brand-soft)

.node.completed
  border-color: var(--vs-green-line)
  background: var(--vs-green-soft)

.node.completed small
  color: var(--vs-green)

.node.locked
  cursor: not-allowed
  background: var(--vs-panel)
  color: var(--vs-mute)
  border-style: dashed
</style>

