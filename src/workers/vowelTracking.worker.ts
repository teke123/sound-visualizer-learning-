/**
 * 实时元音追踪 Worker：订阅 PCM（主线程复制转发，不转移所有权），按 40 ms 窗 /
 * 20 ms 帧移做滑动窗增量处理——每窗先抗混叠 FIR 低通 + 抽取到约 8 kHz，
 * 再 LPC 估计 F1/F2，经 3 帧中值平滑与置信门限后输出 VowelTrackFrame 或
 * null（静音/清辅音/带宽超界的帧不输出）。只保留当前窗口前后的少量样本，
 * 不对长缓冲反复全量分析。
 */
import {
  ANALYSIS_TARGET_RATE,
  FORMANT_HOP_MS,
  FORMANT_WINDOW_MS,
  LPC_ORDER,
  VowelTrackSmoother,
  analysisSampleRate,
  decimationFactor,
  designAntiAliasKernel,
  isPlausibleVowel,
  lpcFormants,
  lowPassFilter,
  decimate,
  type FormantEstimate,
  type VowelTrackFrame,
} from '../utils/formantEstimator'
import { SILENCE_RMS_GATE } from '../utils/realtimeAcoustics'

type Message =
  | { type: 'init'; sampleRate: number; recordingStartSample: number }
  | { type: 'pcm'; samples: Float32Array; startSample: number }
  | { type: 'flush' }

export type VowelTrackingReply =
  | { type: 'frames'; frames: Array<VowelTrackFrame | null> }
  | { type: 'flushed' }

const scope = globalThis as unknown as {
  onmessage: ((event: MessageEvent<Message>) => void) | null
  postMessage(message: unknown): void
}

let nativeRate = 0
let recordingStartSample = 0
/** 分析采样率（降采样后）与抽取因子 */
let rate = 0
let factor = 1
/** 抗混叠 FIR 核与上一窗口尾部的滤波上下文（增量处理，消除窗口边界泄漏） */
let kernel: Float64Array | null = null
let context: Float32Array | null = null
/** 尚未消费完的 PCM（窗首对齐 nextSample 绝对采样序号） */
let pending: Float32Array = new Float32Array(0)
let nextSample = 0
let windowSamples = 0
let hopSamples = 0
let smoother = new VowelTrackSmoother()

function resetSession(): void {
  pending = new Float32Array(0)
  smoother = new VowelTrackSmoother()
}

/** 消费所有完整窗：估计 F1/F2 → 置信门限 → 中值平滑，返回按时间顺序的帧序列 */
function processWindows(): Array<VowelTrackFrame | null> {
  const frames: Array<VowelTrackFrame | null> = []
  if (!kernel || !context || nativeRate <= 0) return frames
  while (pending.length >= windowSamples) {
    const window = pending.subarray(0, windowSamples)
    // 能量门限在原生采样率上计算：静音/极轻声帧直接落空
    let sumSquares = 0
    for (let i = 0; i < window.length; i += 1) sumSquares += window[i]! * window[i]!
    const rms = Math.sqrt(sumSquares / window.length)

    const frameAnalysis = decimate(lowPassFilter(window, kernel, context), factor)
    const estimate = lpcFormants(frameAnalysis, rate, LPC_ORDER)
    const accepted: FormantEstimate | null =
      estimate && rms >= SILENCE_RMS_GATE && isPlausibleVowel(estimate) ? estimate : null
    const t = (nextSample + windowSamples / 2 - recordingStartSample) / nativeRate
    frames.push(smoother.push(accepted, t))

    // 本窗尾部作为下一窗的 FIR 上下文；滑动窗前进一个帧移
    context.set(window.subarray(windowSamples - context.length))
    pending = pending.subarray(hopSamples)
    nextSample += hopSamples
  }
  return frames
}

scope.onmessage = ({ data }) => {
  if (data.type === 'init') {
    nativeRate = data.sampleRate
    recordingStartSample = data.recordingStartSample
    factor = decimationFactor(nativeRate, ANALYSIS_TARGET_RATE)
    rate = analysisSampleRate(nativeRate, ANALYSIS_TARGET_RATE)
    kernel = designAntiAliasKernel(nativeRate, ANALYSIS_TARGET_RATE)
    context = new Float32Array(kernel.length - 1)
    windowSamples = Math.round((nativeRate * FORMANT_WINDOW_MS) / 1000)
    hopSamples = Math.round((nativeRate * FORMANT_HOP_MS) / 1000)
    resetSession()
    return
  }
  if (data.type === 'pcm') {
    let samples = data.samples
    let start = data.startSample
    if (start !== nextSample) {
      // 序号缺口（异常场景）：丢弃旧累积，从当前块重起，与音高/发声质量链路同一处理
      resetSession()
      nextSample = start
    }
    if (start < recordingStartSample) {
      // 跳过录音开始前的样本（与 PcmWindows 同一口径）
      const skip = Math.min(recordingStartSample - start, samples.length)
      samples = samples.subarray(skip)
      start += skip
      if (samples.length === 0) {
        nextSample = start
        return
      }
    }
    if (samples.length > 0) {
      if (pending.length === 0) nextSample = start
      const merged = new Float32Array(pending.length + samples.length)
      merged.set(pending, 0)
      merged.set(samples, pending.length)
      pending = merged
    }
    const frames = processWindows()
    if (frames.length) scope.postMessage({ type: 'frames', frames } satisfies VowelTrackingReply)
    return
  }
  // flush：消费残余完整窗后回报；画布收到 flushed 后终止本 Worker
  const frames = processWindows()
  if (frames.length) scope.postMessage({ type: 'frames', frames } satisfies VowelTrackingReply)
  scope.postMessage({ type: 'flushed' } satisfies VowelTrackingReply)
}
