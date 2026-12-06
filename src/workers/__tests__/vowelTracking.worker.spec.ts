/**
 * 实时元音追踪 Worker 消息循环单测：按 AudioWorklet 的实际转发口径驱动
 * （每个渲染量子 128 样本的连续 PCM 块，携带块首绝对采样序号）。验证：
 *  - 连续块攒满 50 ms 分析窗按 20 ms 帧移出帧；F0 中位数分档切换上限后
 *    当前窗用新核重算（不重复出帧）；
 *  - 联合追踪的 100 ms（5 帧）前瞻：流式中只出已确认帧，flush 排出残余帧；
 *  - 输出帧携带 F3/F4 中值与窗口 RMS；
 *  - 序号缺口丢弃旧累积、从缺口块重起；
 *  - 跨 recordingStartSample 的块按 PcmWindows 同口径跳过前置样本。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { RealtimeTrackFrame, VowelTrackingReply } from '../vowelTracking.worker'

const NATIVE_RATE = 48_000
/** AudioWorklet 渲染量子：主线程每次原样转发的样本数 */
const CHUNK = 128
/** 50 ms 窗 / 20 ms 帧移 @48 kHz */
const WINDOW_SAMPLES = 2_400
const HOP_SAMPLES = 960

const scope = globalThis as unknown as {
  onmessage: ((event: { data: unknown }) => void) | null
  postMessage(message: unknown): void
}

let replies: VowelTrackingReply[] = []

beforeEach(async () => {
  vi.resetModules()
  replies = []
  scope.postMessage = (message) => {
    replies.push(message as VowelTrackingReply)
  }
  await import('../vowelTracking.worker')
})

function send(message: unknown): void {
  scope.onmessage?.({ data: message })
}

/** 以 128 样本连续块转发整段 PCM（块首序号从 offset 起） */
function sendPcm(signal: Float32Array, offset = 0): void {
  for (let i = 0; i < signal.length; i += CHUNK) {
    send({ type: 'pcm', samples: signal.subarray(i, i + CHUNK), startSample: offset + i })
  }
}

function receivedFrames(): Array<RealtimeTrackFrame | null> {
  return replies.flatMap((reply) => (reply.type === 'frames' ? reply.frames : []))
}

function relativeError(estimated: number, truth: number): number {
  return Math.abs(estimated - truth) / truth
}

/**
 * 源-滤波合成元音：基频脉冲串激励一组二阶谐振器（目标共振峰 F 与带宽 B，
 * 输出端级联一阶漏积分模拟声源 −6 dB/倍频程倾斜），与 formantEstimator.spec
 * 同构造。此处用普通话元音 a
 * （F1=609 Hz / F2=1195 Hz，取 src/renderers/vowelSpace.ts 烘焙参考值）。
 */
function synthVowel(options: { seconds?: number; f0Hz?: number } = {}): Float32Array {
  const formants = [
    { hz: 609, bandwidthHz: 50 },
    { hz: 1195, bandwidthHz: 70 },
    { hz: 2440, bandwidthHz: 110 },
  ]
  const f0 = options.f0Hz ?? 100
  const seconds = options.seconds ?? 0.3
  const n = Math.round(seconds * NATIVE_RATE)
  const period = Math.round(NATIVE_RATE / f0)
  const states = formants.map(() => ({ y1: 0, y2: 0 }))
  const out = new Float32Array(n)
  for (let i = 0; i < n; i += 1) {
    const impulse = i % period === 0 ? 0.3 : 0
    let sample = 0
    for (let k = 0; k < formants.length; k += 1) {
      const { hz, bandwidthHz } = formants[k]!
      const omega = (2 * Math.PI * hz) / NATIVE_RATE
      const r = Math.exp((-Math.PI * bandwidthHz) / NATIVE_RATE)
      const s = states[k]!
      const y = 2 * r * Math.cos(omega) * s.y1 - r * r * s.y2 + impulse
      states[k] = { y1: y, y2: s.y1 }
      sample += y
    }
    const prev = i > 0 ? out[i - 1]! : 0
    out[i] = sample + 0.99 * prev
  }
  return out
}

