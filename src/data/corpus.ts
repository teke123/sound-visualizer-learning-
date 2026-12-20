/**
 * 参考语料数据层：说话人元音语料（public/data/speakers.json）与共振峰参考
 * 曲线（public/data/formant-references.json）的类型契约与加载。
 *
 * 类型契约移植自原型 references/vowel-space-prototype/app/src/types.ts
 * （冻结 schema v1 + 复合韵母追加）；FormantTrajectoryFrame 与后端下发的
 * 共振峰轨迹帧同形，直接复用 API 生成类型；FourFormantAnchorStats 与
 * 个人标定统计量同形，复用 src/utils/personalSpace.ts（两侧同口径）。
 *
 * 数据文件在应用内只取一次：模块级 Promise 缓存，多次调用共享同一次请求。
 */

import type { FormantTrajectoryFrame } from '@/api'
import type { FourFormantAnchorStats } from '@/utils/personalSpace'

export type { FormantTrajectoryFrame, FourFormantAnchorStats }

/* ------------------------------ 语料契约 ------------------------------ */

/** 语料文件根对象（public/data/speakers.json） */
export interface SpeakersFile {
  schemaVersion: number
  speakers: Speaker[]
}

export type SpeakerGender = 'F' | 'M'

export interface Speaker {
  /** 说话人编号，如 FV1 / MV2 */
  id: string
  gender: SpeakerGender
  /** 共振峰分析频率上限（Hz） */
  ceilingHz: number
  /** 元音键 → 该元音的 token 与统计量 */
  vowels: Record<string, VowelData>
}

export interface VowelData {
  tokens: Token[]
  /** F1/F2 均值（Hz；复合韵母为代表点统计） */
  mean: [number, number]
  /** F1/F2 标准差（Hz） */
  std: [number, number]
  /** F1/F2 协方差矩阵（[[var1, cov12], [cov12, var2]]） */
  cov: [[number, number], [number, number]]
}

export interface Token {
  /** 代表点共振峰（复合韵母取轨迹中段代表测量，Hz） */
  f1: number
  f2: number
  f3: number
  tone: number
  /** 相对 public/data/ 的音频路径，如 audio/ai1_FV1.wav */
  audio: string
  /** 复合韵母动态轨迹（可选；单韵母稳态 token 无此字段） */
  trajectory?: TokenTrajectory
}

export interface TokenTrajectory {
  /** 轨迹采样点，tRel ∈ [0, 1] 归一化时间且按升序排列 */
  points: TrajectoryPoint[]
}

export interface TrajectoryPoint {
  tRel: number
  f1: number
  f2: number
  /** 轨迹采样点的 F3（Hz）；复合韵母代表点的 F3 归一化复用该值 */
  f3: number
}

/** 本项目关注的韵母键：7 个单韵母（v 即 ü）+ 8 个复合韵母（ve 即 üe、uei 即 ui、iou 即 iu） */
export const VOWEL_KEYS = [
  'a', 'o', 'e', 'er', 'i', 'u', 'v',
  'ai', 'ei', 'ao', 'ou', 'ie', 've', 'uei', 'iou',
] as const

export type VowelKey = (typeof VOWEL_KEYS)[number]

/** 单韵母键集合（复合韵母的展示语义不同：动态轨迹 vs 稳态单点） */
export const SIMPLE_VOWEL_KEYS: ReadonlySet<string> = new Set(['a', 'o', 'e', 'er', 'i', 'u', 'v'])

/** 复合韵母键集合（响复合韵：动态轨迹） */
export const COMPOUND_VOWEL_KEYS: ReadonlySet<string> = new Set([
  'ai', 'ei', 'ao', 'ou', 'ie', 've', 'uei', 'iou',
])

/** 元音键 → 展示名（v/ve/uei/iou 按教学省写显示为 ü/üe/ui/iu） */
export const VOWEL_DISPLAY: Record<VowelKey, string> = {
  a: 'a',
  o: 'o',
  e: 'e',
  er: 'er',
  i: 'i',
  u: 'u',
  v: 'ü',
  ai: 'ai',
  ei: 'ei',
  ao: 'ao',
  ou: 'ou',
  ie: 'ie',
  ve: 'üe',
  uei: 'ui',
  iou: 'iu',
}

