<script setup lang="ts">
/**
 * RealtimeAcousticCanvas：录音端实时声学反馈画布（FR-907 / FD-03）。
 *
 * - 声调/韵母关（focus='pitch'）主视图为 F0 音高轨迹（半音纵轴，带五度刻度），
 *   声母关（focus='onset'')主视图为时域能量包络，清音送气/摩擦段按谱重心配色；
 *   单韵母关（focus='vowel'）主视图为元音空间（F1–F2 共振峰空间）：参考光斑 +
 *   实时小球 + 短尾迹，小球取最近有效帧，清晰度不足或静音/清辅音段置灰；
 * - 录音中滚动显示最近 4 秒；停止后整段轨迹定格，供本地试听时画播放游标回看；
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
import {
  VOWEL_CLARITY_GATE,
  type VowelTrackFrame,
} from '@/utils/formantEstimator'
import type { VowelTrackingReply } from '@/workers/vowelTracking.worker'
import {
  DEFAULT_VOWEL_VIEW,
  MANDARIN_VOWEL_REFS,
  f1ToFraction,
  f2ToFraction,
  fractionToCanvas,
  isInView,
  linearTicks,
  type VowelViewRange,
} from '@/renderers/vowelSpace'
import type { VqMetrics, VqResult } from '@/audio/voiceQuality'

const props = withDefaults(
  defineProps<{
    /** 录音进行中；false 时定格整段回看 */
    active: boolean
    /** 主视图：声调/韵母关 'pitch'，声母关 'onset'（包络为主），单韵母关 'vowel'（元音空间） */
    focus?: 'pitch' | 'onset' | 'vowel'
    /** 本关目标调型（可从关卡 pinyin 声调符号推导）；无则不画五度刻度 */
    targetTone?: ToneValue | null
    /** 个人音域（前置标定）：1 度线=ST(fLo)、5 度线=ST(fHi)，画布 ±2 ST（docs §6.1） */
    rangeHz?: PitchRangeHz | null
    /** 试听播放游标（秒）；仅定格回看时生效 */
    playheadSec?: number | null
    takeDurationSec?: number | null
  }>(),
  { focus: 'pitch', targetTone: null, rangeHz: null, playheadSec: null, takeDurationSec: null },
)

const recorder = useRecorderStore()

const wrapEl = ref<HTMLDivElement | null>(null)
const canvasEl = ref<HTMLCanvasElement | null>(null)

/* ------------------------------ 展示态（节流） ------------------------------ */

const volumeLevel = ref<'quiet' | 'ok' | 'loud'>('ok')
const currentHz = ref<number | null>(null)
const centroidLabel = ref<string | null>(null)
let headerUpdatedAt = 0

/** 发声质量指标读数（每 2 秒刷新；定格后为整段终值） */
const vqMetrics = ref<VqMetrics | null>(null)
const vqFinal = ref(false)
const VQ_REFRESH_MS = 2000

/** 元音空间读数（表头胶囊；与音高读数同样按 120ms 节流刷新） */
const currentVowel = ref<{ f1Hz: number; f2Hz: number } | null>(null)
const vowelPillText = computed(() =>
  currentVowel.value ? `${Math.round(currentVowel.value.f1Hz)} / ${Math.round(currentVowel.value.f2Hz)} Hz` : '—',
)

const volumeText = computed(
  () => ({ quiet: '音量偏轻，凑近一点', ok: '音量适中', loud: '爆音！离麦克风远一点' })[volumeLevel.value],
)

