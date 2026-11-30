<script setup lang="ts">
/**
 * VocalTractSequencePlayer：VTL 声道构音动画序列播放器（FR-603 构形内容媒体，component = 'vtl-sequence'）。
 * 播放全音节构音动画（public/articulation/animations，任务 03 离线逐帧烘焙，20 帧/秒）：
 * 播放/暂停、循环、0.25×/0.5×/1× 变速、进度拖动、逐帧步进、关键帧快捷跳转。
 *
 * 数据来源：音节键 → 动画索引校验 → 单序列 JSON 懒加载（进程级缓存，索引先行）。
 * 音节键来源：props.syllable（外部驱动）或经 ArticulationFigure 注册表挂载时媒体条目的
 * mediaId 载荷 `vtl-syllable:<拼音>`（约定见 vocalTractData.ts 模块头）。
 *
 * 全局播放器联动（单向跟随）：stores/player 的新示范音开始播放时，序列回到起点同步播放
 * （起点对齐，不要求帧级对齐）；示范音暂停/结束/停止时序列同步暂停。
 * 遵循 prefers-reduced-motion：挂载时不自动播放、不随播放器自启，由学习者手动播放。
 * 几何与路径计算在 ./vocalTractRenderer（纯 TS），SVG 场景复用 ./VocalTractScene.vue。
 */
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { QBtn, QCheckbox, QSelect } from 'quasar'
import { usePreferredReducedMotion } from '@vueuse/core'
import { usePlayerStore } from '@/stores/player'
import {
  clampFrameIndex,
  frameIndexAtTime,
  loadRegisteredHead,
  loadSyllableSequence,
  sequenceDurationSec,
  syllableFromMediaId,
  type VtlSequence,
} from './vocalTractData'
import { buildVocalTractPaths, type VtlHeadContext, type VocalTractPaths } from './vocalTractRenderer'
import VocalTractScene from './VocalTractScene.vue'

const props = defineProps<{
  /** 音节键（拼写拼音，如 ma、a）；缺省时按 mediaId 载荷解析 */
  syllable?: string
  /** 媒体条目 mediaId（注册表挂载时携带 `vtl-syllable:<拼音>` 载荷） */
  mediaId?: string
  /** 无障碍说明（媒体条目的 altText） */
  label?: string
}>()

const player = usePlayerStore()
const reducedMotion = usePreferredReducedMotion()

const status = ref<'loading' | 'ready' | 'error'>('loading')
const errorMessage = ref('')
const sequence = shallowRef<VtlSequence | null>(null)
const headCtx = shallowRef<VtlHeadContext | null>(null)

const resolvedSyllable = computed(() => props.syllable ?? syllableFromMediaId(props.mediaId))

onMounted(async () => {
  if (!resolvedSyllable.value) {
    status.value = 'error'
    errorMessage.value = '未指定音节键（媒体条目 mediaId 需为 vtl-syllable:<拼音> 载荷）'
    return
  }
  try {
    const [head, seq] = await Promise.all([loadRegisteredHead(), loadSyllableSequence(resolvedSyllable.value)])
    headCtx.value = head
    sequence.value = seq
    status.value = 'ready'
    // usePreferredReducedMotion 返回 'no-preference' | 'reduce'，仅在明确要求减少动画时抑制自动播放
    if (reducedMotion.value !== 'reduce') setPlaying(true)
  } catch (error) {
    status.value = 'error'
    errorMessage.value = error instanceof Error ? error.message : '构音动画数据加载失败'
  }
})

/* ------------------------------ 播放状态 ------------------------------ */

const playing = ref(false)
const looping = ref(true)
const speed = ref(1)
const speedOptions = [
  { label: '0.25×', value: 0.25 },
  { label: '0.5×', value: 0.5 },
  { label: '1×', value: 1 },
]

const frameIndex = ref(0)
/** 播放头（秒）；推进由 rAF 驱动，seek 时与帧序号同步重置 */
let playheadSec = 0
let last = 0
let rafHandle = 0

