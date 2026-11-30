/**
 * 发声质量指标 Worker：累积录音 PCM（主线程复制转发，不转移所有权）与
 * F0 轨迹帧，按节流请求整段计算五项发声质量指标（src/audio/voiceQuality.ts）。
 * PCM 块序号出现缺口时丢弃旧累积（录音中不会发生，仅在异常时重起）。
 */
import { computeVoiceQuality, type VqF0Frame, type VqResult } from '../audio/voiceQuality'

type Message =
  | { type: 'init'; sampleRate: number; recordingStartSample: number }
  | { type: 'pcm'; samples: Float32Array; startSample: number }
  | { type: 'compute'; frames: Array<{ t: number; f0Hz: number | null }>; final: boolean }
  | { type: 'reset' }

const scope = globalThis as unknown as {
  onmessage: ((event: MessageEvent<Message>) => void) | null
  postMessage(message: unknown): void
}

let sampleRate = 0
let recordingStartSample = 0
let chunks: Float32Array[] = []
let baseSample: number | null = null
let nextSample = 0
let f0Frames: VqF0Frame[] = []

function resetAccumulation(): void {
  chunks = []
  baseSample = null
  nextSample = 0
  f0Frames = []
}

scope.onmessage = ({ data }) => {
  if (data.type === 'init') {
    sampleRate = data.sampleRate
    recordingStartSample = data.recordingStartSample
    resetAccumulation()
    return
  }
  if (data.type === 'reset') {
    resetAccumulation()
    return
  }
  if (data.type === 'pcm') {
    if (baseSample === null) {
      baseSample = data.startSample
      nextSample = data.startSample
    } else if (data.startSample !== nextSample) {
      // 序号缺口：丢弃旧累积，从当前块重起（丢弃的仅是异常期间的旧数据）
      resetAccumulation()
      baseSample = data.startSample
      nextSample = data.startSample
    }
    chunks.push(data.samples)
    nextSample = data.startSample + data.samples.length
    return
  }
  // compute（frames 为增量，累积后整段计算）
  if (baseSample === null || chunks.length === 0 || sampleRate <= 0) return
  for (const fr of data.frames) f0Frames.push({ t: fr.t, f0Hz: fr.f0Hz })
  const totalLen = chunks.reduce((sum, c) => sum + c.length, 0)
  const pcm = new Float32Array(totalLen)
  let offset = 0
  for (const chunk of chunks) {
    pcm.set(chunk, offset)
    offset += chunk.length
  }
  const startSec = Math.max(0, (baseSample - recordingStartSample) / sampleRate)
  const result: VqResult = computeVoiceQuality(pcm, sampleRate, f0Frames, {
    startSec,
    endSec: startSec + totalLen / sampleRate,
  })
  scope.postMessage({ type: 'metrics', result, final: data.final })
}
