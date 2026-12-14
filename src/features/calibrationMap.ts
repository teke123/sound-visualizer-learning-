/**
 * 标定元音空间图的纯函数（渐进式建模画布）：
 * 会话的全部元音锚点共同取景 —— 没有任何已采纳数据时用默认大范围
 * （DEFAULT_VOWEL_VIEW），此后视野拟合「所有已采纳点 ∪ 当前元音阈值
 * 参照框」，随新点加入扩张或收拢；Hz→SVG 投影沿用原对准小图口径：
 * 横轴 F2 反向（左前→右后）、纵轴 F1 反向（上闭→下开），实时点与
 * 待决断点超出视野时夹在边缘。
 * 判定与阈值常量与 features/calibration.ts、后端 calibration_sessions.py
 * 同口径；渲染组件见 CalibrationVowelMap.vue。
 */
import type { CalibrationVowelProgress } from '@/api'
import type { VowelViewRange } from '@/renderers/vowelSpace'
import { CONSISTENCY_F1_REL, CONSISTENCY_F2_REL, type LiveVowelReading } from './calibration'

/**
 * 标定图初始大范围：尚无任何已采纳数据时的整体元音空间视野
 * （比关卡参照图的 DEFAULT_VOWEL_VIEW 更宽，给实时点留足游走余地）。
 */
export const CALIBRATION_DEFAULT_VIEW: VowelViewRange = {
  f1Min: 150,
  f1Max: 1000,
  f2Min: 300,
  f2Max: 3500,
}

/** 视野相对拟合数据的宽松度（包围盒半跨的放大倍数，含最小半跨下限） */
export const MAP_VIEW_PAD = 1.45
/** 最小半跨下限：防止单点数据把视野收得过窄（与原对准小图同值） */
export const MAP_MIN_HALF_F1 = 150
export const MAP_MIN_HALF_F2 = 250

/** 相对差（占较大值比例）：实时点是否落在阈值参照框内的判定 */
function relativeDiff(a: number, b: number): number {
  return Math.abs(a - b) / Math.max(Math.abs(a), Math.abs(b), 1e-9)
}

/**
 * 拟合视野：所有元音的已采纳条目点与中位数，加上当前元音阈值参照框
 * 角点，包围盒四周外扩；无任何数据时回落默认大范围。
 */
export function fitCalibrationView(
  vowels: ReadonlyArray<CalibrationVowelProgress>,
  currentVowelKey: string | null,
): VowelViewRange {
  const f1: number[] = []
  const f2: number[] = []
  for (const vowel of vowels) {
    for (const take of vowel.takes) {
      f1.push(take.f1)
      f2.push(take.f2)
    }
    if (vowel.f1Median != null && vowel.f2Median != null) {
      f1.push(vowel.f1Median)
      f2.push(vowel.f2Median)
      if (vowel.key === currentVowelKey) {
        // 阈值参照框角点（框按中位数 ±阈值画，分母是「较大值」，取近似包络）
        f1.push(vowel.f1Median * (1 + CONSISTENCY_F1_REL), vowel.f1Median * (1 - CONSISTENCY_F1_REL))
        f2.push(vowel.f2Median * (1 + CONSISTENCY_F2_REL), vowel.f2Median * (1 - CONSISTENCY_F2_REL))
      }
    }
  }
  if (f1.length === 0) return CALIBRATION_DEFAULT_VIEW
  const f1Min = Math.min(...f1)
  const f1Max = Math.max(...f1)
  const f2Min = Math.min(...f2)
  const f2Max = Math.max(...f2)
  const halfF1 = Math.max(((f1Max - f1Min) / 2) * MAP_VIEW_PAD, MAP_MIN_HALF_F1)
  const halfF2 = Math.max(((f2Max - f2Min) / 2) * MAP_VIEW_PAD, MAP_MIN_HALF_F2)
  const f1Mid = (f1Min + f1Max) / 2
  const f2Mid = (f2Min + f2Max) / 2
  return { f1Min: f1Mid - halfF1, f1Max: f1Mid + halfF1, f2Min: f2Mid - halfF2, f2Max: f2Mid + halfF2 }
}

/* ------------------------------ 投影 ------------------------------ */

