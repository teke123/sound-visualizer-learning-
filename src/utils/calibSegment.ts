/**
 * 标定录音的自动最优稳态段选择（纯函数模块，无 Vue/DOM 依赖；移植自
 * 实时声学原型 references/vowel-space-prototype 的 src/realtime/calibSegment.ts）。
 *
 * 治理"自然发音波动"的核心取值层：不再取固定"中间 20–80%"稳态窗，而是把
 * 整条有声区间切成若干候选窗（1 s 滑动窗 / 0.25 s 步进），对每个候选窗打
 * 稳定分并自动选最高分窗做该条取值。同一锚点的多条录音各自独立选最稳段，
 * 减少"努力发相同声音"带来的条间差（代表性分量保证各条都取"这条整体目标
 * 附近"的最稳段，不会各自飘到发音轨迹的不同相位上）。
 *
 * 稳定分（0–1）= 加权的四分量：
 * - 帧间漂移（权重 0.4）：窗内 F1/F2 的 p10–p90 相对散布，越小越稳——
 *   直接度量这段发音的平稳程度与估计器锁定质量；
 * - 代表性（权重 0.3）：窗内中位数与整条有声区间中位数的相对差，越近越好。
 *   这是防止"各条各自飘"的对齐约束：没有它，逐条独立选最平窗会各自落在
 *   发音轨迹的不同相位上（语料实测会让条间差反而变大），锚住整条中位数后
 *   选段只在"这条的整体目标附近"挑最平稳的一段；
 * - 覆盖完整（权重 0.15）：窗内实际帧数 / 按全条中位帧距推算的期望帧数，
 *   窗落在发音边缘或中间掉帧时降低；
 * - 清晰度（权重 0.15）：窗内 clarity 中位数（进入本模块的帧已过页面
 *   clarity 门限，这里在其上再做相对排序）。
 *
 * 帧时间拉伸不变性：漂移、覆盖与代表性都是相对量（比例/计数比），把所有
 * 帧的 t 统一乘一个系数不改变任何得分与取值——离线测量可以把短语料 token
 * 拉伸过时长门限而不影响结论。
 */

import { medianOf } from './realtimeAcoustics'
import { FORMANT_HOP_MS, VOWEL_CLARITY_GATE } from './formantEstimator'
import {
  MIN_STEADY_FRAMES,
  MIN_TAKE_VOICED_SEC,
  rollingMedianFilter,
  type SteadySummary,
  type CalibrationFormantSample,
} from './personalSpace'

/** 候选稳态窗时长（秒）：与发音指导的 3–4 秒相配，窗内约 50 帧（20 ms 帧移） */
export const STEADY_WINDOW_SEC = 1.0
/** 候选窗滑动步长（秒）：75% 重叠。0.25 s 步进比 0.5 s 的选窗位置更细，
 * 语料实测（原型仓库外 compare-segment-selection.mjs，×3 拉伸口径）22/20 联合
 * 通过率 92.5% 对 0.5 s 步进的 90.8% */
export const STEADY_WINDOW_STEP_SEC = 0.25
/** 窗内 F1/F2 p10–p90 相对散布的计分上限：散布达到该值漂移分为 0 */
const DRIFT_NORM_REL = 0.15
/** 窗内中位数偏离整条中位数的相对差计分上限：达到该值代表性分为 0 */
const REPR_NORM_REL = 0.05
/** clarity 计分下限（= 页面采集门限）与上限（达到即满分） */
const CLARITY_SCORE_LOW = VOWEL_CLARITY_GATE
const CLARITY_SCORE_HIGH = 0.85
/** 稳定分四分量权重（漂移为主，代表性次之，覆盖/清晰度为辅） */
const WEIGHT_DRIFT = 0.4
const WEIGHT_REPR = 0.3
const WEIGHT_COVERAGE = 0.15
const WEIGHT_CLARITY = 0.15

/** 一条录音的取值结果：SteadySummary + 选中窗信息与稳定分 */
export interface SteadyTakeSummary extends SteadySummary {
  f3: number
  f4: number
  /** 该条录音的稳定分（0–1）：选中窗的稳定分，加权呈现与过滤依据 */
  stability: number
  /** 选中窗的时间范围（秒，全条时间轴） */
  windowStartT: number
  windowEndT: number
}

/** 单个候选窗的打分明细（诊断/测试用） */
interface WindowScore {
  startT: number
  endT: number
  driftScore: number
  reprScore: number
  coverageScore: number
  clarityScore: number
  score: number
}

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value))
}

function percentileOf(sorted: ReadonlyArray<number>, p: number): number {
  if (sorted.length === 0) return Number.NaN
  const idx = Math.min(sorted.length - 1, Math.max(0, Math.round(p * (sorted.length - 1))))
  return sorted[idx]!
}