/** 五项指标读数项（值缺失显示 —，title 为通俗口径说明） */
const vqItems = computed(() => {
  const m = vqMetrics.value
  const fmt = (v: number | null, unit = 'dB') => (v === null ? '—' : `${v.toFixed(1)}${unit}`)
  return [
    { key: 'hnr', label: '谐噪比 HNR', text: fmt(m?.hnrDb ?? null), title: '嗓音谐波相对噪声的比值：越高说明嗓音越纯净稳定；偏低提示气声多或环境噪声大' },
    { key: 'cpp', label: '倒谱峰突出度 CPP', text: fmt(m?.cppDb ?? null), title: '嗓音周期性的整体度量：越高说明发声越有周期性；偏低提示嘶哑或气息声' },
    { key: 'h1h2', label: 'H1*−H2*', text: fmt(m?.h1StarMinusH2StarDb ?? null), title: '第一、二谐波能量差（共振峰校正）：偏高提示气声倾向（声门开放较大），偏低提示紧喉倾向' },
    { key: 'h1a1', label: 'H1*−A1*', text: fmt(m?.h1StarMinusA1StarDb ?? null), title: '第一谐波与第一共振峰区能量差（共振峰校正）：偏高提示开嗓/气声倾向，偏低提示嗓音偏紧' },
    { key: 'tilt', label: '谱倾斜', text: fmt(m?.spectralTiltDbPerKhz ?? null, 'dB/kHz'), title: '0.1–4.0 kHz 谱包络斜率：越负表示高频能量越少（嗓音偏软偏气），接近 0 表示高频丰富（嗓音偏亮偏紧）' },
  ]
})

/* ------------------------------ 分析与绘制状态（非响应式） ------------------------------ */

const LIVE_WINDOW_SEC = 4
let frames: AcousticFrame[] = []
let analysisWorker: Worker | null = null
let unsubscribePcm: (() => void) | null = null
/** 发声质量 worker 与其订阅/节流状态 */
let vqWorker: Worker | null = null
let unsubscribeVqPcm: (() => void) | null = null
let vqTimer: number | null = null
let vqSentFrameIdx = 0
/** 元音追踪 worker 与其状态（仅 focus='vowel' 启动） */
let vowelWorker: Worker | null = null
let unsubscribeVowelPcm: (() => void) | null = null
/** 有效元音帧（整段保留：录音中作短尾迹，定格后回看全程轨迹） */
let vowelFrames: VowelTrackFrame[] = []
/** 最近一帧未过置信门限（静音/清辅音）：小球保持位置并置灰 */
let vowelLatestInvalid = false
let vowelHeaderAt = 0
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
  vqMetrics.value = null
  vqFinal.value = false
  vqSentFrameIdx = 0
  vowelFrames = []
  vowelLatestInvalid = false
  vowelHeaderAt = 0
  currentVowel.value = null
}

/* ------------------------------ 发声质量指标 ------------------------------ */

function requestVqCompute(final: boolean): void {
  const worker = vqWorker
  if (!worker) return
  if (!final && vqFinal.value) return
  if (final && vqTimer !== null) {
    window.clearInterval(vqTimer)
    vqTimer = null
  }
  const delta = frames.slice(vqSentFrameIdx).map((f) => ({ t: f.t, f0Hz: f.f0Hz }))
  vqSentFrameIdx = frames.length
  worker.postMessage({ type: 'compute', frames: delta, final })
}

function stopVqWorker(): void {
  if (vqTimer !== null) window.clearInterval(vqTimer)
  vqTimer = null
  unsubscribeVqPcm?.()
  unsubscribeVqPcm = null
  vqWorker?.terminate()
  vqWorker = null
}

function startVqWorker(sampleRate: number): void {
  stopVqWorker()
  const worker = new Worker(new URL('../workers/voiceQuality.worker.ts', import.meta.url), { type: 'module' })
  vqWorker = worker
  worker.postMessage({ type: 'init', sampleRate, recordingStartSample: recorder.getRecordingStartSample() })
  worker.onmessage = ({ data }: MessageEvent<{ type: 'metrics'; result: VqResult; final: boolean }>) => {
    if (vqWorker !== worker) return
    vqMetrics.value = data.result.metrics
    if (data.final) {
      vqFinal.value = true
      stopVqWorker()
    }
  }
  // PCM 复制转发（不转移所有权）：本订阅先于分析 Worker 注册，其后注册的
  // 分析 Worker 订阅会把同一 buffer 转移（detach），此处绝不能 transfer。
  unsubscribeVqPcm = recorder.subscribePcm((samples, startSample) => {
    worker.postMessage({ type: 'pcm', samples, startSample })
  })
  vqTimer = window.setInterval(() => requestVqCompute(false), VQ_REFRESH_MS)
}