/** 元音锚点标记：当前元音画绿色叉丝，其它元音画实心点 + 字母标签（key） */
export interface CalibrationAnchorMark {
  key: string
  x: number
  y: number
  current: boolean
}

/** 已采纳条目点：当前元音的深色醒目，其它元音的浅色次要 */
export interface CalibrationDotMark {
  x: number
  y: number
  current: boolean
}

export interface CalibrationMapLayout {
  anchors: CalibrationAnchorMark[]
  dots: CalibrationDotMark[]
  /** 当前元音阈值参照框（虚线框，中位数 ±阈值） */
  passBox: { x: number; y: number; w: number; h: number } | null
  /** 实时读数点（超出视野夹在边缘；ok = 与当前中位数差异在阈值内，无中位数时视为 true） */
  live: { x: number; y: number; ok: boolean } | null
  /** 待人工决断条目的本次录音测量点（琥珀色空心点） */
  pending: { x: number; y: number } | null
}

export interface CalibrationMapInput {
  vowels: ReadonlyArray<CalibrationVowelProgress>
  currentVowelKey: string | null
  live: LiveVowelReading | null
  /** 待决断条目的测量（面板从 pendingTake.take.measurements 换算） */
  pending: { f1: number; f2: number } | null
  view: VowelViewRange
  width: number
  height: number
}

/** Hz → 横向像素：F2 反向（大值在前元音，靠左） */
function toX(f2: number, view: VowelViewRange, width: number): number {
  return ((view.f2Max - f2) / (view.f2Max - view.f2Min)) * width
}

/** Hz → 纵向像素：F1 反向（小值为闭/高元音，靠上） */
function toY(f1: number, view: VowelViewRange, height: number): number {
  return ((f1 - view.f1Min) / (view.f1Max - view.f1Min)) * height
}

function clamp(value: number, max: number): number {
  return Math.min(max, Math.max(0, value))
}

/**
 * 把会话进度投影为 SVG 布局：已采纳各条点、各元音中位数锚点、当前
 * 阈值参照框、实时读数点与待决断点。所有输入都是纯数据，方便单测。
 */
export function buildCalibrationMap(input: CalibrationMapInput): CalibrationMapLayout {
  const { vowels, currentVowelKey, live, pending, view, width, height } = input
  const anchors: CalibrationAnchorMark[] = []
  const dots: CalibrationDotMark[] = []
  let passBox: CalibrationMapLayout['passBox'] = null

  for (const vowel of vowels) {
    const current = vowel.key === currentVowelKey
    for (const take of vowel.takes) {
      dots.push({ x: toX(take.f2, view, width), y: toY(take.f1, view, height), current })
    }
    if (vowel.f1Median == null || vowel.f2Median == null) continue
    anchors.push({
      key: vowel.key,
      x: toX(vowel.f2Median, view, width),
      y: toY(vowel.f1Median, view, height),
      current,
    })
    if (current) {
      passBox = {
        x: toX(vowel.f2Median * (1 + CONSISTENCY_F2_REL), view, width),
        y: toY(vowel.f1Median * (1 + CONSISTENCY_F1_REL), view, height),
        w: toX(vowel.f2Median * (1 - CONSISTENCY_F2_REL), view, width)
          - toX(vowel.f2Median * (1 + CONSISTENCY_F2_REL), view, width),
        h: toY(vowel.f1Median * (1 + CONSISTENCY_F1_REL), view, height)
          - toY(vowel.f1Median * (1 - CONSISTENCY_F1_REL), view, height),
      }
    }
  }

  const median = vowels.find((v) => v.key === currentVowelKey)
  const liveMark = live
    ? {
        x: clamp(toX(live.f2, view, width), width),
        y: clamp(toY(live.f1, view, height), height),
        ok: !(median?.f1Median != null && median?.f2Median != null)
          || (relativeDiff(live.f1, median.f1Median!) <= CONSISTENCY_F1_REL
            && relativeDiff(live.f2, median.f2Median!) <= CONSISTENCY_F2_REL),
      }
    : null

  return {
    anchors,
    dots,
    passBox,
    live: liveMark,
    pending: pending
      ? { x: clamp(toX(pending.f2, view, width), width), y: clamp(toY(pending.f1, view, height), height) }
      : null,
  }
}
