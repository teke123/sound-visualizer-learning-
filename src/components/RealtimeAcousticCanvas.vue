<script setup lang="ts">
/**
 * RealtimeAcousticCanvas：录音端实时声学反馈画布（FR-907 / FD-03）。
 *
 * - 声调/韵母关（focus='pitch'）主视图为 F0 音高轨迹（半音纵轴，带五度刻度），
 *   声母关（focus='onset'')主视图为时域能量包络，清音送气/摩擦段按谱重心配色；
 *   纯元音韵母关（单韵母与 ai/ao 等复韵母，focus='vowel'）主视图为
 *   RealtimeVowelSpace 元音空间：Hz / Bark
 *   差值 / Lobanov z / 个人空间四种口径随时切换，实时发音点 + 渐隐尾迹；
 *   音量视图（focus='volume'，标定短文等）只画时域能量包络（整幅高度）；
 * - 本组件持有元音追踪 Worker 与帧流展示态（尾迹、当前点、Lobanov 累积统计），
 *   无效帧（静音/未过门限）保持末值并让置信度线性衰减；
 * - 声调/声母关：录音中滚动显示最近 4 秒；停止后整段轨迹定格，供本地试听时
 *   画播放游标回看；
 * - PCM 经 AudioWorklet 采集、Worker 按固定采样步长分析；rAF 只负责绘制。
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRecorderStore } from '@/stores/recorder'
import {
  AdaptivePitchWindow,
  degreeToSemitone,
  hzToSemitone,
  QUIET_RMS_HINT,
  rangeDegreeToSemitone,
  spectralCentroidHz,
  semitoneToHz,
  type PitchRangeHz,
  type AcousticFrame,
  type ToneValue,
} from '@/utils/realtimeAcoustics'
import type { RealtimeTrackFrame, VowelTrackingReply } from '@/workers/vowelTracking.worker'
import RealtimeVowelSpace from '@/components/RealtimeVowelSpace.vue'
import {
  HOLD_LAST_MS,
  RunningStats,
  type LobanovStats,
  type PersonalLobanovStats,
  type RealtimeFrame,
} from '@/utils/realtimeSpace'
import { computeAnchorLobanovModel, type VowelTemplatePoint } from '@/utils/vowelSpaceStats'
import { loadSpeakers } from '@/data/corpus'
import type { VowelSpaceGlobalStats } from '@/api'

const props = withDefaults(
  defineProps<{
    /** 录音进行中；false 时定格整段回看 */
    active: boolean
    /** 主视图：声调/韵母关 'pitch'，声母关 'onset'（包络为主），纯元音韵母关 'vowel'（元音空间），音量视图 'volume'（只画包络） */
    focus?: 'pitch' | 'onset' | 'vowel' | 'volume'
    /** 本关目标调型（可从关卡 pinyin 声调符号推导）；无则不画五度刻度 */
    targetTone?: ToneValue | null
    /** 个人音域（前置标定）：1 度线=ST(fLo)、5 度线=ST(fHi)，画布 ±2 ST（docs §6.1） */
    rangeHz?: PitchRangeHz | null
    /** 试听播放游标（秒）；仅定格回看时生效 */
    playheadSec?: number | null
    takeDurationSec?: number | null
    /** 个人锚点全局统计（vowelSpaceGlobal）：实时元音空间个人口径 z 映射（未标定 null） */
    anchors?: VowelSpaceGlobalStats | null
  }>(),
  { focus: 'pitch', targetTone: null, rangeHz: null, playheadSec: null, takeDurationSec: null, anchors: null },
)

const recorder = useRecorderStore()

const emit = defineEmits<{
  /** 每批元音追踪帧原样转发（含 null 无效帧），供录音面板等消费方画实时轨迹 */
  'vowel-frames': [frames: Array<RealtimeTrackFrame | null>]
}>()

const wrapEl = ref<HTMLDivElement | null>(null)
const canvasEl = ref<HTMLCanvasElement | null>(null)

/* ------------------------------ 展示态（节流） ------------------------------ */

const volumeLevel = ref<'quiet' | 'ok' | 'loud'>('ok')
const currentHz = ref<number | null>(null)
const centroidLabel = ref<string | null>(null)
let headerUpdatedAt = 0

