/**
 * 标定稳态段自动选择单测：合成帧序列——中段平稳 + 两端漂移，断言
 * 选中窗落在平稳段内、发音太短/帧过稀返回 null、稳定分落在 0–1。
 * 帧距 20 ms（与 FORMANT_HOP_MS 一致），窗内期望帧数 = 1000/20 = 50。
 */
import { describe, expect, it } from 'vitest'
import { selectSteadySegment, STEADY_WINDOW_SEC, STEADY_WINDOW_STEP_SEC } from '../calibSegment'
import { MIN_STEADY_FRAMES, MIN_TAKE_VOICED_SEC, type CalibrationFormantSample } from '../personalSpace'
import { FORMANT_HOP_MS } from '../formantEstimator'

/** 合成一条标定帧序列：[0, 4] 秒按 20 ms 帧距，中段 [1.4, 2.6] 平稳，两端线性漂移 */
function synthFrames(options: { hopSec?: number; spanSec?: number } = {}): CalibrationFormantSample[] {
  const hopSec = options.hopSec ?? FORMANT_HOP_MS / 1000
  const spanSec = options.spanSec ?? 4
  const frames: CalibrationFormantSample[] = []
  for (let t = 0; t <= spanSec + 1e-9; t += hopSec) {
    let f1: number
    let f2: number
    if (t < 1.4) {
      f1 = 600 - (1.4 - t) * 250
      f2 = 1200 - (1.4 - t) * 350
    } else if (t > 2.6) {
      f1 = 600 + (t - 2.6) * 200
      f2 = 1200 + (t - 2.6) * 300
    } else {
      f1 = 600
      f2 = 1200
    }
    frames.push({ t, f1, f2, f3: 2500, f4: 3400, clarity: 0.8 })
  }
  return frames
}

describe('selectSteadySegment（自动最优稳态段）', () => {
  it('选中窗落在中段平稳区间内，取值接近平稳段真值', () => {
    const result = selectSteadySegment(synthFrames())
    expect(result).not.toBeNull()
    const summary = result!
    // 唯一的满分窗 = 完整落在 [1.4, 2.6] 平稳段内的 [1.5, 2.5]
    expect(summary.windowStartT).toBe(1.5)
    expect(summary.windowEndT).toBe(1.5 + STEADY_WINDOW_SEC)
    expect(summary.f1).toBeCloseTo(600, 0)
    expect(summary.f2).toBeCloseTo(1200, 0)
    expect(summary.nFrames).toBeGreaterThanOrEqual(MIN_STEADY_FRAMES)
    expect(summary.voicedSec).toBeCloseTo(4, 6)
  })

  it('稳定分与各分量均在 0–1', () => {
    const summary = selectSteadySegment(synthFrames())!
    expect(summary.stability).toBeGreaterThan(0)
    expect(summary.stability).toBeLessThanOrEqual(1)
  })

  it('发音跨度不足一个候选窗（< MIN_TAKE_VOICED_SEC）返回 null', () => {
    expect(selectSteadySegment(synthFrames({ spanSec: MIN_TAKE_VOICED_SEC - 0.05 }))).toBeNull()
  })

  it('空帧序列返回 null', () => {
    expect(selectSteadySegment([])).toBeNull()
  })

  it('帧距过稀（任何窗的稳态帧数不足期望一半）返回 null', () => {
    // 0.2 s 帧距 × 2 s：每个候选窗最多 6 帧 < 期望帧数（50）的一半
    const sparse = synthFrames({ hopSec: STEADY_WINDOW_STEP_SEC * 0.8 })
    expect(selectSteadySegment(sparse)).toBeNull()
  })
})
