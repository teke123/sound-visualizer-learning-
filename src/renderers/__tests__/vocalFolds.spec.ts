import { describe, expect, it } from 'vitest'
import {
  buildArytenoidMesh,
  buildFoldMesh,
  buildThyroidArcPositions,
  relativePitchT,
  updateArytenoidPositions,
  updateFoldPositions,
  visualVibrationHz,
  FOLD_HALF_THICKNESS,
  FOLD_LENGTH,
  FOLD_RING_POINTS,
  FOLD_RINGS,
  MEMBRANE_RATIO,
  REST_HALF_GAP,
  VIBRATION_AMPLITUDE,
  VISUAL_HZ_MAX,
  VISUAL_HZ_MIN,
  VOICED_HALF_GAP,
  type FoldDriveState,
} from '../vocalFolds'

/** 中缘（朝声门）顶点位于截面角 θ=π 处，即每环的点序号 FOLD_RING_POINTS / 2 */
const MEDIAL_POINT = FOLD_RING_POINTS / 2

function medialVertexX(positions: Float32Array, ring: number): number {
  const vertex = ring * FOLD_RING_POINTS + MEDIAL_POINT
  return positions[vertex * 3]!
}

describe('visualVibrationHz 视觉降频映射', () => {
  it('基频窗口两端映射到慢动作频段两端', () => {
    expect(visualVibrationHz(50)).toBeCloseTo(VISUAL_HZ_MIN, 10)
    expect(visualVibrationHz(500)).toBeCloseTo(VISUAL_HZ_MAX, 10)
  })

  it('单调递增：基频越高慢动作振动越快', () => {
    expect(visualVibrationHz(100)).toBeLessThan(visualVibrationHz(200))
    expect(visualVibrationHz(200)).toBeLessThan(visualVibrationHz(350))
  })

  it('越界基频截断到人声窗口', () => {
    expect(visualVibrationHz(20)).toBeCloseTo(visualVibrationHz(50), 10)
    expect(visualVibrationHz(800)).toBeCloseTo(visualVibrationHz(500), 10)
  })
})

describe('relativePitchT 相对音高', () => {
  it('窗口两端为 0 与 1，单调递增', () => {
    expect(relativePitchT(50)).toBeCloseTo(0, 10)
    expect(relativePitchT(500)).toBeCloseTo(1, 10)
    expect(relativePitchT(120)).toBeLessThan(relativePitchT(220))
  })
})

describe('buildFoldMesh 声带静息位网格', () => {
  it('顶点数与三角形索引规模一致且不越界', () => {
    const mesh = buildFoldMesh()
    expect(mesh.vertexCount).toBe(FOLD_RINGS * FOLD_RING_POINTS)
    expect(mesh.indices.length).toBe((FOLD_RINGS - 1) * FOLD_RING_POINTS * 6)
    for (const index of mesh.indices) expect(index).toBeLessThan(mesh.vertexCount)
  })

  it('静息位中缘位于声门半宽处，外侧附着部更靠外', () => {
    const mesh = buildFoldMesh()
    expect(medialVertexX(mesh.restPositions, 0)).toBeCloseTo(REST_HALF_GAP, 6)
    // 顶点 0 为环 0 的外侧附着部（截面角 θ=0）
    expect(mesh.restPositions[0]!).toBeCloseTo(REST_HALF_GAP + 2 * FOLD_HALF_THICKNESS, 6)
  })

  it('前后轴覆盖 ±FOLD_LENGTH/2（前连合在前）', () => {
    const mesh = buildFoldMesh()
    const firstZ = mesh.restPositions[2]!
    const lastRingStart = (FOLD_RINGS - 1) * FOLD_RING_POINTS * 3
    const lastZ = mesh.restPositions[lastRingStart + 2]!
    expect(firstZ).toBeCloseTo(FOLD_LENGTH / 2, 6)
    expect(lastZ).toBeCloseTo(-FOLD_LENGTH / 2, 6)
    expect(firstZ).toBeGreaterThan(lastZ)
  })
})