/** 相对差（与 personalSpace.relativeDiff 同式；本地避免模块环依赖） */
function relDiff(a: number, b: number): number {
  return Math.abs(a - b) / Math.max(Math.abs(a), Math.abs(b), 1e-9)
}

/**
 * 自动最优稳态段选择：有效帧 → 候选窗（1 s 全窗、0.25 s 步进、完整落在
 * 有声区间内）逐窗打稳定分 → 选最高分窗 → 窗内 5 帧滚动中值离群剔除 →
 * 中位数。发音跨度不足一个整窗（< MIN_TAKE_VOICED_SEC）或没有任何窗的
 * 稳态帧数达标时返回 null（采集侧据提示重录）。
 */
export function selectSteadySegment(frames: readonly CalibrationFormantSample[]): SteadyTakeSummary | null {
  if (frames.length === 0) return null
  const sorted = [...frames].sort((a, b) => a.t - b.t)
  const t0 = sorted[0]!.t
  const tEnd = sorted[sorted.length - 1]!.t
  const voicedSec = tEnd - t0
  if (voicedSec < MIN_TAKE_VOICED_SEC) return null

  // 整条有声区间的中位数（代表性分量比对基准：锚住"这条的整体目标"）
  const takeMedF1 = medianOf(sorted.map((f) => f.f1))
  const takeMedF2 = medianOf(sorted.map((f) => f.f2))

  const expectedFrames = STEADY_WINDOW_SEC * 1000 / FORMANT_HOP_MS

  let best: { score: WindowScore; window: CalibrationFormantSample[] } | null = null
  const eps = 1e-6
  for (let start = t0; start + STEADY_WINDOW_SEC <= tEnd + eps; start += STEADY_WINDOW_STEP_SEC) {
    const end = start + STEADY_WINDOW_SEC
    const window = sorted.filter((f) => f.t >= start - eps && f.t <= end + eps)
    const kept = rollingMedianFilter(window).filter((frame, i, frames) => {
      const nearby = frames.slice(Math.max(0, i - 2), i + 3)
      const f3 = medianOf(nearby.map((sample) => sample.f3))
      const f4 = medianOf(nearby.map((sample) => sample.f4))
      return relDiff(frame.f3, f3) <= 0.2 && relDiff(frame.f4, f4) <= 0.2
    })
    if (kept.length < MIN_STEADY_FRAMES || kept.length < expectedFrames * 0.5) continue

    // 漂移分：窗内 F1/F2 的 p10–p90 相对散布（原始帧，含离群点——窗内
    // 跟踪毛刺应拉低该窗得分）
    const f1s = window.map((f) => f.f1).sort((a, b) => a - b)
    const f2s = window.map((f) => f.f2).sort((a, b) => a - b)
    const drift1 = (percentileOf(f1s, 0.9) - percentileOf(f1s, 0.1)) / Math.abs(percentileOf(f1s, 0.5))
    const drift2 = (percentileOf(f2s, 0.9) - percentileOf(f2s, 0.1)) / Math.abs(percentileOf(f2s, 0.5))
    const driftScore = 1 - clamp01(((drift1 + drift2) / 2) / DRIFT_NORM_REL)

    // 代表性分：窗内中位数与整条中位数的相对差（防止各条各自飘到发音
    // 轨迹的不同相位上）
    const reprScore = 1 - clamp01(((relDiff(percentileOf(f1s, 0.5), takeMedF1) + relDiff(percentileOf(f2s, 0.5), takeMedF2)) / 2) / REPR_NORM_REL)

    // 覆盖分：实际帧数 / 期望帧数
    const coverageScore = clamp01(kept.length / expectedFrames)

    // 清晰度分：窗内 clarity 中位数映射到 [0, 1]（无 clarity 字段时取中性 0.5）
    const clarities = window.filter((f) => f.clarity !== undefined).map((f) => f.clarity!)
    const clarityScore = clarities.length > 0
      ? clamp01((medianOf(clarities) - CLARITY_SCORE_LOW) / (CLARITY_SCORE_HIGH - CLARITY_SCORE_LOW))
      : 0.5

    const score: WindowScore = {
      startT: start,
      endT: end,
      driftScore,
      reprScore,
      coverageScore,
      clarityScore,
      score: WEIGHT_DRIFT * driftScore + WEIGHT_REPR * reprScore + WEIGHT_COVERAGE * coverageScore + WEIGHT_CLARITY * clarityScore,
    }
    if (best === null || score.score > best.score.score) best = { score, window: kept }
  }
  if (best === null) return null

  const kept = best.window
  return {
    f1: medianOf(kept.map((s) => s.f1)),
    f2: medianOf(kept.map((s) => s.f2)),
    f3: medianOf(kept.map((s) => s.f3)),
    f4: medianOf(kept.map((s) => s.f4)),
    nFrames: kept.length,
    voicedSec,
    stability: best.score.score,
    windowStartT: best.score.startT,
    windowEndT: best.score.endT,
  }
}
