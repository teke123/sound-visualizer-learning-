/**
 * 声学元音空间（F1–F2 共振峰空间图）纯计算模块：不依赖 Vue 与 DOM，可独立单元测试。
 *
 * 坐标口径与语音学惯例一致：横轴为第二共振峰 F2 且方向反转（F2 越大越靠前元音，
 * 画在左侧），纵轴为第一共振峰 F1 且方向反转（F1 越小越闭/越高元音，画在上方）。
 * 刻度支持线性与对数两种（对数更贴近音高的感知标度惯例）。
 *
 * 参考元音数据：普通话单元音参考点的 F1/F2 取自任务 02 烘焙的声道几何静态数据
 * `public/articulation/mandarin-vtl-jd2.json`（VocalTractLab m10/r21，JD2 说话人）
 * 中各单元音稳态构型帧（`final:<韵母键>:1`，ü 取工厂拼写键 `final:v:1`）的
 * `formants_hz` 前两列（构型传递函数峰值），四舍五入到整数 Hz。
 * 因此参考系与关卡页三维构形来自同一几何模型，舌位与声学位置互相印证。
 * 重烘焙该数据后需同步更新本表（vowelSpace.spec.ts 有逐点反漂移校验）。
 */

/* ------------------------------ 参考数据 ------------------------------ */

export interface VowelRefPoint {
  /** 韵母键（与 src/phonology/mandarin.ts 的 FINAL_BY_KEY 联动定位目标元音） */
  finalKey: string
  /** 拼音写法 */
  label: string
  /** IPA（与韵母表条目一致） */
  ipa: string
  rounded: boolean
  /** 第一共振峰参考值（Hz） */
  f1Hz: number
  /** 第二共振峰参考值（Hz） */
  f2Hz: number
}

/**
 * 普通话单元音参考点（含卷舌元音 er，共 8 个）。
 * 数值 = mandarin-vtl-jd2.json 中 `final:<键>:1` 稳态帧 formants_hz 的
 * F1/F2（ü 对应工厂拼写键 `final:v:1`），四舍五入到整数 Hz。
 */
export const MANDARIN_VOWEL_REFS: readonly VowelRefPoint[] = [
  { finalKey: 'i', label: 'i', ipa: 'i', rounded: false, f1Hz: 305, f2Hz: 2250 },
  { finalKey: 'ü', label: 'ü', ipa: 'y', rounded: true, f1Hz: 270, f2Hz: 2133 },
  { finalKey: 'u', label: 'u', ipa: 'u', rounded: true, f1Hz: 305, f2Hz: 715 },
  { finalKey: 'a', label: 'a', ipa: 'ä', rounded: false, f1Hz: 609, f2Hz: 1195 },
  { finalKey: 'o', label: 'o', ipa: 'o', rounded: true, f1Hz: 387, f2Hz: 715 },
  { finalKey: 'e', label: 'e', ipa: 'ɤ', rounded: false, f1Hz: 551, f2Hz: 1195 },
  { finalKey: 'ê', label: 'ê', ipa: 'ɛ', rounded: false, f1Hz: 527, f2Hz: 1898 },
  { finalKey: 'er', label: 'er', ipa: 'ɚ', rounded: false, f1Hz: 539, f2Hz: 1582 },
]

/** 韵母键 → 参考元音点（复合韵母等不在参考表内的返回 null） */
export function vowelRefOfFinal(finalKey: string | null | undefined): VowelRefPoint | null {
  if (!finalKey) return null
  return MANDARIN_VOWEL_REFS.find((v) => v.finalKey === finalKey) ?? null
}

/* ------------------------------ 视野与映射 ------------------------------ */

/** 元音图视野（Hz）：覆盖参考点集并留边距；首版固定视野，无缩放平移 */
export interface VowelViewRange {
  f1Min: number
  f1Max: number
  f2Min: number
  f2Max: number
}

/** 视野按烘焙参考点集（F1 270–609、F2 715–2250）取整百边界，稍留边距 */
export const DEFAULT_VOWEL_VIEW: VowelViewRange = {
  f1Min: 200,
  f1Max: 800,
  f2Min: 500,
  f2Max: 2500,
}

/** 坐标轴刻度：线性（等差 Hz）或对数（音高感知标度惯例） */
export type VowelAxisScale = 'linear' | 'log'

/** 对数刻度下每十进量级取刻度的尾数集合（1/2/5，语音学图表常用） */
const LOG_TICK_MANTISSAS = [1, 2, 5] as const

/**
 * F2 → 横向分数（0 = 绘图区左缘，1 = 右缘）。
 * 方向反转：F2 大（前元音）→ 靠左；对数刻度按对数域线性插值。
 */
export function f2ToFraction(f2: number, range: VowelViewRange, scale: VowelAxisScale): number {
  if (scale === 'log') {
    return (Math.log(range.f2Max) - Math.log(f2)) / (Math.log(range.f2Max) - Math.log(range.f2Min))
  }
  return (range.f2Max - f2) / (range.f2Max - range.f2Min)
}

/**
 * F1 → 纵向分数（0 = 绘图区上缘，1 = 下缘）。
 * 方向反转：F1 小（闭/高元音）→ 靠上；对数刻度按对数域线性插值。
 */
export function f1ToFraction(f1: number, range: VowelViewRange, scale: VowelAxisScale): number {
  if (scale === 'log') {
    return (Math.log(f1) - Math.log(range.f1Min)) / (Math.log(range.f1Max) - Math.log(range.f1Min))
  }
  return (f1 - range.f1Min) / (range.f1Max - range.f1Min)
}

/** 把横向/纵向分数换算为画布坐标（供渲染组件使用，含边距与翻转） */
export function fractionToCanvas(
  xFraction: number,
  yFraction: number,
  plot: { left: number; top: number; width: number; height: number },
): { x: number; y: number } {
  return {
    x: plot.left + xFraction * plot.width,
    y: plot.top + yFraction * plot.height,
  }
}

/** 共振峰是否落在视野内（画点前校验，避免画出视野外的伪造参考） */
export function isInView(point: { f1Hz: number; f2Hz: number }, range: VowelViewRange): boolean {
  return (
    point.f1Hz >= range.f1Min
    && point.f1Hz <= range.f1Max
    && point.f2Hz >= range.f2Min
    && point.f2Hz <= range.f2Max
  )
}

/* ------------------------------ 刻度生成 ------------------------------ */

/** 在 [min, max] 内生成 step 整数倍的刻度序列（升序） */
export function linearTicks(min: number, max: number, step: number): number[] {
  const out: number[] = []
  const first = Math.ceil(min / step) * step
  for (let v = first; v <= max; v += step) out.push(v)
  return out
}

/** 在 [min, max] 内生成对数刻度序列（升序：每十进量级取 1/2/5 尾数） */
export function logTicks(min: number, max: number): number[] {
  const out: number[] = []
  const kMin = Math.floor(Math.log10(min))
  const kMax = Math.ceil(Math.log10(max))
  for (let k = kMin; k <= kMax; k += 1) {
    for (const m of LOG_TICK_MANTISSAS) {
      const v = m * 10 ** k
      if (v >= min && v <= max) out.push(v)
    }
  }
  return out.sort((a, b) => a - b)
}
