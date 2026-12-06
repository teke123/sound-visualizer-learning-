/**
 * 实时元音追踪 Worker：订阅 PCM（主线程复制转发，不转移所有权），按 50 ms 窗 /
 * 20 ms 帧移做滑动窗增量处理（分析口径与 Praat burg 同构，见 formantEstimator
 * 模块头注释；整体移植自实时声学原型 references/vowel-space-prototype 的
 * src/realtime/vowelTracking.worker.ts，替换旧版 8 kHz 抽取链路）。每窗：
 *   原生率窗 → 流式抗混叠低通（Kaiser sinc，跨窗连续，每样本只滤一次）→
 *   线性插值重采样到 2×共振峰上限（自适应 5000/5500，按 F0 中位数分档）→
 *   MPM 基频（有声判定 + 谐波梳剔除）→ 预加重/高斯窗/Burg LPC → 包络峰选根 →
 *   F1–F4 联合路径搜索（100 ms 前瞻）→ 线性校正 → 3 帧中值平滑 → 输出。
 * 静音（自适应噪声门，realtimeAcoustics）与无周期（清辅音/噪声）帧输出 null
 * （页面清空轨迹）；有声帧经软置信度输出（无带宽硬门限整帧拒绝）。
 *
 * 输出帧附带：
 * - F3/F4 中值（Bark 差值空间的纵轴 Z3−Z2 需要 Z3；F1/F2 平面展示不受影响；
 *   高阶峰无候选时为 null）；
 * - 窗口 RMS（原始线性幅值；通过自适应静音门的帧才输出，能量提示用）。
 * PCM 连续性按「每收到一 chunk 即把期望序号推进到 chunk 末尾」校验
 * （expectedSample = startSample + samples.length）；录音起点之前的样本
 * 跳过（采集链路常开，块可能早于 recordingStartSample，与 PcmWindows 同口径）。
 */
import { applyFormantCorrection } from '../utils/biasCorrection'
import {
  CEILING_FEMALE_HZ,
  FORMANT_HOP_MS,
  FORMANT_WINDOW_MS,
  FormantCeilingController,
  VowelTrackSmoother,
  analysisFrameLength,
  analysisRateForCeiling,
  analyzeFramePoles,
  designResampleKernel,
  envelopePeakCandidates,
  resampleLinear,
  type PoleCandidate,
  type VowelTrackFrame,
} from '../utils/formantEstimator'
import { JointFormantTracker, type JointFormantFrame } from '../utils/jointFormantTracker'
import { AdaptiveNoiseGate, MPMPitchDetector, medianOf } from '../utils/realtimeAcoustics'

/** 有声判定的 MPM 清晰度门限：低于视为清辅音/噪声帧 */
const VOICED_CLARITY_GATE = 0.55
/** 基频合理范围（Hz）：超出视为无声 */
const F0_MIN_HZ = 60
const F0_MAX_HZ = 500

/** 追踪帧：VowelTrackFrame + F3/F4 中值（无候选时为 null）+ 窗口 RMS */
export interface RealtimeTrackFrame extends VowelTrackFrame {
  f3Hz: number | null
  f4Hz: number | null
  /** 窗口 RMS（原始线性幅值；通过自适应静音门的帧才输出，能量提示用） */
  rms: number
}

type Message =
  | { type: 'init'; sampleRate: number; recordingStartSample: number }
  | { type: 'pcm'; samples: Float32Array; startSample: number }
  | { type: 'flush' }

export type VowelTrackingReply =
  | { type: 'frames'; frames: Array<RealtimeTrackFrame | null> }
  | { type: 'flushed' }

const scope = globalThis as unknown as {
  onmessage: ((event: MessageEvent<Message>) => void) | null
  postMessage(message: unknown): void
}

let nativeRate = 0
let recordingStartSample = 0
/** 分析配置（跟随共振峰上限自适应）：分析采样率 = 2×上限 */
let ceilingHz = CEILING_FEMALE_HZ
let analysisRate = analysisRateForCeiling(ceilingHz)
let kernel: Float64Array = new Float64Array(0)
/** 重采样核上下文：hist 为 bufStart 之前的核长−1 个原生样本（滤波跨窗连续） */
let hist: Float32Array = new Float32Array(0)
/** 未消费的原生样本（bufStart 绝对采样序号起）与其滤波结果（同跨度对齐） */
let buf: Float32Array = new Float32Array(0)
let filt: Float64Array = new Float64Array(0)
let bufStart = 0
/** 下一分析窗首的绝对采样序号 */
let nextWindow = 0
/** 下一 chunk 应携带的采样序号（连续性校验，逐 chunk 推进到末尾） */
let expectedSample = 0
let windowSamples = 0
let hopSamples = 0
let analysisFrameSamples = 0
let pitchDetector = new MPMPitchDetector(analysisRate)
let gate = new AdaptiveNoiseGate()
let ceilingController = new FormantCeilingController()
let tracker = new JointFormantTracker()
let smoother = new VowelTrackSmoother()
/** F3/F4 中值缓冲：与 VowelTrackSmoother 同输入序列推进，保证复位口径一致 */
let f3Buffer: number[] = []
let f4Buffer: number[] = []

