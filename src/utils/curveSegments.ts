export interface CurvePlotPoint {
  x: number
  y: number | null
  conf: number
  src: string | null
  /** 帧时间（秒）：缺口桥接的时长判定与补点用；缺省时不可桥接 */
  tSec?: number
  /** 帧强度（dB）：区分「有声测不出（嘎裂）」与静音/清音缺口用；缺省视为不可判定 */
  intensityDb?: number | null
  /** 显示层重建点（跨缺口插值，非实测）：conf 置 0 走点线样式 */
  bridged?: boolean
}

type Series = Array<[number, number] | null>

/** Keep each style in disconnected runs, sharing only the transition endpoint. */
export function splitByConfidence(pts: CurvePlotPoint[]): { solid: Series; dotted: Series } {
  const solid: Series = []
  const dotted: Series = []
  let prev: CurvePlotPoint | null = null
  let active: Series | null = null
  for (const p of pts) {
    if (p.y === null) {
      solid.push(null)
      dotted.push(null)
      prev = null
      active = null
      continue
    }
    if (prev && prev.y !== null) {
      const target = Math.min(prev.conf, p.conf) < 0.5 ? dotted : solid
      if (target !== active) {
        active?.push(null)
        target.push(null, [prev.x, prev.y])
        active = target
      }
      target.push([p.x, p.y])
    }
    prev = p
  }
  return { solid, dotted }
}

/* ------------------------- 显示层缺口桥接（嘎裂断线） ------------------------- */

export interface GapBridgeOptions {
  /** 可桥接的最大缺口时长（秒）；与分析侧 Step 2 救援窗同口径
   *  （f0_pipeline 的 RESCUE_INTERNAL_MAX_FRAMES × HOP_SEC = 120ms），改一处须同步另一处 */
  maxGapSec?: number
  /** 缺口帧强度相对有效帧峰值的允许跌落（dB）：任一帧低于峰值−该值视为静音/清音，
   *  不桥接；与分析侧 f0_pipeline 的 RESCUE_PEAK_DROP_DB 同口径，改一处须同步另一处 */
  maxDropDb?: number
}

export const DEFAULT_GAP_BRIDGE_OPTIONS: Required<GapBridgeOptions> = {
  maxGapSec: 0.12,
  maxDropDb: 22,
}

/**
 * 内部缺口信息：left/right 为两侧有效锚点，startSec/endSec 为锚点时间，
 * voiced 表示缺口内全部帧强度未跌出发声范围（「有声但测不出周期」的嘎裂型缺口）。
 */
export interface PlotGap {
  left: CurvePlotPoint
  right: CurvePlotPoint
  startSec: number
  endSec: number
  voiced: boolean
}

function peakIntensityDb(pts: readonly CurvePlotPoint[]): number | null {
  let peak: number | null = null
  for (const p of pts) {
    if (p.y !== null && p.intensityDb != null && (peak === null || p.intensityDb > peak)) {
      peak = p.intensityDb
    }
  }
  return peak
}

function gapIsVoiced(
  pts: readonly CurvePlotPoint[],
  from: number,
  to: number,
  peak: number | null,
  maxDropDb: number,
): boolean {
  if (peak === null) return false
  for (let i = from; i < to; i += 1) {
    const db = pts[i]!.intensityDb
    if (db == null || peak - db > maxDropDb) return false
  }
  return true
}

/** 列出点列的全部内部缺口（两侧有效锚点之间）；缺 tSec 的点不可判定，不计缺口 */
export function listPlotGaps(
  pts: readonly CurvePlotPoint[],
  options: GapBridgeOptions = {},
): PlotGap[] {
  const { maxDropDb } = { ...DEFAULT_GAP_BRIDGE_OPTIONS, ...options }
  const peak = peakIntensityDb(pts)
  const gaps: PlotGap[] = []
  let i = 0
  while (i < pts.length) {
    if (pts[i]!.y !== null) {
      i += 1
      continue
    }
    let j = i
    while (j < pts.length && pts[j]!.y === null) j += 1
    const left = i > 0 ? pts[i - 1] : undefined
    const right = j < pts.length ? pts[j] : undefined
    if (left?.tSec != null && right?.tSec != null) {
      gaps.push({
        left,
        right,
        startSec: left.tSec,
        endSec: right.tSec,
        voiced: gapIsVoiced(pts, i, j, peak, maxDropDb),
      })
    }
    i = j
  }
  return gaps
}

/**
 * 显示层缝隙桥接：相邻有效点之间的短缺口（时长 ≤ maxGapSec）且缺口内全部
 * 帧强度未跌出发声范围（≥ 峰值 − maxDropDb，即「有声但测不出周期」的嘎裂
 * 型缺口，而非静音/清音）时，按两侧锚点连线补点。分析数据与 null 语义不动，
 * 只发生在绘图点列生成；补点 bridged=true、conf=0（走低置信度点线样式）。
 * x/y 均按锚点线性插值（y 为五度等对数量纲时线性即几何正确）。
 */
export function bridgeVoicedGaps(
  pts: readonly CurvePlotPoint[],
  options: GapBridgeOptions = {},
): CurvePlotPoint[] {
  const { maxGapSec, maxDropDb } = { ...DEFAULT_GAP_BRIDGE_OPTIONS, ...options }
  const peak = peakIntensityDb(pts)
  const out: CurvePlotPoint[] = []
  let lastValid: CurvePlotPoint | null = null
  let i = 0
  while (i < pts.length) {
    const p = pts[i]!
    if (p.y === null) {
      let j = i
      while (j < pts.length && pts[j]!.y === null) j += 1
      const right = j < pts.length ? pts[j] : undefined
      const gapSec = lastValid?.tSec != null && right?.tSec != null
        ? right.tSec - lastValid.tSec
        : Infinity
      const voiced = gapIsVoiced(pts, i, j, peak, maxDropDb)
      if (lastValid && right && voiced && lastValid.tSec != null && right.tSec != null
          && gapSec <= maxGapSec) {
        const steps = j - i
        for (let k = 1; k <= steps; k += 1) {
          const w = k / (steps + 1)
          out.push({
            x: lastValid.x + (right.x - lastValid.x) * w,
            y: lastValid.y! + (right.y! - lastValid.y!) * w,
            conf: 0,
            src: null,
            tSec: lastValid.tSec + (right.tSec - lastValid.tSec) * w,
            intensityDb: null,
            bridged: true,
          })
        }
      } else {
        out.push(...pts.slice(i, j))
      }
      i = j
      continue
    }
    out.push(p)
    lastValid = p
    i += 1
  }
  return out
}

