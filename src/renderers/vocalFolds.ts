/**
 * 声带振动程序化几何与驱动数学（纯计算模块，不依赖 Vue 与 three，可独立单元测试）。
 *
 * 视图形态：喉镜俯视坐标系（x 左右、y 上下、z 前后，前连合 +z → 后连合 −z，
 * 示意尺度 1 单位 ≈ 1 cm）下的双侧声带管状网格 + 杓状软骨楔块 + 甲状软骨前缘参考线。
 * 振动逐帧整块重写顶点缓冲：
 *  - 发声收拢（声门近闭合）与静息呼吸位之间按 closure 插值；
 *  - 振动位移沿内外向施加，声带中缘权重最大、外侧附着部固定；
 *  - 黏膜波以沿前后轴的相位滞后（行波）叠加上下缘相位滞后近似；
 *  - 前段膜性部振动，后段软骨区（杓状软骨区）只随收拢平移、不振动。
 *
 * 视觉降频：真实基频（50–500 Hz）远超屏幕可辨识的振动频率，按对数刻度映射进
 * 慢动作频段演示振动周期，避免时间混叠；真实基频数值由视图读数另行展示。
 * 降频映射与膜性部/软骨部分区为方法层面思路（参照 VoxFigura 的实现结论重新推导，
 * 系数与几何为本项目自行设定），全部代码自行编写。
 */
import { F0_MAX_HZ, F0_MIN_HZ } from '@/utils/realtimeAcoustics'

/* ---------------- 布局常量（喉镜俯视，示意尺度 1 单位 ≈ 1 cm） ---------------- */

/** 声带网格离散精度：沿前后轴的环数 × 环向点数 */
export const FOLD_RINGS = 24
export const FOLD_RING_POINTS = 12
/** 声带前后径总长 */
export const FOLD_LENGTH = 1.8
/** 膜性部占前后径比例，其余为杓状软骨区（解剖比例约 7:3） */
export const MEMBRANE_RATIO = 0.68
/** 膜性部 → 软骨区振动权重的过渡带宽度（前后向归一化单位） */
export const MEMBRANE_FADE = 0.12
/** 声带上下径与单侧横向半厚 */
export const FOLD_HEIGHT = 0.52
export const FOLD_HALF_THICKNESS = 0.4
/** 静息呼吸位的声门半宽（两侧声带中缘间距的一半） */
export const REST_HALF_GAP = 0.3
/** 发声收拢后的目标半间隙（近闭合，保留微小缝隙避免两侧网格穿插） */
export const VOICED_HALF_GAP = 0.02
/** 名义振动幅度（声带中缘的峰值位移；音高衰减由调用方合成） */
export const VIBRATION_AMPLITUDE = 0.12
/** 黏膜波行波：前后向空间周期数与上下缘相位滞后 */
export const WAVE_CYCLES = 0.9
export const VERTICAL_PHASE_LAG = Math.PI * 0.55
/** 杓状软骨楔块沿前后轴的长度 */
export const ARYTENOID_LENGTH = 0.45
/** 甲状软骨前缘参考线的横向展开宽度 */
export const THYROID_ARC_WIDTH = 0.95

/** 视觉降频慢动作频段（Hz）：真实基频经对数映射后的振动频率范围 */
export const VISUAL_HZ_MIN = 1.8
export const VISUAL_HZ_MAX = 5.4

/* ------------------------------ 数学工具 ------------------------------ */

function clamp01(value: number): number {
  return Math.min(Math.max(value, 0), 1)
}

function lerp(from: number, to: number, t: number): number {
  return from + (to - from) * t
}

/** 平滑过渡（三次平滑的 0→1 阶跃），用于膜性部到软骨区的权重衰减 */
function smoothstep(edge0: number, edge1: number, value: number): number {
  const t = clamp01((value - edge0) / (edge1 - edge0))
  return t * t * (3 - 2 * t)
}

/**
 * 相对音高：基频在人声窗口（50–500 Hz）内的对数归一化位置（50Hz → 0，500Hz → 1）。
 * 供视觉降频映射与「音高越高振动幅度略降」的幅度合成使用。
 */
export function relativePitchT(f0Hz: number): number {
  const clamped = Math.min(Math.max(f0Hz, F0_MIN_HZ), F0_MAX_HZ)
  return Math.log(clamped / F0_MIN_HZ) / Math.log(F0_MAX_HZ / F0_MIN_HZ)
}

/**
 * 视觉降频：把真实基频按对数刻度单调映射进慢动作频段。
 * 基频越低映射频率越低（振动周期观感一致变慢），越界值截断到人声基频窗口。
 */
export function visualVibrationHz(f0Hz: number): number {
  return VISUAL_HZ_MIN * Math.pow(VISUAL_HZ_MAX / VISUAL_HZ_MIN, relativePitchT(f0Hz))
}

/* ------------------------------ 声带网格 ------------------------------ */

