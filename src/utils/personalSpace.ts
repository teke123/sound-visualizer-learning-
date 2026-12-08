/**
 * 个人元音空间（纯计算模块，无 Vue/DOM/存储依赖；移植自实时声学原型
 * references/vowel-space-prototype 的 src/realtime/personalSpace.ts，
 * 只保留类型与纯计算函数——本项目的标定数据存服务端，原型中的
 * localStorage 持久化与 JSON 导入/导出一并不移植）。
 *
 * 口径（与语料侧 anchorLobanov.ts 双侧同口径）：
 * - 锚点 = 4 元音 a/i/u/ü（与主项目 ANCHORS 一致，语料键 v 即 ü）；
 * - 每锚点 2 条第一声稳音（引导 3–4 秒）：第 1 条直接采纳为临时基准，其后
 *   每条与**已采纳条目的跨条中位数**比对（不再要求第 2 条必须匹配第 1 条）；
 *   未过阈值的条目进入人工决断（采纳 / 重录 / 作废本元音全部），自动补录
 *   至多 1 条；
 * - 一致性阈值由语料实测标定（CONSISTENCY_F1_REL / CONSISTENCY_F2_REL
 *   注释附测量口径）；
 * - 每条录音由 calibSegment.selectSteadySegment 自动选最优稳态段（1 s 滑动
 *   窗逐窗打稳定分取最高）得到一个锚点代表点，并带 0–1 稳定分；
 * - 中位数与全局统计只用"有效条目"（稳定分 ≥ STABILITY_FLOOR；全部低于
 *   下限时回退用全部）计算；每锚点附条间离散度（条间 F1/F2 相对差的
 *   p50/max），把"自然波动"呈现为可见量而非二元通过/失败；
 * - z 映射 z = ((F2−μ2)/σ2, (F1−μ1)/σ1)；Lobanov 减均值环节天然吸收
 *   仪器常数偏差（实测增益偏差 <3%）。
 */

import { medianOf } from './realtimeAcoustics'

/* ------------------------------ 锚点定义 ------------------------------ */

export type AnchorKey = 'a' | 'i' | 'u' | 'v'

/** 标定锚点任务表（顺序与主项目标定会话一致：i → u → a → ü） */
export const CALIBRATION_ANCHORS: ReadonlyArray<{ key: AnchorKey; display: string; pinyin: string }> = [
  { key: 'i', display: '衣', pinyin: 'yī' },
  { key: 'u', display: '乌', pinyin: 'wū' },
  { key: 'a', display: '啊', pinyin: 'ā' },
  { key: 'v', display: '迂', pinyin: 'yū' },
]

/* ------------------------------ 数据结构 ------------------------------ */

export const PERSONAL_STATS_VERSION = 3

/** 单条录音的锚点代表点（最优稳态段中位数）与采集元信息 */
export interface AnchorTakeMeasurement {
  f1: number
  f2: number
  f3: number
  f4: number
  /** 稳态段内参与取中位数的帧数 */
  nFrames: number
  /** 有效发音跨度（秒，首末有效帧时间差） */
  voicedSec: number
  /** 该条录音的稳定分（0–1，calibSegment.selectSteadySegment 的选中窗得分） */
  stability: number
}

/** 条间离散度（有效条目两两相对差的分布）：把"自然波动"量化为可见量 */
export interface AnchorDispersion {
  /** 参与统计的有效条目数 */
  nEffective: number
  /** 条间 F1 相对差 p50 / max（0–1+） */
  f1P50: number
  f1Max: number
  /** 条间 F2 相对差 p50 / max（0–1+） */
  f2P50: number
  f2Max: number
}

/** 单锚点的参与条目、跨条中位数与条间离散度 */
export interface PersonalAnchorEntry {
  takes: AnchorTakeMeasurement[]
  /** 跨条 F1 中位数（Hz；按有效条目计算） */
  f1Median: number
  /** 跨条 F2 中位数（Hz；按有效条目计算） */
  f2Median: number
  f3Median: number
  f4Median: number
  /** 条间离散度（按有效条目计算） */
  dispersion: AnchorDispersion
}

/** 四共振峰的锚点级 μ/σ 统计量（全局 Lobanov 统计量的逐峰分量） */
export interface FourFormantAnchorStats {
  mean1: number
  std1: number
  mean2: number
  std2: number
  mean3: number
  std3: number
  mean4: number
  std4: number
}