/** 元音空间读数（表头胶囊；与音高读数同样按 120ms 节流刷新） */
const currentVowel = ref<{ f1Hz: number; f2Hz: number } | null>(null)
const vowelPillText = computed(() =>
  currentVowel.value ? `${Math.round(currentVowel.value.f1Hz)} / ${Math.round(currentVowel.value.f2Hz)} Hz` : '—',
)

/* ------------------------------ 个人空间映射与语料模板 ------------------------------ */

/** 服务端 vowelSpaceGlobal → 锚点口径 z 映射统计量（未标定 null） */
const personalStats = computed<PersonalLobanovStats | null>(() => {
  const anchors = props.anchors
  if (!anchors) return null
  return { mean1: anchors.mean1, std1: anchors.std1, mean2: anchors.mean2, std2: anchors.std2 }
})

/** 语料 z 空间元音模板（个人空间参考图层；语料文件应用内只取一次） */
const vowelTemplates = ref<VowelTemplatePoint[]>([])

watch(
  () => props.focus,
  (focus) => {
    if (focus !== 'vowel' || vowelTemplates.value.length > 0) return
    loadSpeakers()
      .then((file) => {
        vowelTemplates.value = computeAnchorLobanovModel(file).templates
      })
      .catch(() => {
        // 语料加载失败：个人空间模板层缺失，实时点与映射不受影响
      })
  },
  { immediate: true },
)

const volumeText = computed(
  () => ({ quiet: '音量偏轻，凑近一点', ok: '音量适中', loud: '爆音！离麦克风远一点' })[volumeLevel.value],
)

/* ------------------------------ 分析与绘制状态（非响应式） ------------------------------ */

const LIVE_WINDOW_SEC = 4
let frames: AcousticFrame[] = []
let analysisWorker: Worker | null = null
let unsubscribePcm: (() => void) | null = null
/** 元音追踪 worker 与其状态（仅 focus='vowel' 启动） */
let vowelWorker: Worker | null = null
let unsubscribeVowelPcm: (() => void) | null = null
/** 元音帧展示态：全程尾迹（画布按 active 取窗）+ 当前点 + Lobanov 累积统计 */
const vowelTrail: RealtimeFrame[] = []
const vowelCurrent = ref<RealtimeFrame | null>(null)
const vowelStats = ref<LobanovStats>({ mean1: 0, std1: 0, mean2: 0, std2: 0 })
const vowelF1Stats = new RunningStats()
const vowelF2Stats = new RunningStats()
/** 尾迹采样间隔（毫秒）：追踪帧率约 50Hz，80ms 取一点足够平滑 */
const TRAIL_POINT_INTERVAL_MS = 80
let vowelHeaderAt = 0
/** 无效帧保持末值的置信度衰减基准（与 demo RealtimePage 同一口径） */
let vowelLastValidAt = 0
let vowelLastValidClarity = 0
let pitchWindow = new AdaptivePitchWindow()
let rafHandle: number | null = null
let lastFrameT = 0
let freqBuf: Uint8Array<ArrayBuffer> | null = null
let cssW = 0
let cssH = 0
let dpr = 1

function resetSession(): void {
  frames = []
  pitchWindow = new AdaptivePitchWindow()
  lastFrameT = 0
  headerUpdatedAt = 0
  currentHz.value = null
  centroidLabel.value = null
  volumeLevel.value = 'ok'
  vowelTrail.length = 0
  vowelCurrent.value = null
  vowelF1Stats.reset()
  vowelF2Stats.reset()
  vowelStats.value = { mean1: 0, std1: 0, mean2: 0, std2: 0 }
  vowelHeaderAt = 0
  vowelLastValidAt = 0
  currentVowel.value = null
}

/* ------------------------------ 实时元音追踪 ------------------------------ */

/**
 * 接收追踪帧并维护展示态（移植自原型 RealtimePage.acceptFrames）：
 * 无效帧保持末值圆点并让置信度随时间线性衰减，超过保持时长后隐藏；
 * 有效帧按采样间隔入尾迹、刷新当前点并累积 Lobanov 统计。
 */