/* ------------------------------ 实时元音追踪 ------------------------------ */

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
      // 录音尾段已消费完：定格前收尾（与发声质量终值同款自行终止模式）
      stopVowelWorker()
      draw()
      return
    }
    for (const frame of data.frames) {
      if (frame === null) {
        vowelLatestInvalid = true
        continue
      }
      vowelLatestInvalid = false
      vowelFrames.push(frame)
    }
    const now = performance.now()
    if (now - vowelHeaderAt > 120) {
      vowelHeaderAt = now
      const latest = vowelFrames.at(-1)
      currentVowel.value = latest ? { f1Hz: latest.f1Hz, f2Hz: latest.f2Hz } : null
    }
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
  startVqWorker(sampleRate)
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
      // 录音尾段的 F0 帧已全部到达：请求发声质量整段终值（worker 返回后自行终止）
      requestVqCompute(true)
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
    // 发声质量终值在 flushed 回调里请求；元音 worker 在 flushed 回复后自行终止。
    analysisWorker.postMessage({ type: 'flush' })
    vowelWorker?.postMessage({ type: 'flush' })
  } else {
    analysisWorker?.terminate()
    analysisWorker = null
    stopVqWorker()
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

  // 元音空间主视图：录音未开始也先铺参考系，元音轨迹随后叠加
  if (props.focus === 'vowel') {
    drawVowelSpace(ctx)
    return
  }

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

  // 主副视图占比：声调关 F0 为主，声母关包络为主
  const gap = 10
  const f0Ratio = props.focus === 'pitch' ? 0.72 : 0.34
  const f0Top = 12
  const f0H = Math.max(40, (cssH - f0Top - gap - 16) * f0Ratio)
  const envTop = f0Top + f0H + gap
  const envH = cssH - envTop - 4

  drawPitchLane(ctx, frames, tMin, tMax, padX, plotW, f0Top, f0H, xOf)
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

/* ------------------------------ 元音空间主视图 ------------------------------ */

/** 元音视图配色：沿用本画布暖色 token——参考光斑琥珀、实时小球品牌红 */
const VOWEL_COLOR = {
  frame: '#e3d3b8',
  grid: '#f0e3cf',
  text: '#a89078',
  ink: '#7c6a52',
  refGlow: 'rgba(201, 135, 70, 0.32)',
  refGlowEdge: 'rgba(201, 135, 70, 0)',
  refCore: 'rgba(169, 111, 51, 0.8)',
  trailLine: 'rgba(203, 58, 46, 0.3)',
  ball: '#cb3a2e',
  ballHalo: 'rgba(203, 58, 46, 0.4)',
  ballGray: '#a89078',
  ballGrayHalo: 'rgba(168, 144, 120, 0.24)',
} as const

/** 录音中尾迹时间窗（秒）：只画最近一段，避免整段轨迹糊满参考系；定格后回看全程 */
const VOWEL_TRAIL_SEC = 0.9

const VOWEL_MARGIN = { left: 38, right: 18, top: 16, bottom: 30 }

function drawVowelSpace(ctx: CanvasRenderingContext2D): void {
  const range: VowelViewRange = DEFAULT_VOWEL_VIEW
  const plot = {
    left: VOWEL_MARGIN.left,
    top: VOWEL_MARGIN.top,
    width: cssW - VOWEL_MARGIN.left - VOWEL_MARGIN.right,
    height: cssH - VOWEL_MARGIN.top - VOWEL_MARGIN.bottom,
  }
  const xOf = (f2: number) => fractionToCanvas(f2ToFraction(f2, range, 'linear'), 0, plot).x
  const yOf = (f1: number) => fractionToCanvas(0, f1ToFraction(f1, range, 'linear'), plot).y

  // 绘图区边框与网格刻度
  ctx.strokeStyle = VOWEL_COLOR.frame
  ctx.lineWidth = 1.2
  ctx.strokeRect(plot.left, plot.top, plot.width, plot.height)
  ctx.strokeStyle = VOWEL_COLOR.grid
  ctx.lineWidth = 1
  ctx.font = '10px system-ui, sans-serif'
  ctx.fillStyle = VOWEL_COLOR.text
  for (const tick of linearTicks(range.f1Min, range.f1Max, 200)) {
    const y = yOf(tick)
    ctx.beginPath()
    ctx.moveTo(plot.left, y)
    ctx.lineTo(plot.left + plot.width, y)
    ctx.stroke()
    ctx.textAlign = 'right'
    ctx.fillText(String(tick), plot.left - 5, y + 3)
  }
  for (const tick of linearTicks(range.f2Min, range.f2Max, 500)) {
    const x = xOf(tick)
    ctx.beginPath()
    ctx.moveTo(x, plot.top)
    ctx.lineTo(x, plot.top + plot.height)
    ctx.stroke()
    ctx.textAlign = 'center'
    ctx.fillText(String(tick), x, plot.top + plot.height + 14)
  }

  // 轴标题（语音学方向：横轴舌位前后、纵轴舌位高低）
  ctx.fillStyle = VOWEL_COLOR.text
  ctx.textAlign = 'center'
  ctx.font = '10.5px system-ui, sans-serif'
  ctx.fillText('F2 (Hz) · 左前 → 右后', plot.left + plot.width / 2, cssH - 6)
  ctx.save()
  ctx.translate(11, plot.top + plot.height / 2)
  ctx.rotate(-Math.PI / 2)
  ctx.fillText('F1 (Hz) · 上闭 → 下开', 0, -4)
  ctx.restore()

  // 参考元音光斑 + IPA 标签（数值来自 vowelSpace.ts 烘焙参考点）
  for (const ref of MANDARIN_VOWEL_REFS) {
    if (!isInView(ref, range)) continue
    const x = xOf(ref.f2Hz)
    const y = yOf(ref.f1Hz)
    const glow = ctx.createRadialGradient(x, y, 1, x, y, 15)
    glow.addColorStop(0, VOWEL_COLOR.refGlow)
    glow.addColorStop(1, VOWEL_COLOR.refGlowEdge)
    ctx.fillStyle = glow
    ctx.beginPath()
    ctx.arc(x, y, 15, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = VOWEL_COLOR.refCore
    ctx.beginPath()
    ctx.arc(x, y, 2.6, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = VOWEL_COLOR.ink
    ctx.font = '11.5px system-ui, sans-serif'
    ctx.textAlign = 'center'
    ctx.fillText(ref.ipa, x, y - 8)
  }

  // 实时尾迹：彗星尾样式——细连线 + 按新近度衰减透明度的点；定格后展示整段
  const latest = vowelFrames.at(-1)
  if (latest) {
    const tStart = props.active ? latest.t - VOWEL_TRAIL_SEC : Number.NEGATIVE_INFINITY
    const pts: Array<{ x: number; y: number } | null> = []
    for (const frame of vowelFrames) {
      if (frame.t < tStart) continue
      pts.push(isInView(frame, range) ? { x: xOf(frame.f2Hz), y: yOf(frame.f1Hz) } : null)
    }
    ctx.strokeStyle = VOWEL_COLOR.trailLine
    ctx.lineWidth = 1.5
    ctx.lineJoin = 'round'
    ctx.lineCap = 'round'
    ctx.beginPath()
    let started = false
    for (const pt of pts) {
      if (!pt) {
        started = false
        continue
      }
      if (started) ctx.lineTo(pt.x, pt.y)
      else ctx.moveTo(pt.x, pt.y)
      started = true
    }
    ctx.stroke()
    for (let i = 0; i < pts.length; i += 1) {
      const pt = pts[i]
      if (!pt) continue
      const alpha = 0.12 + 0.55 * ((i + 1) / pts.length)
      ctx.fillStyle = `rgba(203, 58, 46, ${alpha.toFixed(3)})`
      ctx.beginPath()
      ctx.arc(pt.x, pt.y, 1.8, 0, Math.PI * 2)
      ctx.fill()
    }

    // 实时小球：最近有效帧位置；清晰度不足或静音/清辅音段置灰（保持位置不跳动）
    if (isInView(latest, range)) {
      const gray = vowelLatestInvalid || latest.clarity < VOWEL_CLARITY_GATE
      const x = xOf(latest.f2Hz)
      const y = yOf(latest.f1Hz)
      const haloColor = gray ? VOWEL_COLOR.ballGrayHalo : VOWEL_COLOR.ballHalo
      const halo = ctx.createRadialGradient(x, y, 2, x, y, 17)
      halo.addColorStop(0, haloColor)
      halo.addColorStop(1, VOWEL_COLOR.refGlowEdge)
      ctx.fillStyle = halo
      ctx.beginPath()
      ctx.arc(x, y, 17, 0, Math.PI * 2)
      ctx.fill()
      ctx.globalAlpha = gray ? 0.85 : 1
      ctx.fillStyle = gray ? VOWEL_COLOR.ballGray : VOWEL_COLOR.ball
      ctx.beginPath()
      ctx.arc(x, y, gray ? 4 : 5, 0, Math.PI * 2)
      ctx.fill()
      ctx.globalAlpha = 1
    }
  } else {
    // 尚无有效共振峰：提示语
    ctx.fillStyle = VOWEL_COLOR.text
    ctx.font = '12px system-ui, sans-serif'
    ctx.textAlign = 'center'
    ctx.fillText(props.active ? '持续发元音，小球会落到对应的参考光斑附近' : '本次未录到有效元音', plot.left + plot.width / 2, plot.top + plot.height / 2)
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
      rafHandle = requestAnimationFrame(loop)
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
  stopVqWorker()
  resizeObserver?.disconnect()
  resizeObserver = null
})

const ariaLabel = computed(() => {
  if (props.focus === 'vowel') {
    return props.active ? '实时声学反馈：元音空间共振峰位置' : '刚才录音的元音空间轨迹（已定格）'
  }
  return props.active ? '实时声学反馈：音高轨迹与音量' : '刚才录音的音高轨迹与音量（已定格）'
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
    <canvas ref="canvasEl" class="rt-canvas" :class="{ vowel: focus === 'vowel' }" :aria-label="ariaLabel"></canvas>
    <!-- 发声质量指标读数区：录音中每 2 秒刷新，定格后为整段终值 -->
    <div class="rt-vq" aria-label="发声质量指标">
      <span
        v-for="item in vqItems"
        :key="item.key"
        class="rt-vq-pill"
        :title="item.title"
      >
        {{ item.label }} <strong>{{ item.text }}</strong>
      </span>
      <span class="rt-vq-note">
        {{ vqFinal ? '整段终值' : active ? '每 2 秒刷新' : '' }}
        · 校正项按典型共振峰口径
      </span>
    </div>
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
  /* 元音空间是 vowel 模式的主视图：占满更高区域而非缩略图 */
  &.vowel
    height: 320px

.rt-vq
  display: flex
  flex-wrap: wrap
  align-items: center
  gap: 6px
  margin-top: 6px
  font-size: 12px
  color: var(--vs-sub)

.rt-vq-pill
  display: inline-flex
  align-items: center
  gap: 4px
  padding: 2px 10px
  border-radius: 999px
  background: var(--vs-line)
  strong
    color: var(--vs-ink)

.rt-vq-note
  font-size: 11px
  color: var(--vs-mute)

.rt-frozen-hint
  margin: 6px 0 0
  font-size: 12px
  color: var(--vs-mute)
</style>