/** 个人标定统计量（服务端存取单元；本模块只定义形状与校验） */
export interface PersonalVowelStats {
  version: number
  anchors: Record<AnchorKey, PersonalAnchorEntry>
  /** 全局 Lobanov 统计量（Hz）：μ/σ 逐共振峰 */
  global: FourFormantAnchorStats
  /** 标定完成时间（ISO 8601） */
  calibratedAt: string
}

/* --------------------- 一致性判定（中位数比对，数据驱动阈值） --------------------- */

/**
 * 双条一致性阈值（相对差，占较大值比例）。语料实测标定（2026-12-06，
 * 原型仓库外 measure-thresholds.mjs 及后续 compare-segment-selection.mjs）：
 * - 语料：6 说话人（FV1–3 / MV1–3）× 4 锚点（a/yi/wu/yu）× 4 声调各一条，
 *   同一说话人同一词干的声调文件对近似"同一人多次发音"（跨声调是自然
 *   条间差异的上界）；每文件走真实「WAV → vowelTracking Worker → 置信帧
 *   → 稳态取值」管线后两两比对，共 120 对；
 * - 新取值（calibSegment 自动最优稳态段）：F1 p50=6.4% / p90=16.0% /
 *   max=29.6%；F2 p50=4.6% / p90=16.2% / p95=18.4% / max=77.4%；
 *   22%/20% 联合通过率 92.5%（111/120），/u/ 锚点 80.0%；
 * - 阈值维持 22%/20% 不再收紧：新分布下收紧到 20%/20% 的联合通过率为
 *   89.2%，低于 90% 设计点——分布收窄幅度尚不足以用通过率换精度。
 */
export const CONSISTENCY_F1_REL = 0.22
export const CONSISTENCY_F2_REL = 0.2

export function relativeDiff(a: number, b: number): number {
  return Math.abs(a - b) / Math.max(Math.abs(a), Math.abs(b), 1e-9)
}

/** 单条候选与已采纳条目中位数比对的结果（决断 UI 的数值来源） */
export interface ConsistencyCheck {
  /** F1 与 F2 相对差是否都在阈值内 */
  pass: boolean
  /** 已采纳条目的跨条中位数（比对基准，Hz） */
  medianF1: number
  medianF2: number
  /** 候选条相对中位数的 F1/F2 相对差（0–1+） */
  f1Diff: number
  f2Diff: number
}

/**
 * 候选条与已采纳条目跨条中位数的一致性比对。基准是中位数而非第 1 条，
 * 第 1 条不准时仍可被后续条目拉回（第 1 条仅作临时基准直接采纳）；中位数
 * 只按有效条目（稳定分过滤，见 effectiveTakes）计算。
 */
export function checkAgainstMedian(
  adopted: ReadonlyArray<AnchorTakeMeasurement>,
  candidate: AnchorTakeMeasurement,
): ConsistencyCheck {
  const effective = effectiveTakes(adopted)
  const medianF1 = medianOf(effective.map((t) => t.f1))
  const medianF2 = medianOf(effective.map((t) => t.f2))
  const f1Diff = relativeDiff(candidate.f1, medianF1)
  const f2Diff = relativeDiff(candidate.f2, medianF2)
  return { pass: f1Diff <= CONSISTENCY_F1_REL && f2Diff <= CONSISTENCY_F2_REL, medianF1, medianF2, f1Diff, f2Diff }
}

/* ------------------------------ 稳定分过滤与条间离散度 ------------------------------ */

/**
 * 有效条目的稳定分下限：低于该值的已采纳条目视为"明显不稳"，不参与
 * 中位数与全局统计（自然发音波动可见化的一部分：波动大的条目降权为
 * 不参与，而不是判失败）。取值依据：语料 96 文件实测（原型仓库外
 * compare-segment-selection.mjs）稳定分分布——健康锚点 p10 ≥ 0.48
 * （a/i/v），只有解锁/过渡帧主导的 /u/ 条目落在 0.25–0.4 区间（约占 /u/
 * 一成）；0.40 只剔除"明显不稳"的尾部，不误伤正常条目。
 */
export const STABILITY_FLOOR = 0.4

/**
 * 有效条目 = 稳定分 ≥ STABILITY_FLOOR 的条目；没有条目达到下限时回退用
 * 全部（无更好可用）。被过滤条目仍保留在 takes 明细里（结果卡可见），
 * 只是不参与中位数与全局统计。
 */