describe('updateFoldPositions 振动更新', () => {
  const mesh = buildFoldMesh()

  function write(state: FoldDriveState, side: 1 | -1 = 1): Float32Array {
    const positions = new Float32Array(mesh.vertexCount * 3)
    updateFoldPositions(positions, mesh, side, state)
    return positions
  }

  it('静息位（收拢 0、幅度 0）与静息网格一致', () => {
    const positions = write({ closure: 0, amplitude: 0, phase: 0 })
    expect(Array.from(positions)).toEqual(Array.from(mesh.restPositions))
  })

  it('左侧声带按 side=−1 镜像 x，y/z 不变', () => {
    const right = write({ closure: 0.5, amplitude: 1, phase: 1.2 }, 1)
    const left = write({ closure: 0.5, amplitude: 1, phase: 1.2 }, -1)
    for (let v = 0; v < mesh.vertexCount; v += 1) {
      expect(left[v * 3]!).toBeCloseTo(-right[v * 3]!, 10)
      expect(left[v * 3 + 1]!).toBeCloseTo(right[v * 3 + 1]!, 10)
      expect(left[v * 3 + 2]!).toBeCloseTo(right[v * 3 + 2]!, 10)
    }
  })

  it('发声收拢（幅度 0）时中缘到达近闭合半间隙', () => {
    const positions = write({ closure: 1, amplitude: 0, phase: 0 })
    expect(medialVertexX(positions, 0)).toBeCloseTo(VOICED_HALF_GAP, 6)
  })

  it('振动使中缘位移随相位变化（相位差 90° 对应一个名义幅度）', () => {
    const atPhaseA = write({ closure: 1, amplitude: 1, phase: 0 })
    const atPhaseB = write({ closure: 1, amplitude: 1, phase: Math.PI / 2 })
    const delta = Math.abs(medialVertexX(atPhaseA, 0) - medialVertexX(atPhaseB, 0))
    expect(delta).toBeCloseTo(VIBRATION_AMPLITUDE, 6)
  })

  it('黏膜波行波：膜性部内不同前后位置的位移存在相位差', () => {
    const positions = write({ closure: 1, amplitude: 1, phase: Math.PI / 4 })
    const anteriorRing = 0
    const midMembraneRing = Math.round((MEMBRANE_RATIO / 2) * (FOLD_RINGS - 1))
    const delta = Math.abs(medialVertexX(positions, anteriorRing) - medialVertexX(positions, midMembraneRing))
    expect(delta).toBeGreaterThan(0)
  })

  it('软骨区（膜性部之后）不再振动：相位变化不改变其位置', () => {
    const atPhaseA = write({ closure: 1, amplitude: 1, phase: Math.PI / 4 })
    const atPhaseB = write({ closure: 1, amplitude: 1, phase: Math.PI / 4 + Math.PI })
    const cartilageRing = FOLD_RINGS - 1
    expect(medialVertexX(atPhaseA, cartilageRing)).toBeCloseTo(medialVertexX(atPhaseB, cartilageRing), 10)
    // 收拢平移仍然生效：软骨区中缘 x 由收拢程度决定
    expect(medialVertexX(atPhaseA, cartilageRing)).toBeCloseTo(VOICED_HALF_GAP, 6)
  })
})

describe('buildArytenoidMesh 杓状软骨', () => {
  it('顶点数与索引规模一致且不越界', () => {
    const mesh = buildArytenoidMesh()
    expect(mesh.vertexCount).toBe(8)
    expect(mesh.indices.length).toBe(3 * 6 + 2 * 3)
    for (const index of mesh.indices) expect(index).toBeLessThan(mesh.vertexCount)
  })

  it('发声收拢时向中线平移，左侧镜像', () => {
    const mesh = buildArytenoidMesh()
    const rightRest = new Float32Array(mesh.vertexCount * 3)
    updateArytenoidPositions(rightRest, mesh, 1, 0)
    const rightClosed = new Float32Array(mesh.vertexCount * 3)
    updateArytenoidPositions(rightClosed, mesh, 1, 1)
    const leftClosed = new Float32Array(mesh.vertexCount * 3)
    updateArytenoidPositions(leftClosed, mesh, -1, 1)
    expect(rightClosed[0]).toBeCloseTo(rightRest[0]! - 0.1, 6)
    expect(leftClosed[0]).toBeCloseTo(-(rightRest[0]! - 0.1), 6)
  })
})

describe('buildThyroidArcPositions 甲状软骨参考线', () => {
  it('顶点对规模正确且坐标有限', () => {
    const positions = buildThyroidArcPositions()
    const segmentsPerArc = 8
    expect(positions.length).toBe(2 * segmentsPerArc * 2 * 3)
    for (const value of positions) expect(Number.isFinite(value)).toBe(true)
  })
})