/** 是否单韵母语料键 */
export function isSimpleVowel(key: string): boolean {
  return SIMPLE_VOWEL_KEYS.has(key)
}

/** 是否复合韵母语料键 */
export function isCompoundVowel(key: string): boolean {
  return COMPOUND_VOWEL_KEYS.has(key)
}

/* ------------------------------ 参考曲线契约 ------------------------------ */

type ZSamples = (number | null)[]

/** 四共振峰的 z 分数时间采样（21 点等距，0–100% 发音进度） */
export type FormantZSeries = [ZSamples, ZSamples, ZSamples, ZSamples]

/** 按韵母和声调汇总的共振峰参考曲线 */
export interface FormantReference {
  vowel: VowelKey
  tone: number
  speakerCount: number
  /** 语料中该 (韵母, 声调) 的中位时长（秒；live 横轴预估用） */
  durationSeconds: number
  exampleAudio: string
  meanHz: [number[], number[], number[]]
  sdHz: [number[], number[], number[]]
  meanZ: FormantZSeries
  sdZ: FormantZSeries
}

/** 单说话人的单 token z 分数轨迹（锚点口径 Lobanov） */
export interface FormantRecording {
  speakerId: string
  vowel: VowelKey
  tone: number
  audio: string
  z: FormantZSeries
}

export interface FormantReferencesFile {
  references: FormantReference[]
  /** 说话人锚点 μ/σ（四共振峰，Hz；与个人标定全局统计量同口径） */
  speakerAnchors: Record<string, FourFormantAnchorStats>
  recordings: FormantRecording[]
}

/* ------------------------------ 加载（模块级缓存） ------------------------------ */

function fetchJson<T>(path: string): Promise<T> {
  return fetch(`${import.meta.env.BASE_URL}data/${path}`).then((res) => {
    if (!res.ok) throw new Error(`语料数据加载失败：${path}（HTTP ${res.status}）`)
    return res.json() as Promise<T>
  })
}

let speakersPromise: Promise<SpeakersFile> | null = null
let referencesPromise: Promise<FormantReferencesFile> | null = null

/** 加载说话人元音语料；应用内多次调用共享同一次请求 */
export function loadSpeakers(): Promise<SpeakersFile> {
  speakersPromise ??= fetchJson<SpeakersFile>('speakers.json')
  return speakersPromise
}

/** 加载共振峰参考曲线；应用内多次调用共享同一次请求 */
export function loadFormantReferences(): Promise<FormantReferencesFile> {
  referencesPromise ??= fetchJson<FormantReferencesFile>('formant-references.json')
  return referencesPromise
}

/* ------------------------------ 键与查找辅助 ------------------------------ */

/**
 * 关卡韵母键 → 语料韵母键。'ü' → 'v'（语料用 v 避免变音符）；'a' / 'o' /
 * 'e' / 'i' / 'u' / 'er' / 'ai' / 'ei' / 'ao' / 'ou' 原样；其余（鼻音韵尾等
 * 无语料韵母）返回 null。
 */
export function corpusKeyOfFinal(finalKey: string | null | undefined): string | null {
  if (!finalKey) return null
  // 音系键（ü/üe/ui/iou 口径）→ 语料键（v/ve/uei/iou 口径）
  const aliased = ({ 'ü': 'v', 'üe': 've', 'ui': 'uei', 'iu': 'iou' })[finalKey] ?? finalKey
  return VOWEL_KEYS.includes(aliased as VowelKey) ? aliased : null
}

/**
 * 在参考曲线表中查找 (韵母, 声调) 条目；tone 缺失或未命中时回落该韵母的
 * 第一条（语料四声齐全，回落只为容错无调号关卡）。
 */
export function referenceOf(
  file: FormantReferencesFile,
  vowel: string,
  tone?: number,
): FormantReference | null {
  const entries = file.references.filter((ref) => ref.vowel === vowel)
  if (entries.length === 0) return null
  return entries.find((ref) => ref.tone === tone) ?? entries[0]!
}