function acceptVowelFrames(framesIn: Array<RealtimeTrackFrame | null>): void {
  const now = performance.now()
  for (const frame of framesIn) {
    if (frame === null) {
      const held = vowelCurrent.value
      if (held) {
        const age = now - vowelLastValidAt
        if (age <= HOLD_LAST_MS) {
          const decay = 1 - Math.max(age, 0) / HOLD_LAST_MS
          vowelCurrent.value = { ...held, clarity: vowelLastValidClarity * decay, wallMs: now }
        } else {
          vowelCurrent.value = null
        }
      }
      continue
    }
    const received: RealtimeFrame = {
      wallMs: now,
      f1Hz: frame.f1Hz,
      f2Hz: frame.f2Hz,
      f3Hz: frame.f3Hz,
      clarity: frame.clarity,
    }
    const lastTrailPoint = vowelTrail.at(-1)
    if (!lastTrailPoint || now - lastTrailPoint.wallMs >= TRAIL_POINT_INTERVAL_MS) vowelTrail.push(received)
    vowelCurrent.value = received
    vowelLastValidAt = now
    vowelLastValidClarity = frame.clarity
    vowelF1Stats.push(frame.f1Hz)
    vowelF2Stats.push(frame.f2Hz)
    if (now - vowelHeaderAt > 120) {
      vowelHeaderAt = now
      currentVowel.value = { f1Hz: frame.f1Hz, f2Hz: frame.f2Hz }
    }
  }
  const s1 = vowelF1Stats.stats
  const s2 = vowelF2Stats.stats
  vowelStats.value = { mean1: s1.mean, std1: s1.std, mean2: s2.mean, std2: s2.std }
}

function stopVowelWorker(): void {
  unsubscribeVowelPcm?.()
  unsubscribeVowelPcm = null
  vowelWorker?.terminate()
  vowelWorker = null
}

function startVowelWorker(sampleRate: number): void {
  stopVowelWorker()
  const worker = new Worker(new URL('../workers/vowelTracking.worker.ts', import.meta.url), { type: 'module' })
  vowelWorker = worker
  worker.postMessage({ type: 'init', sampleRate, recordingStartSample: recorder.getRecordingStartSample() })
  worker.onmessage = ({ data }: MessageEvent<VowelTrackingReply>) => {
    if (vowelWorker !== worker) return
    if (data.type === 'flushed') {
      // 录音尾段已消费完（worker 返回 flushed 后自行终止）
      stopVowelWorker()
      return
    }
    emit('vowel-frames', data.frames)
    acceptVowelFrames(data.frames)
  }
  // PCM 复制转发（不转移所有权）：本订阅仍先于分析 Worker 注册，理由同上。
  unsubscribeVowelPcm = recorder.subscribePcm((samples, startSample) => {
    worker.postMessage({ type: 'pcm', samples, startSample })
  })
}

/* ------------------------------ 帧循环 ------------------------------ */

function startAnalysis(): void {
  const analyser = recorder.getAnalyser()
  if (!analyser) return
  const sampleRate = analyser.context.sampleRate
  const windowSize = 2 ** Math.ceil(Math.log2(Math.max(2048, sampleRate * 3 / 50)))
  // 元音追踪只在 vowel 模式启动；必须先于分析 Worker 注册（见 PCM 复制转发注释）
  if (props.focus === 'vowel') startVowelWorker(sampleRate)
  const worker = new Worker(new URL('../workers/realtimeAcoustics.worker.ts', import.meta.url), { type: 'module' })
  analysisWorker = worker
  worker.postMessage({ type: 'init', sampleRate, windowSize, startSample: recorder.getRecordingStartSample() })
  worker.onmessage = ({ data }: MessageEvent<AcousticFrame[] | { type: 'flushed' }>) => {
    if (analysisWorker !== worker) return
    if (!Array.isArray(data)) {
      worker.terminate()
      analysisWorker = null
      // 录音尾段的 F0 帧已全部到达：定格
      draw()
      return
    }
    for (const frame of data) {
      if (frame.kind === 'unvoicedNoise') {
        freqBuf ??= new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount))
        analyser.getByteFrequencyData(freqBuf)
        frame.centroidHz = spectralCentroidHz(freqBuf, sampleRate)
      }
      frames.push(frame)
      if (frame.f0Hz !== null) {
        pitchWindow.update(hzToSemitone(frame.f0Hz), Math.max(0, frame.t - lastFrameT))
      }
      lastFrameT = frame.t
    }
    const frame = data.at(-1)
    if (!frame) return
    const now = performance.now()
    if (now - headerUpdatedAt > 120) {
      headerUpdatedAt = now
      volumeLevel.value = frame.clipping ? 'loud' : frame.rms < QUIET_RMS_HINT ? 'quiet' : 'ok'
      currentHz.value = frame.f0Hz
      centroidLabel.value =
        frame.kind === 'unvoicedNoise' && frame.centroidHz && frame.centroidHz > 5000
          ? `摩擦偏高频 ≈${(frame.centroidHz / 1000).toFixed(1)}kHz（接近平舌）`
          : frame.kind === 'unvoicedNoise' && frame.centroidHz
            ? `摩擦偏中低频 ≈${(frame.centroidHz / 1000).toFixed(1)}kHz（接近翘舌）`
            : null
    }
  }
  unsubscribePcm = recorder.subscribePcm((samples, startSample) => {
    worker.postMessage({ type: 'pcm', samples, startSample }, [samples.buffer])
  })
}

