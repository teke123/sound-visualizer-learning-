/**
 * 实时元音空间的口径定义（纯计算模块）：四种坐标空间（Hz / Bark 差值 /
 * Lobanov z / 个人锚点 z）、固定视野、坐标映射与本次录音的 Lobanov 累积统计。
 * 移植自实时声学原型 references/vowel-space-prototype 的
 * src/realtime/realtimeSpace.ts，按本项目口径调整：
 * - 个人标定统计量取服务端下发的 vowelSpaceGlobal（四锚点等权 μ/σ），
 *   形状与个人侧 personalSpace 的 global 字段同口径；原型中的 localStorage
 *   标定与仪器校正开关不移植——本项目的追踪 Worker 输出前已统一过
 *   biasCorrection 校正层（vowelTracking.worker.formatFrame）。
 *
 * 空间口径：
 * - hz：原始 F1/F2（横轴 F2 反向、纵轴 F1 反向由渲染层处理）；
 * - bark：Traunmüller 1990 逐点换算，横轴 Z2−Z1、纵轴 Z3−Z2（实时帧的
 *   纵轴取 Worker 输出的 F3 中值；当前帧无 F3 候选时该帧不定位）；
 * - lobanov：逐共振峰 z 分数，按本次录音累积的实时帧现算均值/标准差
 *   （与语料页「按说话人完整元音系统聚合」的口径不同，UI 注明为
 *   「临时口径」，仅作对照）；
 * - personalLobanov：个人标定锚点口径 z 分数（锚点 a/i/u/ü 第一声稳音），
 *   与语料侧 vowelSpaceStats 锚点模型同口径，可直接与语料 z 空间模板点 /
 *   67% 椭圆对比。
 */

import { DEFAULT_VOWEL_VIEW, type VowelViewRange } from '@/renderers/vowelSpace'
import { makeAnchorZMapper } from '@/utils/vowelSpaceStats'

export type RealtimeSpaceId = 'hz' | 'bark' | 'lobanov' | 'personalLobanov'

/** 实时尾迹的渐隐时长（毫秒） */
export const REALTIME_TRAIL_MS = 1_000

/** 无效帧（静音/未过门限）后保持末值圆点的时长（毫秒）；期间置信度线性衰减到 0 */
export const HOLD_LAST_MS = 800

/** Worker 输出帧的页面侧形态（附接收时的墙钟时间，画布渐隐用） */
export interface RealtimeFrame {
  wallMs: number
  f1Hz: number
  f2Hz: number
  /** F3 中值（Hz）；当前帧无候选时为 null */
  f3Hz: number | null
  clarity: number
}

/** Lobanov 现算统计量（逐共振峰） */
export interface LobanovStats {
  mean1: number
  std1: number
  mean2: number
  std2: number
}

/**
 * 个人标定统计量（锚点口径 z 映射用）：服务端 vowelSpaceGlobal 的前两共振峰
 * 分量（与 FourFormantAnchorStats 的同名子字段同口径）。
 */
export type PersonalLobanovStats = LobanovStats

/** mapToSpace 的空间上下文：各空间按需取用 */
export interface SpaceMappingContext {
  /** Lobanov 录音内累积统计（lobanov 空间用；缺省按零统计画在原点） */
  stats?: LobanovStats
  /** 个人标定统计量（personalLobanov 空间用；未标定时该帧不定位） */
  personal?: PersonalLobanovStats | null
}

export interface RealtimeSpaceInfo {
  label: string
  xLabel: string
  yLabel: string
  /** 刻度数值展示口径（'hz' 取整、'normalized' 保留 1 位小数） */
  tickSpace: 'hz' | 'normalized'
  /** 是否绘制参考光斑（仅 Hz 空间有跨说话人参考系） */
  refsOn: boolean
  /** 口径说明（页面提示用） */
  note: string
}

export const REALTIME_SPACES: readonly RealtimeSpaceId[] = ['hz', 'bark', 'lobanov', 'personalLobanov']