export interface FoldMeshData {
  /** 顶点总数 = FOLD_RINGS × FOLD_RING_POINTS */
  vertexCount: number
  /** 静息位顶点（右声带，x > 0；左声带由更新函数按 side 镜像 x） */
  restPositions: Float32Array
  /** 三角形索引（环向闭合） */
  indices: Uint16Array
  /** 每顶点静态量：前后向归一化位置（0 前连合 → 1 后连合） */
  ringT: Float32Array
  /** 每顶点静态量：振动权重（中缘 1 → 外侧附着部 0） */
  vibWeight: Float32Array
  /** 每顶点静态量：截面角余弦/正弦 */
  cosTheta: Float32Array
  sinTheta: Float32Array
}

/** 生成单侧声带的静息位管状网格（截面为椭圆，沿前后轴分环） */
export function buildFoldMesh(): FoldMeshData {
  const vertexCount = FOLD_RINGS * FOLD_RING_POINTS
  const restPositions = new Float32Array(vertexCount * 3)
  const ringT = new Float32Array(vertexCount)
  const vibWeight = new Float32Array(vertexCount)
  const cosTheta = new Float32Array(vertexCount)
  const sinTheta = new Float32Array(vertexCount)
  const centerX = REST_HALF_GAP + FOLD_HALF_THICKNESS
  const ry = FOLD_HEIGHT / 2

  let vertex = 0
  for (let ring = 0; ring < FOLD_RINGS; ring += 1) {
    const t = ring / (FOLD_RINGS - 1)
    const z = FOLD_LENGTH / 2 - t * FOLD_LENGTH
    for (let point = 0; point < FOLD_RING_POINTS; point += 1) {
      const theta = (point / FOLD_RING_POINTS) * Math.PI * 2
      cosTheta[vertex] = Math.cos(theta)
      sinTheta[vertex] = Math.sin(theta)
      // 静息位由截面角数组（Float32 取回值）计算，与逐帧更新路径保持逐位一致
      const cos = cosTheta[vertex]!
      const sin = sinTheta[vertex]!
      restPositions[vertex * 3] = centerX + cos * FOLD_HALF_THICKNESS
      restPositions[vertex * 3 + 1] = sin * ry
      restPositions[vertex * 3 + 2] = z
      ringT[vertex] = t
      // 内缘（θ=π，朝声门）权重 1，外侧附着部（θ=0）权重 0
      vibWeight[vertex] = (1 - cos) / 2
      vertex += 1
    }
  }

  const quadCount = (FOLD_RINGS - 1) * FOLD_RING_POINTS
  const indices = new Uint16Array(quadCount * 6)
  let index = 0
  for (let ring = 0; ring < FOLD_RINGS - 1; ring += 1) {
    for (let point = 0; point < FOLD_RING_POINTS; point += 1) {
      const next = (point + 1) % FOLD_RING_POINTS
      const a = ring * FOLD_RING_POINTS + point
      const b = ring * FOLD_RING_POINTS + next
      const c = (ring + 1) * FOLD_RING_POINTS + point
      const d = (ring + 1) * FOLD_RING_POINTS + next
      indices[index++] = a
      indices[index++] = c
      indices[index++] = b
      indices[index++] = b
      indices[index++] = c
      indices[index++] = d
    }
  }

  return { vertexCount, restPositions, indices, ringT, vibWeight, cosTheta, sinTheta }
}

/** 声带驱动状态：收拢程度、振动幅度包络与振动相位（相位按降频频率积分推进） */
export interface FoldDriveState {
  /** 发声收拢程度：0 = 静息呼吸位，1 = 发声近闭合 */
  closure: number
  /** 振动幅度包络 0–1（发声渐入渐出与音高衰减由调用方合成后传入） */
  amplitude: number
  /** 振动相位（弧度） */
  phase: number
}

/**
 * 把单侧声带顶点写入 positions（覆盖式）：
 * x 由收拢程度决定中缘位置，叠加沿前后轴行波与上下缘滞后的振动位移；
 * 软骨区（后段）按膜性部窗口衰减振动权重，只保留随收拢的平移。
 */
export function updateFoldPositions(
  positions: Float32Array,
  mesh: FoldMeshData,
  side: 1 | -1,
  state: FoldDriveState,
): void {
  const centerX = lerp(REST_HALF_GAP, VOICED_HALF_GAP, state.closure) + FOLD_HALF_THICKNESS
  const ry = FOLD_HEIGHT / 2
  for (let vertex = 0; vertex < mesh.vertexCount; vertex += 1) {
    const t = mesh.ringT[vertex]!
    const membraneWindow = 1 - smoothstep(MEMBRANE_RATIO - MEMBRANE_FADE, MEMBRANE_RATIO + MEMBRANE_FADE, t)
    const weight = mesh.vibWeight[vertex]! * membraneWindow * state.amplitude * VIBRATION_AMPLITUDE
    const phase =
      state.phase
      - Math.PI * 2 * WAVE_CYCLES * t
      - VERTICAL_PHASE_LAG * mesh.sinTheta[vertex]!
    const displacement = Math.sin(phase) * weight
    const x = centerX + mesh.cosTheta[vertex]! * FOLD_HALF_THICKNESS - displacement
    const y = mesh.sinTheta[vertex]! * ry + displacement * 0.25
    positions[vertex * 3] = x * side
    positions[vertex * 3 + 1] = y
    positions[vertex * 3 + 2] = mesh.restPositions[vertex * 3 + 2]!
  }
}