function loop(): void {
  if (!props.active) return
  draw()
  rafHandle = requestAnimationFrame(loop)
}

function stopLoop(drain = false): void {
  if (rafHandle !== null) cancelAnimationFrame(rafHandle)
  rafHandle = null
  unsubscribePcm?.()
  unsubscribePcm = null
  if (drain && analysisWorker) {
    // 消费已发送的 PCM 后再定格，保留 Worker 队列中的录音尾段。
    // 元音 worker 在 flushed 回复后自行终止。
    analysisWorker.postMessage({ type: 'flush' })
    vowelWorker?.postMessage({ type: 'flush' })
  } else {
    analysisWorker?.terminate()
    analysisWorker = null
    stopVowelWorker()
  }
}

/* ------------------------------ 绘制 ------------------------------ */

const COLOR = {
  voiced: '#cb3a2e',
  head: '#cb3a2e',
  noiseHigh: '#c98746',
  noiseLow: '#c98746',
  silence: '#e8d6bd',
  clip: '#cb3a2e',
  grid: '#f0e3cf',
  text: '#a89078',
} as const

function draw(): void {
  const canvas = canvasEl.value
  const ctx = canvas?.getContext('2d')
  if (!canvas || !ctx || cssW === 0 || cssH === 0) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, cssW, cssH)

  // 元音空间主视图由 RealtimeVowelSpace 组件自绘，本画布只负责音高/包络视图

  if (frames.length === 0) {
    ctx.fillStyle = COLOR.text
    ctx.font = '12px system-ui, sans-serif'
    ctx.textAlign = 'center'
    ctx.fillText(props.active ? '开始发声后这里会出现你的声音' : '本次未录到声音', cssW / 2, cssH / 2)
    return
  }

  const lastT = frames.at(-1)!.t
  const tMin = props.active ? Math.max(0, lastT - LIVE_WINDOW_SEC) : 0
  const tMax = Math.max(lastT, 0.2)
  const padX = 8
  const plotW = cssW - padX * 2
  const xOf = (t: number) => padX + ((t - tMin) / (tMax - tMin)) * plotW

  // 主副视图占比：声调关 F0 为主，声母关包络为主；音量视图只画包络（整幅高度）
  const gap = 10
  const volumeOnly = props.focus === 'volume'
  const f0Ratio = props.focus === 'pitch' ? 0.72 : 0.34
  const f0Top = 12
  const f0H = Math.max(40, (cssH - f0Top - gap - 16) * f0Ratio)
  const envTop = volumeOnly ? f0Top : f0Top + f0H + gap
  const envH = cssH - envTop - 4

  if (!volumeOnly) drawPitchLane(ctx, frames, tMin, tMax, padX, plotW, f0Top, f0H, xOf)
  drawEnvelopeLane(ctx, frames, xOf, envTop, envH, tMin, tMax)

  // 定格回看：试听游标
  if (!props.active && props.playheadSec != null && props.takeDurationSec && props.takeDurationSec > 0) {
    const x = padX + (props.playheadSec / props.takeDurationSec) * plotW
    ctx.strokeStyle = '#4e3a2b'
    ctx.lineWidth = 1.5
    ctx.beginPath()
    ctx.moveTo(x, 4)
    ctx.lineTo(x, cssH - 4)
    ctx.stroke()
  }
}

