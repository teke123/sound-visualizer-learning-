<script setup lang="ts">
/** P03 发音地图（FR-401–404 / FD-13）：三层闯关定位 + 骨架 + 易混对 + ?compare= */
import { computed, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useLevelsStore } from '@/stores/levels'
import { useProgressStore } from '@/stores/progress'
import { useComparePanel } from '@/features/compare'
import { SCENE_LABELS, syncSceneTagFromQuery, useSceneTag } from '@/composables/useSceneTag'
import LayerMap from '@/components/LayerMap.vue'
import ConfusablePairList from '@/components/ConfusablePairList.vue'
import ComparePanel from '@/components/ComparePanel.vue'
import PageState from '@/components/PageState.vue'
import PageHead from '@/components/ui/PageHead.vue'

const levelsStore = useLevelsStore()
const progressStore = useProgressStore()
const compare = useComparePanel()
const route = useRoute()
const { tag: sceneTag } = useSceneTag()

/** AC04：入口标签只改入口与文案，地图内容不变 */
const sceneLabel = computed(() => SCENE_LABELS[sceneTag.value])

watch(
  () => route.query.tag,
  (value) => syncSceneTagFromQuery(value),
  { immediate: true },
)

onMounted(() => {
  if (!levelsStore.loaded) void levelsStore.refresh()
})

const compareOpen = computed(() => compare.pair.value !== null)

function openPair(pair: { a: string; b: string }) {
  void compare.open(pair.a, pair.b)
}
</script>

<template>
  <div class="map-page">
    <PageHead title="发音地图" icon="map" />

    <!-- AC04：从带标签的入口进来时标一下入口，内容仍是同一套 -->
    <p v-if="sceneTag !== 'general'" class="scene-note">
      当前入口：{{ sceneLabel }}（内容与通用入口一致）
    </p>


    <PageState v-if="levelsStore.loading && !levelsStore.loaded" state="loading" />
    <PageState
      v-else-if="levelsStore.error && levelsStore.levels.length === 0"
      state="error"
      :error="levelsStore.error"
      @retry="levelsStore.refresh()"
    />
    <template v-else>
      <LayerMap
        :levels="levelsStore.levels"
        :skeletons="levelsStore.skeletons"
        :completed-ids="progressStore.completedIds"
      />
      <ConfusablePairList :pairs="levelsStore.confusablePairs" :levels-by-id="levelsStore.byId" @compare="openPair" />
    </template>

    <ComparePanel
      :open="compareOpen"
      :detail-a="compare.detailA.value"
      :detail-b="compare.detailB.value"
      :loading="compare.loading.value"
      :error="compare.error.value"
      @close="compare.close()"
    />
  </div>
</template>

<style scoped lang="sass">
.map-page
  display: flex
  flex-direction: column
  gap: 20px

.scene-note
  margin: -8px 0 0
  font-size: 12.5px
  color: var(--vs-sub)
</style>

