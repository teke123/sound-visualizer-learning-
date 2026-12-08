/**
 * 目标调型（赵氏五度调型曲线）纯计算模块：不依赖 Vue 与 DOM，可独立单元测试。
 *
 * 数据口径：
 *  - 控制点来自 realtimeAcoustics.toneTargetContour 的五度目标轮廓（项目现有口径，
 *    归一化时间 0–1 + 五度值 1–5），两段式轮廓在中点补一个控制点凑齐起/中/尾三点；
 *  - 曲线用保单调 PCHIP（分段三次 Hermite 插值，Fritsch–Carlson 边界条件，
 *    公开教科书算法自行实现）求值：局部极值点斜率取零，端点斜率做形状保持限幅，
 *    曲线不会越过数据区间（不过冲）；
 *  - 五度 → 半音 → Hz 的显示换算复用 realtimeAcoustics 的 rangeDegreeToSemitone
 *    与 semitoneToHz（个人音域锚定口径），本模块不另造换算。
 */

import {
  rangeDegreeToSemitone,
  semitoneToHz,
  toneTargetContour,
  type PitchRangeHz,
  type ToneValue,
} from '@/utils/realtimeAcoustics'

/* ------------------------------ 控制点 ------------------------------ */

/** 调型控制点：归一化时间 t ∈ [0, 1]，五度值 degree ∈ [1, 5] */
export interface ToneControlPoint {
  t: number
  degree: number
}

/**
 * 声调 → 起/中/尾三个控制点。
 * toneTargetContour 已含三点轮廓的（第三声降升调）直接使用；
 * 两段式轮廓（平调/升调/降调）在中点按线性插值补控制点。
 */
export function toneControlPoints(tone: ToneValue): ToneControlPoint[] {
  const contour = toneTargetContour(tone)
  if (contour.length >= 3) {
    return contour.slice(0, 3).map(([t, degree]) => ({ t, degree }))
  }
  const [first, last] = [contour[0]!, contour[contour.length - 1]!]
  const midT = (first[0] + last[0]) / 2
  const midDegree = (first[1] + last[1]) / 2
  return [
    { t: first[0], degree: first[1] },
    { t: midT, degree: midDegree },
    { t: last[0], degree: last[1] },
  ]
}

/* --------------------------- 保单调 PCHIP --------------------------- */

/**
 * Fritsch–Carlson 保单调 PCHIP 的分段斜率（公开教科书算法自行实现）：
 *  - 分割段斜率 d[k] = (y[k+1] − y[k]) / (x[k+1] − x[k])；
 *  - 数据不单调（d[k] = 0 或相邻段异号）的内部点斜率取 0，波峰波谷正好落在控制点；
 *  - 否则取调和平均 m[k] = 2·d[k−1]·d[k] / (d[k−1] + d[k])（≤ 2·min(|d[k−1]|, |d[k]|)，
 *    落在单调性区域内）；
 *  - 端点斜率取单侧差商（天然满足 |m| ≤ 3|d| 形状保持限幅）。
 *  每个区间内的三次曲线因此与数据同向单调，曲线不过冲越出数据区间。
 */
export function pchipSlopes(xs: readonly number[], ys: readonly number[]): number[] {
  const n = xs.length
  if (n < 2) return n === 1 ? [0] : []
  const delta: number[] = []
  for (let k = 0; k < n - 1; k += 1) delta.push((ys[k + 1]! - ys[k]!) / (xs[k + 1]! - xs[k]!))

  const slopes: number[] = new Array(n)
  // 内部点：调和平均（两端差商同号时），调和平均天然 ≤ 2·min(|dPrev|, |dNext|)，
  // 落在 Fritsch–Carlson 单调性区域内；异号或含零（局部极值）取 0
  for (let k = 1; k < n - 1; k += 1) {
    const dPrev = delta[k - 1]!
    const dNext = delta[k]!
    slopes[k] = dPrev * dNext <= 0 ? 0 : (2 * dPrev * dNext) / (dPrev + dNext)
  }
  // 端点：单侧差商（|m| = |d| 天然满足 |m| ≤ 3|d| 形状保持限幅）
  slopes[0] = delta[0]!
  slopes[n - 1] = delta[n - 2]!
  return slopes
}

