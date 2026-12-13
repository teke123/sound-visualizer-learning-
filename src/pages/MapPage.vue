<script setup lang="ts">
/** P03 发音地图（FR-401–404 / FD-13）：三层闯关定位 + 骨架 + 易混对 + ?compare= */
import { computed, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { contentApi, type LevelsResponse } from '@/api'
import { useLevelsStore } from '@/stores/levels'
import { useProgressStore } from '@/stores/progress'
import { useComparePanel } from '@/features/compare'
import { SCENE_LABELS, syncSceneTagFromQuery } from '@/composables/useSceneTag'
import LayerMap from '@/components/LayerMap.vue'
import ConfusablePairList from '@/components/ConfusablePairList.vue'
import ComparePanel from '@/components/ComparePanel.vue'
import PageState from '@/components/PageState.vue'
import PageHead from '@/components/ui/PageHead.vue'

const levelsStore = useLevelsStore()
const progressStore = useProgressStore()
const compare = useComparePanel()
const route = useRoute()
const audience = computed(() => {
  if (route.query.tag === 'exam') return 'exam'
  if (route.query.tag === 'work') return 'workplace'
  return undefined
})

const sceneLabel = computed(() => SCENE_LABELS[route.query.tag === 'work' ? 'work' : 'exam'])
const filtered = shallowRef<LevelsResponse>()
const filteredError = shallowRef<unknown>()
const retryCount = ref(0)

watch(() => route.query.tag, syncSceneTagFromQuery, { immediate: true })
watch([audience, retryCount], async ([selected], _, onCleanup) => {
  filtered.value = undefined
  filteredError.value = undefined
  if (!selected) {
    if (!levelsStore.loaded) void levelsStore.refresh()
    return
  }

  const request = new AbortController()
  onCleanup(() => request.abort())
  try {
    const response = await contentApi.levels(selected, { signal: request.signal })
    if (!request.signal.aborted) filtered.value = response.data
  } catch (err) {
    if (!request.signal.aborted) filteredError.value = err
  }
}, { immediate: true })

const mapLevels = computed(() => audience.value ? filtered.value?.levels ?? [] : levelsStore.levels)
const mapSkeletons = computed(() => audience.value ? filtered.value?.skeleton ?? [] : levelsStore.skeletons)
const mapPairs = computed(() => audience.value ? filtered.value?.confusablePairs ?? [] : levelsStore.confusablePairs)
const mapLevelsById = computed(() => new Map(mapLevels.value.map((level) => [level.id, level])))
const error = computed(() => audience.value ? filteredError.value : levelsStore.error)
const loading = computed(() => audience.value
  ? !filtered.value && !filteredError.value
  : levelsStore.loading && !levelsStore.loaded)

function retry() {
  if (audience.value) retryCount.value += 1
  else void levelsStore.refresh()
}

const compareOpen = computed(() => compare.pair.value !== null)

function openPair(pair: { a: string; b: string }) {
  void compare.open(pair.a, pair.b)
}
</script>

<template>
  <div class="map-page">
    <PageHead title="发音地图" icon="map" />

    <p v-if="audience" class="scene-note">
      {{ sceneLabel }}关卡 · <RouterLink to="/map">查看全部关卡</RouterLink>
    </p>

    <PageState v-if="loading" state="loading" />
    <PageState v-else-if="error && mapLevels.length === 0" state="error" :error="error" @retry="retry" />
    <PageState v-else-if="audience && mapLevels.length === 0" state="empty" text="这个入口暂时没有开放的关卡" />
    <template v-else>
      <LayerMap
        :levels="mapLevels"
        :skeletons="mapSkeletons"
        :completed-ids="progressStore.completedIds"
      />
      <ConfusablePairList :pairs="mapPairs" :levels-by-id="mapLevelsById" @compare="openPair" />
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