export const REALTIME_SPACE_INFO: Record<RealtimeSpaceId, RealtimeSpaceInfo> = {
  hz: {
    label: 'Hz 空间',
    xLabel: 'F2 (Hz) · 舌位前后：左前 → 右后',
    yLabel: 'F1 (Hz) · 舌位高低：上闭 → 下开',
    tickSpace: 'hz',
    refsOn: true,
    note: '原始共振峰频率，参考光斑为普通话单元音参考点。',
  },
  bark: {
    label: 'Bark 差值',
    xLabel: 'Z2 − Z1 (Bark) · 舌位前后：左前 → 右后',
    yLabel: 'Z3 − Z2 (Bark) · 舌位高低：上闭 → 下开',
    tickSpace: 'normalized',
    refsOn: false,
    note: 'Traunmüller 1990 逐点换算：横轴 Z2−Z1，纵轴 Z3−Z2（实时帧取 F3 中值）。',
  },
  lobanov: {
    label: 'Lobanov z',
    xLabel: 'F2 z 分数',
    yLabel: 'F1 z 分数',
    tickSpace: 'normalized',
    refsOn: false,
    note: '临时口径：按本次录音累积的实时帧现算 z 分数，仅作对照（统计未成形时画在原点）。',
  },
  personalLobanov: {
    label: '个人空间',
    xLabel: 'F2 z 分数（个人锚点口径）',
    yLabel: 'F1 z 分数（个人锚点口径）',
    tickSpace: 'normalized',
    refsOn: false,
    note: '以你的标定（a/i/u/ü 第一声稳音）建立 z 分数：图中为语料 6 人元音模板与 67% 椭圆，可对照最近元音与偏差。',
  },
}

/** 各空间固定视野（实时画布不随数据缩放，保持读数稳定；Bark/Lobanov 范围参照语料分布取整） */
export const REALTIME_VIEWS: Record<RealtimeSpaceId, VowelViewRange> = {
  hz: DEFAULT_VOWEL_VIEW,
  bark: { f1Min: 0, f1Max: 11, f2Min: 0, f2Max: 14 },
  lobanov: { f1Min: -3, f1Max: 3, f2Min: -3, f2Max: 3 },
  personalLobanov: { f1Min: -3, f1Max: 3, f2Min: -3, f2Max: 3 },
}

/* ------------------------------ Bark 标度 ------------------------------ */

/**
 * Traunmüller (1990) Hz → Bark（移植自原型 src/normalization.ts 的 hzToBark）。
 */
export function hzToBark(hz: number): number {
  return 26.81 / (1 + 1960 / hz) - 0.53
}

/**
 * 实时帧 → 当前空间坐标（横轴值, 纵轴值）。
 * Bark 空间缺 F3 时返回 null（该帧无法定位纵轴）；Lobanov 统计未成形（标准差
 * 为 0，通常只发了一个元音）时定位到原点；个人空间未标定（或统计量退化）
 * 时返回 null。
 */
export function mapToSpace(
  space: RealtimeSpaceId,
  f1: number,
  f2: number,
  f3: number | null,
  context: SpaceMappingContext = {},
): readonly [number, number] | null {
  if (space === 'hz') return [f2, f1]
  if (space === 'bark') {
    if (f3 == null) return null
    return [hzToBark(f2) - hzToBark(f1), hzToBark(f3) - hzToBark(f2)]
  }
  if (space === 'lobanov') {
    const { stats } = context
    const std1 = stats?.std1 ?? 0
    const std2 = stats?.std2 ?? 0
    if (std1 < 1e-9 || std2 < 1e-9) return [0, 0]
    return [(f2 - stats!.mean2) / std2, (f1 - stats!.mean1) / std1]
  }
  // personalLobanov：锚点口径 z 映射（复用 vowelSpaceStats 的锚点映射器）
  const personal = context.personal
  if (!personal || personal.std1 < 1e-9 || personal.std2 < 1e-9) return null
  return makeAnchorZMapper(personal)(f1, f2)
}

/**
 * 逐帧累积统计（Lobanov 现算用）：均值与总体标准差（自由度 n，
 * 与 vowelSpaceStats / 后端 vowel_stats.py 同口径）。
 */
export class RunningStats {
  private count = 0
  private sum = 0
  private sumSquares = 0

  push(value: number): void {
    this.count += 1
    this.sum += value
    this.sumSquares += value * value
  }

  reset(): void {
    this.count = 0
    this.sum = 0
    this.sumSquares = 0
  }

  get stats(): { mean: number; std: number } {
    if (this.count === 0) return { mean: 0, std: 0 }
    const mean = this.sum / this.count
    const variance = Math.max(0, this.sumSquares / this.count - mean * mean)
    return { mean, std: Math.sqrt(variance) }
  }
}