/** 分段三次 Hermite 插值求值：x 必须落在 [x0, xN-1] 内（越界截断到端点） */
export function evalPchip(
  xs: readonly number[],
  ys: readonly number[],
  slopes: readonly number[],
  x: number,
): number {
  const n = xs.length
  if (n === 0) return Number.NaN
  if (n === 1) return ys[0]!
  const clamped = Math.min(Math.max(x, xs[0]!), xs[n - 1]!)
  let k = n - 2
  for (let i = 0; i < n - 1; i += 1) {
    if (clamped <= xs[i + 1]!) {
      k = i
      break
    }
  }
  const h = xs[k + 1]! - xs[k]!
  const s = (clamped - xs[k]!) / h
  const h00 = (1 + 2 * s) * (1 - s) * (1 - s)
  const h10 = s * (1 - s) * (1 - s)
  const h01 = s * s * (3 - 2 * s)
  const h11 = s * s * (s - 1)
  return (
    h00 * ys[k]! + h10 * h * slopes[k]! + h01 * ys[k + 1]! + h11 * h * slopes[k + 1]!
  )
}

/** 曲线采样密度（归一化时间等距采样点数，含首尾） */
export const TONE_CURVE_SAMPLES = 41

/** 控制点 → 平滑五度曲线采样（等距归一化时间 → 五度值） */
export function sampleToneCurve(points: readonly ToneControlPoint[]): Array<{ t: number; degree: number }> {
  const xs = points.map((p) => p.t)
  const ys = points.map((p) => p.degree)
  const slopes = pchipSlopes(xs, ys)
  const out: Array<{ t: number; degree: number }> = []
  for (let i = 0; i < TONE_CURVE_SAMPLES; i += 1) {
    const t = i / (TONE_CURVE_SAMPLES - 1)
    out.push({ t, degree: evalPchip(xs, ys, slopes, t) })
  }
  return out
}

/* --------------------------- 调值显示串 --------------------------- */

/**
 * 赵氏五度调值串（如 55 / 35 / 214 / 51），按调值串书写惯例由三点合成：
 *  - 三点同度为平调，记两位首度（55）；
 *  - 中点为极值（低于或高于两侧，凹凸调）记三位（214）；
 *  - 其余（单调走向）记首尾两位（35 / 51）。
 * 与音系表 TONES 的 value 字段同口径（toneTarget.spec.ts 有一致性校验）。
 */
export function toneValueString(points: readonly ToneControlPoint[]): string {
  const rounded = points.map((p) => Math.round(p.degree))
  const [start, mid, end] = [rounded[0]!, rounded[1]!, rounded[2]!]
  if (start === mid && mid === end) return `${start}${mid}`
  const isExtremum = (mid > start && mid > end) || (mid < start && mid < end)
  if (isExtremum) return `${start}${mid}${end}`
  return `${start}${end}`
}

/* ------------------------ 五度 → Hz 显示换算 ------------------------ */

/**
 * 教学展示用的默认参考音域（Hz）：取项目实时画布默认窗口同量级的成人区间，
 * 仅作目标调型的 Hz 换算显示；换算本身仍走 realtimeAcoustics 的音域锚定口径。
 */
export const DEFAULT_TONE_RANGE_HZ: PitchRangeHz = { fLo: 85, fHi: 320 }

/** 五度值 → Hz（按参考音域锚定：1 度 = fLo、5 度 = fHi，复用 realtimeAcoustics 换算） */
export function toneDegreeToHz(range: PitchRangeHz, degree: number): number {
  return semitoneToHz(rangeDegreeToSemitone(range, degree))
}
