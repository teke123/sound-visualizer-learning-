/** 发声质量指标单测：确定性合成信号（已知基频+谐波+LCG 噪声），验证方向性与量级。
 * 合成信号生成与 backend/test_voice_quality.py 保持同一口径（LCG 参数一致），
 * 跨实现一致性断言在后端测试中以 node 驱动执行（见该文件）。 */
import { describe, expect, it } from 'vitest'
import {
  TYPICAL_FORMANTS_HZ,
  computeVoiceQuality,
  formantGainDbIseli2007,
  type VqF0Frame,
  type VqF0Frame as Frame,
} from '../voiceQuality'

const SAMPLE_RATE = 44100
const DURATION_SEC = 1.0
const F0_HZ = 200

/** 确定性伪噪声（Numerical Recipes LCG；与 Python 侧逐值一致） */
function lcgNoise(count: number, seed: number, amplitude: number): Float64Array {
  let x = seed >>> 0
  const out = new Float64Array(count)
  for (let i = 0; i < count; i += 1) {
    x = (1664525 * x + 1013904223) % 4294967296
    out[i] = amplitude * ((x / 4294967296) * 2 - 1)
  }
  return out
}

/** 合成谐波信号：谐波 n 幅度 harmonicAmp(n)，可叠加确定性噪声（输出 float32，
 * 与后端一致性测试同一 PCM 口径） */
function synth(harmonicAmp: (n: number) => number, noiseAmp = 0, seed = 20260101): Float32Array {
  const n = Math.round(DURATION_SEC * SAMPLE_RATE)
  const out = new Float32Array(n)
  for (let i = 0; i < n; i += 1) {
    const t = i / SAMPLE_RATE
    let v = 0
    for (let k = 1; k <= 10; k += 1) v += harmonicAmp(k) * Math.sin(2 * Math.PI * F0_HZ * k * t)
    out[i] = v
  }
  if (noiseAmp > 0) {
    const noise = lcgNoise(n, seed, noiseAmp)
    for (let i = 0; i < n; i += 1) out[i] = out[i]! + noise[i]!
  }
  return out
}

function f0Trajectory(): VqF0Frame[] {
  const frames: Frame[] = []
  for (let t = 0; t < DURATION_SEC; t += 0.01) frames.push({ t, f0Hz: F0_HZ })
  return frames
}

const formants = { ...TYPICAL_FORMANTS_HZ }
const opts = { formants }

/** 全谐波等幅（平直谱，无噪声） */
const flat = () => synth(() => 0.3)
/** 谐波 1/n 衰减（H1 主导）+ 噪声（气声倾向） */
const breathy = () => synth((n) => 0.5 / n, 0.1)
/** 谐波 1/n² 强衰减（低平谱，无噪声） */
const decaying = () => synth((n) => 0.5 / (n * n))

describe('computeVoiceQuality', () => {
  it('平直谐波谱：HNR/CPP 达到高量级，校正谐波差为正且接近理论值', () => {
    const { metrics } = computeVoiceQuality(flat(), SAMPLE_RATE, f0Trajectory(), opts)
    expect(metrics.voicedFrames).toBe(40)
    expect(metrics.f0MedianHz).toBeCloseTo(200, 0)
    expect(metrics.hnrDb!).toBeGreaterThanOrEqual(25)
    expect(metrics.cppDb!).toBeGreaterThanOrEqual(25)
    // H1/H2 等幅 → 未校正差 0；Iseli 校正去除共振峰增益差后为正（增益随频率上升）
    expect(metrics.h1StarMinusH2StarDb!).toBeGreaterThan(0)
    expect(metrics.h1StarMinusA1StarDb!).toBeGreaterThan(0)
    expect(metrics.spectralTiltDbPerKhz!).toBeLessThan(0)
  })

  it('气声信号（H1 主导+噪声）：HNR/CPP 下降，H1*−H2* 显著增大', () => {
    const clean = computeVoiceQuality(flat(), SAMPLE_RATE, f0Trajectory(), opts).metrics
    const airy = computeVoiceQuality(breathy(), SAMPLE_RATE, f0Trajectory(), opts).metrics
    expect(clean.hnrDb! - airy.hnrDb!).toBeGreaterThan(5)
    expect(clean.cppDb!).toBeGreaterThan(airy.cppDb!)
    expect(airy.h1StarMinusH2StarDb! - clean.h1StarMinusH2StarDb!).toBeGreaterThan(3)
  })

  it('强衰减谐波谱：谱倾斜明显更负', () => {
    const flatM = computeVoiceQuality(flat(), SAMPLE_RATE, f0Trajectory(), opts).metrics
    const decayM = computeVoiceQuality(decaying(), SAMPLE_RATE, f0Trajectory(), opts).metrics
    expect(flatM.spectralTiltDbPerKhz! - decayM.spectralTiltDbPerKhz!).toBeGreaterThan(3)
  })

  it('Iseli 增益随频率单调上升（F1=500Hz 口径内），校正方向为正', () => {
    const gain200 = formantGainDbIseli2007(200, formants, SAMPLE_RATE)
    const gain400 = formantGainDbIseli2007(400, formants, SAMPLE_RATE)
    const gain500 = formantGainDbIseli2007(500, formants, SAMPLE_RATE)
    expect(gain400).toBeGreaterThan(gain200)
    expect(gain500).toBeGreaterThan(gain400)
  })

  it('静音输入：五项指标为 null，帧计数为 0', () => {
    const { metrics } = computeVoiceQuality(new Float32Array(SAMPLE_RATE), SAMPLE_RATE, f0Trajectory(), opts)
    expect(metrics.evaluatedFrames).toBe(0)
    expect(metrics.voicedFrames).toBe(0)
    expect(metrics.cppDb).toBeNull()
    expect(metrics.hnrDb).toBeNull()
    expect(metrics.h1StarMinusH2StarDb).toBeNull()
    expect(metrics.h1StarMinusA1StarDb).toBeNull()
    expect(metrics.spectralTiltDbPerKhz).toBeNull()
    expect(metrics.f0MedianHz).toBeNull()
  })

  it('噪声主导信号（轨迹仍给出 f0）：HNR/CPP 显著低于周期信号', () => {
    const periodic = computeVoiceQuality(flat(), SAMPLE_RATE, f0Trajectory(), opts).metrics
    const noisy = computeVoiceQuality(synth(() => 0, 0.3, 777), SAMPLE_RATE, f0Trajectory(), opts)
    // 纯噪声没有谐波结构：HNR 要么为 null（无峰 ≥ 门限），要么显著低于周期信号
    expect(noisy.metrics.hnrDb === null || noisy.metrics.hnrDb! < periodic.hnrDb! - 10).toBe(true)
    expect(periodic.cppDb! - noisy.metrics.cppDb!).toBeGreaterThan(10)
  })

  it('指定区间：只统计区间内帧（params 回执区间）', () => {
    const full = computeVoiceQuality(flat(), SAMPLE_RATE, f0Trajectory(), opts)
    const half = computeVoiceQuality(flat(), SAMPLE_RATE, f0Trajectory(), { ...opts, startSec: 0.5 })
    expect(full.params.endSec).toBeCloseTo(DURATION_SEC, 5)
    expect(half.params.startSec).toBeCloseTo(0.5, 5)
    expect(half.metrics.voicedFrames).toBe(full.metrics.voicedFrames / 2)
    expect(half.metrics.cppDb!).toBeCloseTo(full.metrics.cppDb!, 1)
  })
})
