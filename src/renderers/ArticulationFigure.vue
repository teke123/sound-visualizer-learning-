<script setup lang="ts">
/**
 * ArticulationFigure：构形渲染器（FR-603 / FD-07）。
 * 内容媒体（图/动画/视频）；交互动画经 media[].component 声明，由内置组件注册表渲染（懒加载分包），
 * 未知 component 键退回静态图/视频直出。
 * 纯展示：媒体地址由 props.mediaResolver 提供（公开 /api/media 或预览 /api/preview/media）。
 */
import { computed, defineAsyncComponent, type Component } from 'vue'
import type { Articulation } from '@/api'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = defineProps<{
  articulation: Articulation | null | undefined
  /** mediaId → URL（公开 /api/media 或预览 /api/preview/media） */
  mediaResolver: (mediaId: string) => string
}>()

/** 交互动画内置组件注册表：component 键 → 懒加载组件（按需代码分割） */
const INTERACTIVE_COMPONENTS: Record<string, Component> = {
  // VTL 声道剖面与构音动画（数据载荷经媒体条目 mediaId 前缀携带，见 vocalTractData.ts 模块头）
  'vtl-profile': defineAsyncComponent(() => import('./VocalTractProfileView.vue')),
  'vtl-sequence': defineAsyncComponent(() => import('./VocalTractSequencePlayer.vue')),
}

function interactiveComponent(component: string | null | undefined): Component | null {
  return component ? INTERACTIVE_COMPONENTS[component] ?? null : null
}

const hasMedia = computed(() => (props.articulation?.media ?? []).length > 0)
</script>

<template>
  <section v-if="hasMedia" class="articulation-figure" aria-label="构形">
    <h3 class="fig-title"><AppIcon name="mouth" size="sm" />看见口型</h3>

    <!-- 内容媒体：交互动画组件 / 图 / 动画 / 视频 -->
    <div class="media-view">
      <figure v-for="item in articulation?.media ?? []" :key="item.mediaId" class="media-item" :class="{ interactive: interactiveComponent(item.component) }">
        <component
          :is="interactiveComponent(item.component)"
          v-if="interactiveComponent(item.component)"
          :label="item.altText"
          :media-id="item.mediaId"
        />
        <video v-else-if="item.kind === 'video'" controls :src="mediaResolver(item.mediaId)" preload="none"></video>
        <img v-else :src="mediaResolver(item.mediaId)" :alt="item.altText" loading="lazy" />
        <figcaption v-if="!interactiveComponent(item.component)">{{ item.altText }}</figcaption>
      </figure>
    </div>
  </section>
</template>

<style scoped lang="sass">
.articulation-figure
  background: var(--vs-card)
  border: 1px solid var(--vs-line)
  border-radius: 8px
  padding: 24px
  box-shadow: 0 1px 2px rgba(var(--vs-shadow-rgb), 0.05), 0 1px 3px rgba(var(--vs-shadow-rgb), 0.04)

.fig-title
  display: flex
  align-items: center
  gap: 8px
  margin: 0 0 12px
  font-size: 20px
  font-weight: 900
  letter-spacing: -0.3px

.fig-title .ico,
.fig-title .vs-ico
  color: var(--vs-brand)

.media-view
  display: grid
  gap: 16px
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr))

.media-item
  margin: 0
  img, video
    width: 100%
    border-radius: 8px
    background: var(--vs-soft-2)
  figcaption
    font-size: 13px
    color: var(--vs-sub)
    margin-top: 6px
  &.interactive
    grid-column: 1 / -1
</style>