export function effectiveTakes(takes: ReadonlyArray<AnchorTakeMeasurement>): AnchorTakeMeasurement[] {
  const stable = takes.filter((t) => t.stability >= STABILITY_FLOOR)
  return stable.length > 0 ? stable : [...takes]
}

/** 锚点条间离散度：有效条目两两相对差的 p50 与 max（条目 <2 时各项为 0） */
export function anchorDispersion(takes: ReadonlyArray<AnchorTakeMeasurement>): AnchorDispersion {
  const effective = effectiveTakes(takes)
  const f1s: number[] = []
  const f2s: number[] = []
  for (let i = 0; i < effective.length; i += 1) {
    for (let j = i + 1; j < effective.length; j += 1) {
      f1s.push(relativeDiff(effective[i]!.f1, effective[j]!.f1))
      f2s.push(relativeDiff(effective[i]!.f2, effective[j]!.f2))
    }
  }
  const pct = (values: number[], p: number): number =>
    values.length === 0 ? 0 : [...values].sort((a, b) => a - b)[Math.min(values.length - 1, Math.round(p * (values.length - 1)))]!
  return {
    nEffective: effective.length,
    f1P50: pct(f1s, 0.5),
    f1Max: pct(f1s, 1),
    f2P50: pct(f2s, 0.5),
    f2Max: pct(f2s, 1),
  }
}

/* ------------------------------ 稳态取值 ------------------------------ */

/**
 * 参与稳态统计的帧（时间单位秒，F1/F2 为 Hz；已过清晰度门限的有效帧）。
 * clarity 可选（页面采集时携带，供 calibSegment 的清晰度分量使用；
 * 离线测量/测试的合成帧可不带）。
 */
export interface TimedFormantSample {
  t: number
  f1: number
  f2: number
  clarity?: number
}

export interface CalibrationFormantSample extends TimedFormantSample {
  f3: number
  f4: number
}

export interface SteadySummary {
  f1: number
  f2: number
  nFrames: number
  voicedSec: number
}

/** 有效发音跨度下限（秒）：短于该值判定为发音太短（也 = 一个候选稳态窗的时长下限） */
export const MIN_TAKE_VOICED_SEC = 1.0
/** 稳态窗最少帧数（与主项目 vowel_space.MIN_STEADY_FRAMES 同值） */
export const MIN_STEADY_FRAMES = 5
/** 5 帧滚动中值离群剔除阈值：F1 或 F2 偏离滚动中值超过该比例即剔除 */
const OUTLIER_REL = 0.2

/** 5 帧滚动中值离群剔除（首尾窗不满 5 帧时用现有邻域）；输入须按 t 升序 */
export function rollingMedianFilter<T extends TimedFormantSample>(sorted: ReadonlyArray<T>): T[] {
  return sorted.filter((frame, i) => {
    const window = sorted.slice(Math.max(0, i - 2), Math.min(sorted.length, i + 3))
    const med1 = medianOf(window.map((w) => w.f1))
    const med2 = medianOf(window.map((w) => w.f2))
    return Math.abs(frame.f1 - med1) <= OUTLIER_REL * Math.abs(med1) && Math.abs(frame.f2 - med2) <= OUTLIER_REL * Math.abs(med2)
  })
}

/* ------------------------------ z 映射 ------------------------------ */

/** 统计量是否可用（版本与数值有效） */
export function isPersonalStatsUsable(stats: PersonalVowelStats | null | undefined): stats is PersonalVowelStats {
  return !!stats && stats.version === PERSONAL_STATS_VERSION &&
    [stats.global.std1, stats.global.std2, stats.global.std3, stats.global.std4].every((x) => Number.isFinite(x) && x > 1e-9)
}

/**
 * 个人锚点口径 z 映射：z = ((F2−μ2)/σ2, (F1−μ1)/σ1)。
 * 统计量不可用时返回 null（调用方据实提示，不落原点）。
 */
export function mapToPersonalZ(stats: PersonalVowelStats | null | undefined, f1: number, f2: number): readonly [number, number] | null {
  if (!isPersonalStatsUsable(stats)) return null
  return [(f2 - stats.global.mean2) / stats.global.std2, (f1 - stats.global.mean1) / stats.global.std1]
}
