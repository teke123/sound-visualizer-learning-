/**
 * F1–F4 联合共振峰追踪（纯函数模块，移植自实时声学原型
 * references/vowel-space-prototype 的 src/realtime/jointFormantTracker.ts）：
 * 固定延迟（FORMANT_LOOKAHEAD_FRAMES 帧）的 Viterbi 解码。每个状态是同一帧内
 * 按频率排序、允许缺失的 F1–F4 槽位指派（候选枚举按槽位生理范围 + 槽距约束，
 * 状态按代价截断到 STATE_LIMIT 个）；转移代价按各槽位的运动尺度（Hz/帧）
 * 度量帧间跳动，缺失槽位在前瞻窗口内沿用上一位置（age 衰减后失效）。
 * 相比单帧独立选根，联合解码消除帧间身份翻转与毛刺跳点。
 */
import {
  MIN_SLOT_SPACING_HZ,
  SLOT_MIN_HZ,
  FormantTracker,
  bandwidthQuality,
  slotMax,
  type PoleCandidate,
  type TrackedFormants,
} from './formantEstimator'

/** 20 ms 帧移下，等五个后续分析窗再确认当前帧。 */
export const FORMANT_LOOKAHEAD_FRAMES = 5

type Assignment = ReadonlyArray<PoleCandidate | null>

interface CandidateState {
  assignment: Assignment
  cost: number
}

interface CandidateFrame {
  t: number
  rms: number
  states: CandidateState[]
}

interface PathNode {
  state: CandidateState
  cost: number
  prev: PathNode | null
  last: ReadonlyArray<{ hz: number; age: number } | null>
}

const STATE_LIMIT = 24
const GAP_COST = [5.0, 5.0, 2.8, 2.0]
const MOTION_SCALE_HZ = [120, 170, 230, 275]

function candidateStates(candidates: readonly PoleCandidate[], ceilingHz: number, hint: TrackedFormants | null): CandidateState[] {
  const poles = candidates.filter((pole) => pole.score >= 0.2)
  const states: CandidateState[] = []
  const assignment: Array<PoleCandidate | null> = []

  function visit(slot: number, start: number, previousHz: number, cost: number): void {
    if (slot === 4) {
      states.push({ assignment: assignment.slice(), cost })
      return
    }
    assignment[slot] = null
    visit(slot + 1, start, previousHz, cost + GAP_COST[slot]!)

    const min = Math.max(SLOT_MIN_HZ[slot]!, previousHz + MIN_SLOT_SPACING_HZ)
    const max = slotMax(slot, ceilingHz)
    let skippedCost = 0
    for (let i = start; i < poles.length; i += 1) {
      const pole = poles[i]!
      if (pole.freqHz < min) continue
      if (pole.freqHz > max) break
      assignment[slot] = pole
      // 低阶追踪结果提供软约束，避免缺峰时把更高的共振峰持续当成 F2。
      const hintHz = slot === 0 ? hint?.f1Hz : slot === 1 ? hint?.f2Hz : undefined
      const hintCost = hintHz == null ? 0 : Math.min(3.5, Math.abs(pole.freqHz - hintHz) / 180)
      visit(slot + 1, i + 1, pole.freqHz, cost + skippedCost + (1 - pole.score) + hintCost)
      // 鼓励低阶共振峰按频率排列。位于前元音 F1/F2 之间的宽极点可能只是填补间隙。
      const broadF2Candidate = slot === 1 && pole.freqHz >= 1000 && pole.bandwidthHz > 400
      skippedCost += broadF2Candidate ? 0.25 : 0.9
    }
  }

  visit(0, 0, 0, 0)
  return states.sort((a, b) => a.cost - b.cost).slice(0, STATE_LIMIT)
}

function transitionCost(prev: PathNode, assignment: Assignment): number {
  let cost = 0
  for (let slot = 0; slot < 4; slot += 1) {
    const pole = assignment[slot]
    const last = prev.last[slot]
    if (!pole || !last) continue
    const steps = last.age + 1
    const distance = Math.abs(pole.freqHz - last.hz) / (MOTION_SCALE_HZ[slot]! * Math.sqrt(steps))
    cost += Math.min(12, distance * distance)
  }
  return cost
}

function extendPath(state: CandidateState, previous: readonly PathNode[]): PathNode {
  let best: PathNode | null = null
  let bestCost = Infinity
  for (const prev of previous) {
    const cost = prev.cost + transitionCost(prev, state.assignment)
    if (cost < bestCost) {
      best = prev
      bestCost = cost
    }
  }
  const last = state.assignment.map((pole, slot) => {
    if (pole) return { hz: pole.freqHz, age: 0 }
    const prior = best?.last[slot]
    return prior && prior.age < FORMANT_LOOKAHEAD_FRAMES
      ? { hz: prior.hz, age: prior.age + 1 }
      : null
  })
  return { state, cost: state.cost + (best ? bestCost : 0), prev: best, last }
}

export interface JointFormantFrame {
  t: number
  rms: number
  formants: TrackedFormants | null
}

/** 固定延迟的 Viterbi 解码。每个状态是同一帧内按频率排序的 F1–F4，允许缺失。 */
export class JointFormantTracker {
  private pending: CandidateFrame[] = []
  private committed: PathNode | null = null
  private lowerFormantHint = new FormantTracker()
  private emptyFrames = 0
  private hintCeiling = 0

  push(
    candidates: PoleCandidate[],
    ceilingHz: number,
    t: number,
    rms: number,
  ): JointFormantFrame | undefined {
    this.emptyFrames = candidates.length ? 0 : this.emptyFrames + 1
    if (ceilingHz !== this.hintCeiling || this.emptyFrames === FORMANT_LOOKAHEAD_FRAMES + 1) {
      this.lowerFormantHint.reset()
      this.hintCeiling = ceilingHz
    }
    const hint = candidates.length
      ? this.lowerFormantHint.push(candidates, ceilingHz)
      : null
    this.pending.push({ t, rms, states: candidateStates(candidates, ceilingHz, hint) })
    if (this.pending.length <= FORMANT_LOOKAHEAD_FRAMES) return undefined
    return this.commitOldest()
  }

  flush(): JointFormantFrame[] {
    const frames: JointFormantFrame[] = []
    while (this.pending.length > 0) frames.push(this.commitOldest())
    return frames
  }

  private commitOldest(): JointFormantFrame {
    let paths = this.committed ? [this.committed] : []
    for (const frame of this.pending) {
      paths = frame.states.map((state) => extendPath(state, paths))
    }
    let best = paths.reduce((a, b) => a.cost <= b.cost ? a : b)
    for (let i = 1; i < this.pending.length; i += 1) best = best.prev!
    this.committed = { ...best, cost: 0, prev: null }

    const { t, rms } = this.pending.shift()!
    const [f1, f2, f3, f4] = best.state.assignment
    return {
      t,
      rms,
      formants: f1 && f2
        ? {
            f1Hz: f1.freqHz,
            f2Hz: f2.freqHz,
            f3Hz: f3?.freqHz ?? null,
            f4Hz: f4?.freqHz ?? null,
            clarity: Math.min(bandwidthQuality(f1.bandwidthHz), bandwidthQuality(f2.bandwidthHz)),
          }
        : null,
    }
  }
}