/* ------------------------------ 杓状软骨 ------------------------------ */

export interface ArytenoidMeshData {
  vertexCount: number
  /** 静息位顶点（右侧；左由更新函数按 side 镜像 x） */
  restPositions: Float32Array
  indices: Uint16Array
}

/** 生成杓状软骨楔块（三角截面棱柱，前端为声带突，两端加盖封口） */
export function buildArytenoidMesh(): ArytenoidMeshData {
  const zBack = -FOLD_LENGTH / 2
  const zFront = zBack + ARYTENOID_LENGTH
  // 后环（大）与前环（小、靠中线，即声带突），右侧坐标
  const ringBack: Array<[number, number]> = [
    [0.34, 0.26],
    [0.7, 0.04],
    [0.38, -0.28],
  ]
  const ringFront: Array<[number, number]> = [
    [0.3, 0.16],
    [0.52, 0.02],
    [0.34, -0.18],
  ]
  const centroid = (ring: Array<[number, number]>): [number, number] => [
    (ring[0]![0] + ring[1]![0] + ring[2]![0]) / 3,
    (ring[0]![1] + ring[1]![1] + ring[2]![1]) / 3,
  ]
  const centerBack = centroid(ringBack)
  const centerFront = centroid(ringFront)

  const vertices: Array<[number, number, number]> = [
    ...ringBack.map(([x, y]) => [x, y, zBack] as [number, number, number]),
    ...ringFront.map(([x, y]) => [x, y, zFront] as [number, number, number]),
    [centerBack[0], centerBack[1], zBack],
    [centerFront[0], centerFront[1], zFront],
  ]
  const restPositions = new Float32Array(vertices.length * 3)
  vertices.forEach(([x, y, z], i) => {
    restPositions[i * 3] = x
    restPositions[i * 3 + 1] = y
    restPositions[i * 3 + 2] = z
  })

  // 侧面 3 个四边形 + 前后两个三角扇形端盖
  const indices = new Uint16Array(3 * 6 + 2 * 3)
  let index = 0
  for (let corner = 0; corner < 3; corner += 1) {
    const next = (corner + 1) % 3
    indices[index++] = corner
    indices[index++] = 3 + corner
    indices[index++] = next
    indices[index++] = next
    indices[index++] = 3 + corner
    indices[index++] = 3 + next
  }
  for (const [capCenter, ringOffset] of [
    [6, 0],
    [7, 3],
  ] as const) {
    for (let corner = 0; corner < 3; corner += 1) {
      const next = (corner + 1) % 3
      indices[index++] = capCenter
      indices[index++] = ringOffset + corner
      indices[index++] = ringOffset + next
    }
  }

  return { vertexCount: vertices.length, restPositions, indices }
}

/** 杓状软骨随发声收拢向中线平移（软骨部声门在发声时保持微开） */
export function updateArytenoidPositions(
  positions: Float32Array,
  mesh: ArytenoidMeshData,
  side: 1 | -1,
  closure: number,
): void {
  const medialShift = closure * 0.1
  for (let vertex = 0; vertex < mesh.vertexCount; vertex += 1) {
    positions[vertex * 3] = (mesh.restPositions[vertex * 3]! - medialShift) * side
    positions[vertex * 3 + 1] = mesh.restPositions[vertex * 3 + 1]!
    positions[vertex * 3 + 2] = mesh.restPositions[vertex * 3 + 2]!
  }
}

/* --------------------------- 甲状软骨前缘参考线 --------------------------- */

/** 甲状软骨前缘左右两条弧的 LineSegments 顶点对（x 已含左右镜像） */
export function buildThyroidArcPositions(): Float32Array {
  const zArc = FOLD_LENGTH / 2 + 0.2
  const pointsPerArc = 9
  const segmentsPerArc = pointsPerArc - 1
  const positions = new Float32Array(2 * segmentsPerArc * 2 * 3)
  let offset = 0
  for (const side of [1, -1] as const) {
    let previous: [number, number] | null = null
    for (let i = 0; i < pointsPerArc; i += 1) {
      const t = i / segmentsPerArc
      // 从前中线（甲状软骨切迹）向外下方展开的二次贝塞尔弧
      const x = side * lerp(0.05, THYROID_ARC_WIDTH, t * t)
      const y = lerp(0.5, -0.18, t) + Math.sin(t * Math.PI) * 0.06
      if (previous !== null) {
        positions[offset++] = previous[0]
        positions[offset++] = previous[1]
        positions[offset++] = zArc
        positions[offset++] = x
        positions[offset++] = y
        positions[offset++] = zArc
      }
      previous = [x, y]
    }
  }
  return positions
}