function drawPitchLane(
  ctx: CanvasRenderingContext2D,
  frames: Array<{ t: number; f0Hz: number | null; weak: boolean }>,
  tMin: number,
  tMax: number,
  padX: number,
  plotW: number,
  top: number,
  height: number,
  xOf: (t: number) => number,
): void {
  const fixed = props.rangeHz
  const stMin = fixed ? hzToSemitone(fixed.fLo) - 2 : pitchWindow.minSt
  const stMax = fixed ? hzToSemitone(fixed.fHi) + 2 : pitchWindow.maxSt
  const yOf = (st: number) => top + height - 4 - ((st - stMin) / (stMax - stMin)) * (height - 8)
  const degreeSt = (d: number) =>
    fixed ? rangeDegreeToSemitone(fixed, d) : degreeToSemitone(pitchWindow.centerSt, d)

  // 度数网格（有目标调型时画五度刻度）
  if (props.targetTone) {
    ctx.font = '10px system-ui, sans-serif'
    ctx.textAlign = 'left'
    for (let d = 1; d <= 5; d += 1) {
      const st = degreeSt(d)
      if (st < stMin || st > stMax) continue
      const y = yOf(st)
      ctx.strokeStyle = COLOR.grid
      ctx.lineWidth = 1
      ctx.beginPath()
      ctx.moveTo(padX, y)
      ctx.lineTo(padX + plotW, y)
      ctx.stroke()
      ctx.fillStyle = COLOR.text
      ctx.fillText(String(d), 2, y + 3)
    }
  } else {
    // 无调型：标出纵轴音高范围（Hz）
    ctx.font = '10px system-ui, sans-serif'
    ctx.textAlign = 'left'
    ctx.fillStyle = COLOR.text
    ctx.fillText(`${Math.round(semitoneToHz(stMax))}Hz`, padX + 2, top + 10)
    ctx.fillText(`${Math.round(semitoneToHz(stMin))}Hz`, padX + 2, top + height - 4)
  }

  // 用户实时轨迹：有声段连线，无声/清音段断开留白；
  // 弱周期延续帧（weak）用同色半透明段区分（docs §6.1）
  ctx.lineWidth = 2.2
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'
  type Seg = { pts: Array<[number, number]>; weak: boolean }
  const segs: Seg[] = []
  let cur: Seg | null = null
  let headX = 0
  let headY = 0
  for (const frame of frames) {
    if (frame.t < tMin - 0.05) continue
    if (frame.f0Hz === null) {
      cur = null
      continue
    }
    const x = xOf(frame.t)
    const y = yOf(hzToSemitone(frame.f0Hz))
    if (cur === null || cur.weak !== frame.weak) {
      // 分段边界共享端点：段首复用上一段末点，视觉连续
      const shared = cur?.pts.at(-1)
      cur = { pts: [], weak: frame.weak }
      if (shared) cur.pts.push(shared)
      segs.push(cur)
    }
    cur.pts.push([x, y])
    headX = x
    headY = y
  }
  for (const seg of segs) {
    if (seg.pts.length < 2) continue
    ctx.strokeStyle = COLOR.voiced
    ctx.globalAlpha = seg.weak ? 0.45 : 1
    ctx.beginPath()
    seg.pts.forEach(([x, y], i) => {
      if (i === 0) ctx.moveTo(x, y)
      else ctx.lineTo(x, y)
    })
    ctx.stroke()
  }
  ctx.globalAlpha = 1

  // 当前发声点（发光圆头）
  if (props.active && headX > 0) {
    ctx.save()
    ctx.shadowColor = COLOR.head
    ctx.shadowBlur = 8
    ctx.fillStyle = COLOR.head
    ctx.beginPath()
    ctx.arc(headX, headY, 3.5, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()
  }
}

function drawEnvelopeLane(
  ctx: CanvasRenderingContext2D,
  frames: Array<{ t: number; rms: number; kind: string; centroidHz: number | null; clipping: boolean }>,
  xOf: (t: number) => number,
  top: number,
  height: number,
  tMin: number,
  tMax: number,
): void {
  const mid = top + height / 2
  const maxRms = 0.35 // 展示满格音量（超过按满格画）
  const nVisible = frames.filter((f) => f.t >= tMin).length || 1
  const barW = Math.max(1, ((xOf(tMax) - xOf(tMin)) / nVisible) * 0.8)
  for (const frame of frames) {
    if (frame.t < tMin) continue
    const halfH = Math.max(1, (Math.min(frame.rms, maxRms) / maxRms) * (height / 2 - 2))
    const x = xOf(frame.t)
    ctx.fillStyle = frame.clipping
      ? COLOR.clip
      : frame.kind === 'voiced'
        ? COLOR.voiced
        : frame.kind === 'unvoicedNoise'
          ? frame.centroidHz && frame.centroidHz > 5000
            ? COLOR.noiseHigh
            : COLOR.noiseLow
          : COLOR.silence
    ctx.fillRect(x - barW / 2, mid - halfH, barW, halfH * 2)
  }
}

/* ------------------------------ 生命周期与尺寸 ------------------------------ */

let resizeObserver: ResizeObserver | null = null

function resize(): void {
  const canvas = canvasEl.value
  const wrap = wrapEl.value
  if (!canvas || !wrap) return
  dpr = window.devicePixelRatio || 1
  cssW = wrap.clientWidth
  cssH = canvas.clientHeight || 150
  canvas.width = Math.round(cssW * dpr)
  canvas.height = Math.round(cssH * dpr)
  draw()
}

watch(
  () => props.active,
  (active) => {
    stopLoop(!active)
    if (active) {
      resetSession()
      startAnalysis()
      resize()
      // 元音空间组件自带动画循环，本画布的 rAF 只服务音高/包络视图
      if (props.focus !== 'vowel') rafHandle = requestAnimationFrame(loop)
    } else {
      draw() // 定格整段
    }
  },
  { immediate: true },
)

// 定格回看时的游标推进 / 窗口变化触发重绘
watch([() => props.playheadSec, () => props.takeDurationSec], () => {
  if (!props.active) draw()
})

watch(canvasEl, (el) => {
  if (!el) return
  resizeObserver?.disconnect()
  resizeObserver = new ResizeObserver(() => resize())
  resizeObserver.observe(el.parentElement ?? el)
  resize()
})

onBeforeUnmount(() => {
  stopLoop()
  resizeObserver?.disconnect()
  resizeObserver = null
})

const ariaLabel = computed(() => {
  const what = props.focus === 'volume' ? '音量' : '音高轨迹与音量'
  return props.active ? `实时声学反馈：${what}` : `刚才录音的${what}（已定格）`
})
</script>

<template>
  <div ref="wrapEl" class="rt-wrap">
    <div class="rt-header">
      <span class="rt-pill" :class="`vol-${volumeLevel}`">● {{ volumeText }}</span>
      <span v-if="focus === 'pitch'" class="rt-pill pitch">
        当前音高 <strong>{{ currentHz !== null ? `${Math.round(currentHz)} Hz` : '—' }}</strong>
      </span>
      <span v-if="focus === 'vowel'" class="rt-pill">
        当前 F1/F2 <strong>{{ vowelPillText }}</strong>
      </span>
      <span v-if="centroidLabel" class="rt-pill centroid">{{ centroidLabel }}</span>
    </div>
    <!-- 元音空间主视图：四种口径切换 + 实时发音点 + 渐隐尾迹 + 定格回看 -->
    <RealtimeVowelSpace
      v-if="focus === 'vowel'"
      :frames="vowelTrail"
      :current="vowelCurrent"
      :stats="vowelStats"
      :active="active"
      :personal="personalStats"
      :templates="vowelTemplates"
      :height="320"
    />
    <canvas v-else ref="canvasEl" class="rt-canvas" :aria-label="ariaLabel"></canvas>
    <p v-if="!active" class="rt-frozen-hint">已定格刚才的整段轨迹：点「试听」可见游标回放，不满意直接重录。</p>
  </div>
</template>

<style scoped lang="sass">
.rt-wrap
  width: 100%

.rt-header
  display: flex
  flex-wrap: wrap
  gap: 6px
  margin-bottom: 6px
  font-size: 12px
  color: var(--vs-sub)

.rt-pill
  display: inline-flex
  align-items: center
  gap: 4px
  padding: 2px 10px
  border-radius: 999px
  background: var(--vs-line)
  strong
    color: var(--vs-ink)
  &.vol-ok
    background: var(--vs-soft)
    color: var(--vs-coffee)
  &.vol-quiet
    background: var(--vs-panel)
    color: var(--vs-amber-ink)
  &.vol-loud
    background: var(--vs-danger-soft)
    color: var(--vs-brand-d)
  &.centroid
    background: var(--vs-brand-soft)
    color: var(--vs-brand-d)

.rt-canvas
  display: block
  width: 100%
  height: 168px
  background: var(--vs-panel)
  border-radius: 8px

.rt-frozen-hint
  margin: 6px 0 0
  font-size: 12px
  color: var(--vs-mute)
</style>