/** 滤波/累积缓冲复位（序号缺口、init 时调用；跟踪状态由 resetTrackingState 单独清） */
function resetAnalysisBuffers(): void {
  buf = new Float32Array(0)
  filt = new Float64Array(0)
  bufStart = 0
  nextWindow = 0
  hist = new Float32Array(Math.max(0, kernel.length - 1))
}

/** 开始新音频流时复位待确认帧和输出平滑。 */
function resetTrackingState(): void {
  tracker = new JointFormantTracker()
  smoother = new VowelTrackSmoother()
  f3Buffer = []
  f4Buffer = []
}

/** 按上限重建分析侧参数；refilter=true 时用新核对已缓冲样本重滤波 */
function applyCeiling(ceiling: number, refilter: boolean): void {
  ceilingHz = ceiling
  analysisRate = analysisRateForCeiling(ceiling)
  kernel = designResampleKernel(nativeRate, analysisRate)
  analysisFrameSamples = analysisFrameLength(analysisRate)
  pitchDetector = new MPMPitchDetector(analysisRate)
  if (refilter && buf.length > 0) refilterBuffer()
}

/** 用当前核对 buf 全量重滤波（上限切换后的一次性代价；与 appendChunk 同一滤波对齐） */
function refilterBuffer(): void {
  const taps = kernel.length
  const out = new Float64Array(buf.length)
  for (let i = 0; i < buf.length; i += 1) {
    let acc = 0
    for (let k = 0; k < taps; k += 1) {
      const j = i - (taps - 1) + k
      const v = j < 0 ? (j + hist.length >= 0 ? hist[j + hist.length]! : 0) : buf[j]!
      acc += kernel[k]! * v
    }
    out[i] = acc
  }
  filt = out
}

/** 追加一个 PCM chunk，只滤出新样本。hist 始终与 buf 的起点对齐。 */
function appendChunk(samples: Float32Array): void {
  const taps = kernel.length
  const merged = new Float32Array(hist.length + buf.length + samples.length)
  merged.set(hist)
  merged.set(buf, hist.length)
  const previousLength = buf.length
  merged.set(samples, hist.length + previousLength)
  const out = new Float64Array(samples.length)
  for (let i = 0; i < samples.length; i += 1) {
    let acc = 0
    for (let k = 0; k < taps; k += 1) acc += kernel[k]! * merged[previousLength + i + k]!
    out[i] = acc
  }
  buf = merged.subarray(hist.length)
  const mergedFilt = new Float64Array(filt.length + out.length)
  mergedFilt.set(filt, 0)
  mergedFilt.set(out, filt.length)
  filt = mergedFilt
}

/** 并行中值通表：接受帧携带该共振峰时入缓冲取中位数，否则清空（对齐 smoother 复位语义） */
function pushMedian(buffer: number[], value: number | null | undefined): number | null {
  if (value == null) {
    buffer.length = 0
    return null
  }
  buffer.push(value)
  if (buffer.length > 3) buffer.shift()
  return medianOf(buffer)
}

/** 校正已确认的帧，时间和能量沿用原始分析窗。 */
function formatFrame({ t, rms, formants }: JointFormantFrame): RealtimeTrackFrame | null {
  if (!formants) {
    smoother.reset()
    f3Buffer.length = 0
    f4Buffer.length = 0
    return null
  }
  const corrected = applyFormantCorrection({
    f1: formants.f1Hz,
    f2: formants.f2Hz,
    f3: formants.f3Hz,
    f4: formants.f4Hz,
  })
  const smoothed = smoother.push({
    f1Hz: corrected.f1,
    f2Hz: corrected.f2,
    f3Hz: corrected.f3,
    f4Hz: corrected.f4,
    clarity: formants.clarity,
  }, t)
  const f3Hz = pushMedian(f3Buffer, corrected.f3)
  const f4Hz = pushMedian(f4Buffer, corrected.f4)
  if (!smoothed) return null
  // 高阶峰留空后，各中值窗口的样本数可能不同。重叠时采用该帧的联合结果。
  if ((f3Hz !== null && f3Hz <= smoothed.f2Hz) ||
      (f4Hz !== null && f4Hz <= (f3Hz ?? smoothed.f2Hz))) {
    return {
      ...smoothed,
      f1Hz: corrected.f1,
      f2Hz: corrected.f2,
      f3Hz: corrected.f3,
      f4Hz: corrected.f4,
      rms,
    }
  }
  return { ...smoothed, f3Hz, f4Hz, rms }
}

/**
 * 消费所有完整窗：自适应静音门 → 重采样 → F0/有声判定 → Burg 极点 →
 * 峰选 → 跟踪 → 校正 → 中值平滑，返回按时间顺序的帧序列。
 */