const frameCount = computed(() => sequence.value?.frame_count ?? 0)
const durationSec = computed(() =>
  sequence.value ? sequenceDurationSec(sequence.value.frame_count, sequence.value.fps) : 0,
)
const currentTime = computed(() => (sequence.value ? sequence.value.frames[frameIndex.value]?.t ?? 0 : 0))
const currentFrame = computed(() => sequence.value?.frames[frameIndex.value] ?? null)

const paths = computed<VocalTractPaths | null>(() => {
  if (!sequence.value || !headCtx.value) return null
  const frame = sequence.value.frames[frameIndex.value]
  return frame ? buildVocalTractPaths(frame, headCtx.value) : null
})

function setPlaying(next: boolean) {
  playing.value = next
  cancelAnimationFrame(rafHandle)
  if (playing.value) {
    last = performance.now()
    rafHandle = requestAnimationFrame(tick)
  }
}

function togglePlay() {
  if (!playing.value && frameIndex.value >= frameCount.value - 1) seek(0)
  setPlaying(!playing.value)
}

/** 定位到帧（暂停状态下拖动进度 / 步进 / 关键帧跳转） */
function seek(index: number) {
  const seq = sequence.value
  if (!seq) return
  frameIndex.value = clampFrameIndex(index, seq.frame_count)
  playheadSec = frameIndex.value / seq.fps
}

function stepFrame(delta: number) {
  setPlaying(false)
  seek(frameIndex.value + delta)
}

function onScrub(value: number) {
  setPlaying(false)
  seek(value)
}

function tick(now: number) {
  const seq = sequence.value
  if (!seq || !playing.value) return
  const maxSec = sequenceDurationSec(seq.frame_count, seq.fps)
  if (maxSec <= 0) {
    setPlaying(false)
    return
  }
  const dt = Math.min((now - last) / 1000, 0.1)
  last = now
  playheadSec += dt * speed.value
  if (playheadSec >= maxSec) {
    if (looping.value) {
      playheadSec %= maxSec
    } else {
      playheadSec = maxSec
      frameIndex.value = seq.frame_count - 1
      setPlaying(false)
      return
    }
  }
  const nextIdx = frameIndexAtTime(playheadSec, seq.fps, seq.frame_count)
  if (nextIdx !== frameIndex.value) frameIndex.value = nextIdx
  rafHandle = requestAnimationFrame(tick)
}

/* ------------------------------ 全局播放器联动 ------------------------------ */

// 单向跟随：每个示范音源首次开始播放时序列回到起点同步播放（起点对齐，不要求帧级对齐）；
// 该源暂停/结束/停止时序列暂停；同一源恢复播放时序列继续。
// reduced-motion 下不自动播放（含联动自启），由学习者手动播放。
let followedSourceKey: string | null = null
watch(
  () => [player.current?.key ?? null, player.state] as const,
  ([key, state]) => {
    if (reducedMotion.value === 'reduce') return
    if (!key) {
      // 播放器已停止（无当前源）：序列跟随暂停
      if (playing.value) setPlaying(false)
      followedSourceKey = null
      return
    }
    if (state === 'playing') {
      if (followedSourceKey !== key) {
        // 新示范音首次播放：从起点同步播放
        followedSourceKey = key
        seek(0)
        setPlaying(true)
      } else if (!playing.value) {
        // 同一示范音恢复播放：序列继续
        setPlaying(true)
      }
    } else if (followedSourceKey === key) {
      // 当前跟随源暂停 / 结束 / 加载中：序列暂停
      setPlaying(false)
    }
  },
)

onBeforeUnmount(() => {
  cancelAnimationFrame(rafHandle)
})

/* ------------------------------ 读数 ------------------------------ */

const aminNote = computed(() => {
  const amin = currentFrame.value?.amin_cm2 ?? 0
  if (amin <= 0.01) return { text: '口腔完全成阻闭合', closed: true }
  if (amin < 0.35) return { text: '口腔较窄（近闭或高元音）', closed: false }
  return { text: '口腔通道畅通', closed: false }
})