describe('vowelTracking.worker（消息循环驱动）', () => {
  it('连续 128 样本块攒满分析窗出帧：0.3 s 合成元音产出 13 帧，F1/F2 落在真值 15% 内，帧带 f3/f4/rms', () => {
    send({ type: 'init', sampleRate: NATIVE_RATE, recordingStartSample: 0 })
    sendPcm(synthVowel())
    send({ type: 'flush' })

    const frames = receivedFrames()
    // 50 ms 窗 / 20 ms 帧移：窗首 0..11520 步进 960 → 恰好 13 窗
    // （男声 F0 中位数触发上限切换，当前窗用新核重算一次，不重复出帧）
    expect(frames).toHaveLength(13)
    for (const frame of frames) {
      expect(frame).not.toBeNull()
      expect(typeof frame!.rms).toBe('number')
      expect(frame!.rms).toBeGreaterThan(0)
      expect(typeof frame!.f3Hz === 'number' || frame!.f3Hz === null).toBe(true)
      expect(typeof frame!.f4Hz === 'number' || frame!.f4Hz === null).toBe(true)
    }
    // 窗中心从首个完整窗的 25 ms 起按帧移排布
    expect(frames[0]!.t).toBeCloseTo(0.025, 5)
    expect(frames.at(-1)!.t).toBeCloseTo((11_520 + 1_200) / NATIVE_RATE, 5)
    const last = frames.at(-1)!
    expect(relativeError(last!.f1Hz, 609)).toBeLessThan(0.15)
    expect(relativeError(last!.f2Hz, 1195)).toBeLessThan(0.15)
    // 合成元音带 F3=2440（估计经全局线性校正），F4 无对应共振峰可为 null
    expect(last!.f3Hz).not.toBeNull()
    expect(relativeError(last!.f3Hz!, 2440)).toBeLessThan(0.15)
    expect(replies.at(-1)).toEqual({ type: 'flushed' })
  })

  it('联合追踪按 5 帧前瞻延迟出帧：流式中只出已确认帧，flush 排出残余', () => {
    // F0=200 Hz：中位数落在女声档，排除上限切换的重算干扰
    send({ type: 'init', sampleRate: NATIVE_RATE, recordingStartSample: 0 })
    sendPcm(synthVowel({ f0Hz: 200 }))

    const confirmed = receivedFrames()
    // 13 窗 − 5 帧前瞻 = 8 帧确认输出
    expect(confirmed).toHaveLength(8)
    expect(confirmed[0]!.t).toBeCloseTo(0.025, 5)
    expect(confirmed.at(-1)!.t).toBeCloseTo(0.165, 5)

    send({ type: 'flush' })
    const all = receivedFrames()
    expect(all).toHaveLength(13)
    expect(all.at(-1)!.t).toBeCloseTo((11_520 + 1_200) / NATIVE_RATE, 5)
    expect(replies.at(-1)).toEqual({ type: 'flushed' })
  })

  it('序号缺口丢弃旧累积：缺口后帧从新位置独立起算', () => {
    send({ type: 'init', sampleRate: NATIVE_RATE, recordingStartSample: 0 })
    // 缺口前 0.3 s（F0=200）：已确认 8 帧（t ≤ 0.165）
    sendPcm(synthVowel({ f0Hz: 200 }))
    // 模拟异常丢块：下一块块首跳到 30000
    send({ type: 'pcm', samples: synthVowel({ seconds: CHUNK / NATIVE_RATE, f0Hz: 200 }), startSample: 30_000 })
    sendPcm(synthVowel({ f0Hz: 200 }), 30_000 + CHUNK)
    send({ type: 'flush' })

    const frames = receivedFrames()
    const beforeGap = frames.filter((f) => f !== null && f.t < 0.2)
    const afterGap = frames.filter((f) => f !== null && f.t >= 0.2)
    expect(beforeGap).toHaveLength(8)
    // 缺口重起后 13 窗：确认 8 帧 + flush 排出 5 帧，首帧 t = (30000+1200)/48000
    expect(afterGap).toHaveLength(13)
    expect(afterGap[0]!.t).toBeCloseTo(0.65, 5)
    expect(afterGap.every((f) => f!.t >= 0.65)).toBe(true)
  })

  it('跨 recordingStartSample 的块跳过前置样本且不误判缺口', () => {
    // 录音起点 960 落在第 8 块（[896, 1024)）内部
    send({ type: 'init', sampleRate: NATIVE_RATE, recordingStartSample: 960 })
    // 64 块 = 8192 样本，录音内样本 7232 个 → 6 个完整窗 → 1 帧确认
    sendPcm(synthVowel({ seconds: 8192 / NATIVE_RATE, f0Hz: 200 }))

    const frames = receivedFrames()
    expect(frames).toHaveLength(1)
    expect(frames[0]).not.toBeNull()
    // 首窗中心 = (960 + 1200 − 960)/48000：时间相对录音起点，不出现负值
    expect(frames[0]!.t).toBeCloseTo(0.025, 5)
    send({ type: 'flush' })
    // flush 排出 5 帧待确认前瞻 → 6 个窗全部落地
    expect(receivedFrames()).toHaveLength(6)
    expect(replies.at(-1)).toEqual({ type: 'flushed' })
  })

  it('静音不出帧但推进时间轴：静音段输出 null 帧清空轨迹', () => {
    send({ type: 'init', sampleRate: NATIVE_RATE, recordingStartSample: 0 })
    // 先发 0.1 s 静音，再接 0.3 s 合成元音：共 19200 样本 → 18 个完整窗
    const silenceSamples = Math.round(0.1 * NATIVE_RATE)
    sendPcm(new Float32Array(silenceSamples))
    sendPcm(synthVowel({ f0Hz: 200 }), silenceSamples)
    send({ type: 'flush' })

    const frames = receivedFrames()
    expect(frames).toHaveLength(18)
    expect(frames[0]).toBeNull() // 静音窗输出 null（画布清空轨迹）
    const voiced = frames.filter((f) => f !== null)
    expect(voiced.length).toBeGreaterThan(0)
    // 有声帧全部落在静音段之后（首窗中心 t ≥ 静音跨度附近）
    expect(voiced.every((f) => f!.t >= 0.08)).toBe(true)
    expect(relativeError(voiced.at(-1)!.f1Hz, 609)).toBeLessThan(0.15)
  })
})