function processWindows(): Array<RealtimeTrackFrame | null> {
  const frames: Array<RealtimeTrackFrame | null> = []
  if (nativeRate <= 0 || kernel.length === 0) return frames
  function observe(candidates: PoleCandidate[], t: number, rms: number): void {
    const frame = tracker.push(candidates, ceilingHz, t, rms)
    if (frame) frames.push(formatFrame(frame))
    advanceWindow()
  }
  let retryWindow = false // 上限切换后当前窗用新核重算（不重复过静音门）
  for (;;) {
    if (nextWindow - bufStart + windowSamples > buf.length) break
    const offset = nextWindow - bufStart
    const window = buf.subarray(offset, offset + windowSamples)
    const filteredWindow = filt.subarray(offset, offset + windowSamples)
    // 能量门限在原生采样率上计算；自适应噪声门带滞回与挂起
    let sumSquares = 0
    for (let i = 0; i < window.length; i += 1) sumSquares += window[i]! * window[i]!
    const rms = Math.sqrt(sumSquares / window.length)
    const t = (nextWindow + windowSamples / 2 - recordingStartSample) / nativeRate

    const isRetry = retryWindow
    retryWindow = false
    if (!isRetry && !gate.update(rms)) {
      ceilingController.reset()
      observe([], t, rms)
      continue
    }

    const resampled = resampleLinear(filteredWindow, nativeRate / analysisRate, analysisFrameSamples)
    const pitch = pitchDetector.findPitch(resampled)
    const voiced =
      pitch.hz >= F0_MIN_HZ && pitch.hz <= F0_MAX_HZ && pitch.clarity >= VOICED_CLARITY_GATE
    if (!voiced) {
      observe([], t, rms)
      continue
    }
    // F0 中位数分档切换共振峰上限（Praat default_ceiling 规则）；切换后用新核
    // 重滤波已缓冲样本，当前窗重算一次
    if (!isRetry && ceilingController.update(pitch.hz)) {
      applyCeiling(ceilingController.ceilingHz, true)
      retryWindow = true
      continue
    }

    const frame = analyzeFramePoles(resampled, analysisRate)
    const candidates = frame
      ? envelopePeakCandidates(frame.poles, frame.coefficients, analysisRate, pitch.hz)
      : []
    observe(candidates, t, rms)
  }
  return frames
}

/** 滑动窗前进一个帧移，保留 bufStart 前的滤波历史供上限切换时重滤。 */
function advanceWindow(): void {
  nextWindow += hopSamples
  const drop = nextWindow - bufStart
  if (drop <= hist.length) return // 帧移小于核历史时保留缓冲，后续一并丢弃
  hist = buf.slice(drop - hist.length, drop)
  buf = buf.slice(drop)
  filt = filt.slice(drop)
  bufStart = nextWindow
}

scope.onmessage = ({ data }) => {
  if (data.type === 'init') {
    nativeRate = data.sampleRate
    recordingStartSample = data.recordingStartSample
    expectedSample = recordingStartSample
    windowSamples = Math.round((nativeRate * FORMANT_WINDOW_MS) / 1000)
    hopSamples = Math.round((nativeRate * FORMANT_HOP_MS) / 1000)
    ceilingHz = CEILING_FEMALE_HZ
    ceilingController = new FormantCeilingController()
    gate = new AdaptiveNoiseGate()
    // 先建核（applyCeiling 里建 kernel），再据此初始化滤波上下文 hist：
    // hist 必须有核长−1 个样本，否则逐 chunk 滤波会缺上下文而截断
    applyCeiling(ceilingHz, false)
    resetAnalysisBuffers()
    resetTrackingState()
    return
  }
  if (data.type === 'pcm') {
    let samples = data.samples
    let start = data.startSample
    if (start < recordingStartSample) {
      // 跳过录音开始前的样本（采集链路常开，块可能早于录音起点，
      // 与 PcmWindows 同一口径）；期望序号仍锚在录音起点，不误判缺口
      const skip = Math.min(recordingStartSample - start, samples.length)
      samples = samples.subarray(skip)
      start += skip
      if (samples.length === 0) return
    }
    if (start !== expectedSample) {
      // 序号缺口（异常场景）：丢弃旧累积，从当前块重起
      resetAnalysisBuffers()
      resetTrackingState()
      bufStart = start
      nextWindow = start
    }
    if (samples.length > 0) {
      if (buf.length === 0) {
        bufStart = start
        nextWindow = start
      }
      appendChunk(samples)
    }
    expectedSample = start + samples.length
    const frames = processWindows()
    if (frames.length) scope.postMessage({ type: 'frames', frames } satisfies VowelTrackingReply)
    return
  }
  // 消费残余完整窗，排出待确认帧后通知调用方。
  const frames = processWindows()
  frames.push(...tracker.flush().map(formatFrame))
  if (frames.length) scope.postMessage({ type: 'frames', frames } satisfies VowelTrackingReply)
  scope.postMessage({ type: 'flushed' } satisfies VowelTrackingReply)
}