const nasalNote = computed(() => {
  const nasal = currentFrame.value?.nasal_cm2 ?? 0
  return nasal > 0.02
    ? { text: '软腭下降，鼻咽通道开放', open: true }
    : { text: '软腭抬升，鼻咽通道闭合', open: false }
})

const formantsText = computed(() => {
  const formants = currentFrame.value?.formants_hz ?? []
  return formants.length ? formants.map((v, idx) => `F${idx + 1} ${Math.round(v)}`).join(' · ') + ' Hz' : '-'
})

const captionSub = computed(() => {
  const frame = currentFrame.value
  if (!frame) return ''
  const fStr = frame.formants_hz.length ? frame.formants_hz.map((v) => Math.round(v)).join('/') : '-'
  return `Amin=${frame.amin_cm2.toFixed(3)} cm² | Nasal=${frame.nasal_cm2.toFixed(3)} cm² | F1/F2/F3=${fStr} Hz`
})

const frameCounter = computed(() => {
  const seq = sequence.value
  if (!seq) return ''
  return `帧 ${frameIndex.value + 1} / ${seq.frame_count} · ${currentTime.value.toFixed(2)}s`
})
</script>

<template>
  <figure class="vt-sequence" :aria-label="label ?? '构音动画（VTL 声道序列）'">
    <div v-if="status === 'loading'" class="vt-state">构音动画数据加载中……</div>
    <div v-else-if="status === 'error'" class="vt-state is-error">{{ errorMessage }}</div>
    <template v-else-if="sequence && paths">
      <VocalTractScene
        :paths="paths"
        :nasal-path="headCtx!.nasalPath"
        :title="sequence.title"
        :sub="captionSub"
        :label="label"
      />

      <div class="stage-row">
        <span class="stage-pill">{{ currentFrame?.active_label ?? '' }}</span>
        <span class="phase-pill">{{ currentFrame?.phase ?? '' }}</span>
        <span class="frame-counter">{{ frameCounter }}</span>
      </div>

      <div class="timeline">
        <input
          class="progress"
          type="range"
          min="0"
          :max="Math.max(0, frameCount - 1)"
          step="1"
          :value="frameIndex"
          aria-label="帧进度"
          :aria-valuetext="`第 ${frameIndex + 1} 帧 / 共 ${frameCount} 帧`"
          @input="onScrub(Number(($event.target as HTMLInputElement).value))"
        />
      </div>

      <div class="transport">
        <QBtn unelevated no-caps color="primary" size="13px" class="transport-btn" :icon="playing ? 'pause' : 'play_arrow'" @click="togglePlay">
          {{ playing ? '暂停' : '播放' }}
        </QBtn>
        <QBtn flat no-caps size="13px" icon="chevron_left" label="上一帧" title="上一帧" @click="stepFrame(-1)" />
        <QBtn flat no-caps size="13px" icon-right="chevron_right" label="下一帧" title="下一帧" @click="stepFrame(1)" />
        <QSelect
          v-model.number="speed"
          :options="speedOptions"
          emit-value
          map-options
          dense
          outlined
          color="primary"
          class="speed-select"
          aria-label="播放速度"
        />
        <QCheckbox v-model="looping" label="循环" dense color="primary" class="loop-check" />
      </div>

      <div v-if="sequence.keyframes.length" class="keyframe-bar">
        <span class="keyframe-label">关键帧：</span>
        <button
          v-for="kf in sequence.keyframes"
          :key="kf.pose"
          type="button"
          class="kf-chip"
          :aria-label="`跳转到关键帧 ${kf.label}`"
          @click="onScrub(kf.frame)"
        >
          {{ kf.label }}（第 {{ kf.frame + 1 }} 帧）
        </button>
      </div>

      <figcaption class="readouts">
        <div class="readout">
          <span class="readout-label">最小口腔截面积</span>
          <span class="readout-value">{{ (currentFrame?.amin_cm2 ?? 0).toFixed(3) }} cm²</span>
          <span class="readout-note" :class="{ closed: aminNote.closed, open: !aminNote.closed }">{{ aminNote.text }}</span>
        </div>
        <div class="readout">
          <span class="readout-label">鼻咽口面积</span>
          <span class="readout-value">{{ (currentFrame?.nasal_cm2 ?? 0).toFixed(3) }} cm²</span>
          <span class="readout-note" :class="{ open: nasalNote.open }">{{ nasalNote.text }}</span>
        </div>
        <div class="readout">
          <span class="readout-label">理论共振峰</span>
          <span class="readout-value">{{ formantsText }}</span>
        </div>
        <div class="readout">
          <span class="readout-label">下颌开合角 / 前伸</span>
          <span class="readout-value">{{ (currentFrame?.ja ?? 0).toFixed(2) }}° / {{ (currentFrame?.jx ?? 0).toFixed(2) }} cm</span>
        </div>
      </figcaption>
    </template>
  </figure>
