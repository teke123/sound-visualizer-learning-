/**
 * z 空间轨迹点列的绘制前处理（纯函数，无 Canvas 依赖）：
 * 时间升序排序 + 测量缺失帧断线 + 渐显透明度，供 LobanovVowelSpace 的
 * 用户/参考轨迹绘制与单元测试共用。
 */

/** 轨迹采样点（z 空间；f1/f2 为该点测量值，缺失为 null） */
export interface TrajectoryPointZ {
  t: number
  f1?: number | null
  f2?: number | null
}

/**
 * 按 t 升序排列点列，并按「测量缺失帧断线、不插值」切成连续折线段：
 * f1/f2 任一为 null 的点不进入任何段，其前后各自成段。返回全部非空段。
 */
export function trajectoryRuns(points: readonly TrajectoryPointZ[]): TrajectoryPointZ[][] {
  const ordered = [...points].sort((a, b) => a.t - b.t)
  const runs: TrajectoryPointZ[][] = []
  let current: TrajectoryPointZ[] = []
  for (const p of ordered) {
    if (p.f1 == null || p.f2 == null) {
      if (current.length > 0) runs.push(current)
      current = []
      continue
    }
    current.push(p)
  }
  if (current.length > 0) runs.push(current)
  return runs
}

/**
 * 渐显折线的分段透明度：起点淡（0.3）、终点实（0.95），随段序号线性上升。
 * 只有单段（两点轨迹）时无渐变可言，直接取终点实色 0.95（原实现除以
 * count − 2 = 0 产生 NaN 透明度）。
 */
export function trajectoryAlpha(index: number, count: number): number {
  if (count <= 2) return 0.95
  return 0.3 + (0.65 * index) / (count - 2)
}
