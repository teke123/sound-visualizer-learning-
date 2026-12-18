/**
 * toneBand：六位参考发音人五度离散带（standardCurve.referenceBand）→
 * ECharts 堆叠面积对数据。口径与后端一致：逐比较点 u = p/(points-1)，
 * 带宽 = mean ± sd，count < 2 的点后端已置 null（断口保持断开）。
 */
import type { ReferenceBand } from '@/api/generated/types'

export interface BandSeries {
  /** 带下缘序列：x = 音节序号 + u，与曲线系列的 null 分隔规则一致 */
  lo: Array<[number, number] | null>
  /** 带上下缘差值序列（堆叠在 lo 之上形成填充面） */
  span: Array<[number, number] | null>
  /** 带内全部有限 y 值（供 y 轴动态外扩） */
  ys: number[]
}

/** 色带填充色（原型 CurveEcharts 同款浅蓝） */
export const BAND_FILL_COLOR = 'rgba(11, 114, 185, 0.13)'

/**
 * referenceBand → 堆叠面积对。nSeg 用于把音节内相对时间 u 平移到
 * 图表全局横坐标（第 i 个音节占据 [i, i+1]）。无效输入返回 null。
 */
export function bandSeries(band: ReferenceBand | null | undefined,
                           nSeg: number): BandSeries | null {
  if (!band || !band.segments?.length || nSeg <= 0) return null
  const points = band.points ?? (band.segments[0]?.mean?.length ?? 0)
  if (points < 2) return null
  const lo: Array<[number, number] | null> = []
  const span: Array<[number, number] | null> = []
  const ys: number[] = []
  band.segments.forEach((seg, i) => {
    if (i > 0) {
      lo.push(null)
      span.push(null)
    }
    for (let p = 0; p < points; p += 1) {
      const mean = seg.mean?.[p]
      const sd = seg.sd?.[p]
      const x = i + p / (points - 1)
      if (mean == null || sd == null) {
        lo.push(null)
        span.push(null)
        continue
      }
      const lower = mean - sd
      const upper = mean + sd
      lo.push([x, lower])
      span.push([x, upper - lower])
      if (Number.isFinite(lower)) ys.push(lower)
      if (Number.isFinite(upper)) ys.push(upper)
    }
  })
  return { lo, span, ys }
}
