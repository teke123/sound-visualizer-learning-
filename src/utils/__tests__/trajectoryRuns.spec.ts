/**
 * 轨迹绘制前处理纯函数单测（LobanovVowelSpace 用户/参考轨迹）：
 *  - trajectoryRuns：时间升序排序、null 帧断线不插值、段切分；
 *  - trajectoryAlpha：渐显透明度端点与两点轨迹的除零安全。
 */
import { describe, expect, it } from 'vitest'
import { trajectoryAlpha, trajectoryRuns } from '../trajectoryRuns'

function pt(t: number, f1: number | null, f2: number | null = f1) {
  return { t, f1, f2 }
}

describe('trajectoryRuns：时间升序与 null 断线', () => {
  it('乱序输入按 t 升序重排', () => {
    const runs = trajectoryRuns([pt(1, 3), pt(0, 1), pt(0.5, 2)])
    expect(runs).toHaveLength(1)
    expect(runs[0]!.map((p) => p.t)).toEqual([0, 0.5, 1])
  })

  it('null 帧把轨迹切成多段，null 自身不进入任何段', () => {
    const runs = trajectoryRuns([pt(0, 1), pt(0.1, 2), pt(0.2, null), pt(0.3, 3), pt(0.4, 4)])
    expect(runs).toHaveLength(2)
    expect(runs[0]!.map((p) => p.t)).toEqual([0, 0.1])
    expect(runs[1]!.map((p) => p.t)).toEqual([0.3, 0.4])
  })

  it('f1 与 f2 任一缺失即断线', () => {
    const runs = trajectoryRuns([
      pt(0, 1),
      pt(0.1, 2, null),
      pt(0.2, 3),
    ])
    expect(runs).toHaveLength(2)
    expect(runs[0]).toHaveLength(1)
    expect(runs[1]).toHaveLength(1)
  })

  it('空输入返回空段列；全 null 返回空段列', () => {
    expect(trajectoryRuns([])).toEqual([])
    expect(trajectoryRuns([pt(0, null), pt(1, null)])).toEqual([])
  })

  it('相邻 null 不产生空段；首尾 null 不产生空段', () => {
    const runs = trajectoryRuns([pt(0, null), pt(0.1, null), pt(0.2, 1), pt(0.3, null)])
    expect(runs).toHaveLength(1)
    expect(runs[0]!.map((p) => p.t)).toEqual([0.2])
  })

  it('不修改输入数组', () => {
    const input = [pt(1, 1), pt(0, 0)]
    trajectoryRuns(input)
    expect(input.map((p) => p.t)).toEqual([1, 0])
  })
})

describe('trajectoryAlpha：渐显透明度', () => {
  it('首段 0.3、末段 0.95（11 点轨迹）', () => {
    expect(trajectoryAlpha(0, 11)).toBeCloseTo(0.3)
    expect(trajectoryAlpha(9, 11)).toBeCloseTo(0.95)
  })

  it('两点轨迹单段取 0.95（原实现除零产生 NaN，已修复）', () => {
    const alpha = trajectoryAlpha(0, 2)
    expect(Number.isFinite(alpha)).toBe(true)
    expect(alpha).toBeCloseTo(0.95)
  })

  it('透明度随段序号单调不减且不越界 [0.3, 0.95]', () => {
    let prev = 0
    for (let i = 0; i < 9; i += 1) {
      const alpha = trajectoryAlpha(i, 11)
      expect(alpha).toBeGreaterThanOrEqual(prev)
      expect(alpha).toBeLessThanOrEqual(0.95)
      prev = alpha
    }
  })
})