</template>

<style scoped lang="sass">
.vt-sequence
  margin: 0
  max-width: 560px
  width: 100%
  margin-inline: auto

.vt-state
  padding: 24px 0
  text-align: center
  color: var(--vs-sub)
  font-size: 13.5px
  &.is-error
    color: var(--vs-danger-ink)

.stage-row
  display: flex
  align-items: center
  flex-wrap: wrap
  gap: 8px
  margin: 10px 0 6px

.stage-pill
  display: inline-block
  padding: 3px 10px
  border-radius: 6px
  font-size: 13px
  font-weight: 600
  background: var(--vs-brand-soft)
  color: var(--vs-brand-d)
  font-family: var(--font-ipa, inherit)

.phase-pill
  display: inline-block
  padding: 3px 10px
  border-radius: 6px
  font-size: 12px
  background: var(--vs-soft)
  color: var(--vs-ink2)

.frame-counter
  margin-left: auto
  font-family: Consolas, 'Courier New', monospace
  font-size: 12.5px
  color: var(--vs-sub)

.timeline
  .progress
    width: 100%
    accent-color: var(--vs-brand)
    cursor: pointer

.transport
  display: flex
  align-items: center
  flex-wrap: wrap
  gap: 8px
  margin-top: 6px

.transport-btn
  min-height: 32px

.speed-select
  width: 104px

.loop-check
  margin-left: auto

.keyframe-bar
  display: flex
  flex-wrap: wrap
  align-items: center
  gap: 6px
  margin-top: 8px
  font-size: 12px
  color: var(--vs-sub)

.kf-chip
  appearance: none
  border: 1px solid var(--vs-line)
  background: var(--vs-soft-2)
  color: var(--vs-ink2)
  padding: 2px 9px
  border-radius: 999px
  font-size: 12px
  font-family: inherit
  cursor: pointer
  transition: border-color 0.16s ease, color 0.16s ease
  &:hover
    border-color: var(--vs-brand)
    color: var(--vs-brand-d)

.readouts
  display: grid
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr))
  gap: 8px
  margin: 10px 0 4px

.readout
  display: flex
  flex-direction: column
  gap: 1px
  background: var(--vs-soft-2)
  border: 1px solid var(--vs-line)
  border-radius: 8px
  padding: 7px 10px

.readout-label
  font-size: 11.5px
  color: var(--vs-sub)

.readout-value
  font-family: Consolas, 'Courier New', monospace
  font-size: 13px
  font-weight: 600
  color: var(--vs-ink)
  overflow-wrap: anywhere

.readout-note
  font-size: 11.5px
  color: var(--vs-sub)
  &.closed
    color: var(--vs-danger-ink)
    font-weight: 600
  &.open
    color: var(--vs-green-d)
    font-weight: 600

@media (max-width: 440px)
  .transport
    gap: 6px
  .loop-check
    margin-left: 0
</style>
