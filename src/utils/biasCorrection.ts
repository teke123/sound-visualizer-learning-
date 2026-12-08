/**
 * JS→Praat 全局线性校正（P4 系数载体，移植自实时声学原型
 * references/vowel-space-prototype 的 src/realtime/biasCorrection.ts）：
 * 实时估计器（formantEstimator，与 Praat burg 同构）的输出对 speakers.json 的
 * Praat 逐 token 真值存在残余系统性偏差，此处按每共振峰一组线性系数
 * f_praat ≈ a·f_js + b 做全局校正，值域夹紧防外推。
 *
 * 拟合口径（2026-12-06 拟合，脚本：仓库外 vowel-rt-selftest 的语料对比链路）：
 * - 语料：6 说话人（FV1–3 / MV1–3）× 7 单元音（a o e er i u v）× 4 声调，
 *   共 168 token 的原始 WAV（仓库外 录音/<说话人>/<韵母调>_<说话人>.wav）；
 * - JS 侧：实时 worker 全链路（自适应门 + MPM 有声判定 + 跟踪）的接受帧，
 *   按后端 valid 帧口径（能量跨度 −30 dB + 5 帧中位 20% 离群点剔除）取
 *   「中间 20%–80% 帧的中位数」；
 * - 真值：speakers.json 逐 token f1/f2/f3（Praat burg，个人上限 5000/5500）；
 * - 拟合方法：逐共振峰斜率网格搜索（0.80–1.20，步长 0.001），b 取残差中位数，
 *   目标为最小化全语料 |Δ| 中位数（对链式偏移的结构性离群 token 稳健；
 *   普通最小二乘会被它们带偏，f3 斜率会失真到 0.42）；Theil–Sen 交叉验证
 *   一致（f1 a=1.002、f2 a=1.014、f3 a=0.973）；
 * - 拟合结果（168 token）：f1 a=1.015 b=−5.2（|Δ| 中位 10→9 Hz）、
 *   f2 a=1.014 b=−19.5（21→19 Hz）、f3 a=0.975 b=32.1（64→65 Hz）。
 *   校正量与恒等映射差异 ≤1.5%，即新估计器（Praat 同构）与真值的系统性
 *   偏差已接近零，本模块保留为 P4 的系数载体；
 * - 夹紧区间：各共振峰生理合理值域，防极端输入外推；f4 无入库真值，
 *   保持恒等系数 + 宽值域夹紧。
 */

export const FORMANT_CORRECTION_VERSION = '1.0.0'

/** 单共振峰校正系数：y = a·x + b，输出夹紧到 [lo, hi] */
export interface FormantCorrectionCoef {
  a: number
  b: number
  lo: number
  hi: number
}

/** 校正输入/输出形状（Hz；f3/f4 可缺失） */
export interface FormantQuad {
  f1: number
  f2: number
  f3: number | null
  f4: number | null
}

/** 各共振峰系数（拟合脚本：仓库外 vowel-rt-selftest，语料 168 token，禁止只改系数不改注释） */
const COEFFS: Record<'f1' | 'f2' | 'f3' | 'f4', FormantCorrectionCoef> = {
  f1: { a: 1.015, b: -5.2, lo: 100, hi: 1350 },
  f2: { a: 1.014, b: -19.5, lo: 300, hi: 3400 },
  f3: { a: 0.975, b: 32.1, lo: 1400, hi: 4800 },
  f4: { a: 1.0, b: 0.0, lo: 1900, hi: 5350 },
}

function applyOne(x: number, coef: FormantCorrectionCoef): number {
  const y = coef.a * x + coef.b
  return Math.min(coef.hi, Math.max(coef.lo, y))
}

/**
 * 全局线性校正：输入实时估计的四共振峰（Hz），返回校正后的四共振峰。
 * f3/f4 为 null 时原样返回 null；页面与追踪 Worker 均可调用。
 */
export function applyFormantCorrection(quad: FormantQuad): FormantQuad {
  return {
    f1: applyOne(quad.f1, COEFFS.f1),
    f2: applyOne(quad.f2, COEFFS.f2),
    f3: quad.f3 === null ? null : applyOne(quad.f3, COEFFS.f3),
    f4: quad.f4 === null ? null : applyOne(quad.f4, COEFFS.f4),
  }
}
