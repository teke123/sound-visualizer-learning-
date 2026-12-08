/**
 * vocalTractData：VTL 声道几何数据的加载与解析（FR-603 构形内容媒体配套）。
 *
 * 数据全部位于 public/articulation/（离线烘焙产物，见任务 02/03 烘焙记录）：
 *  - mandarin-vtl-jd2-index.json + mandarin-vtl-jd2.json：全音素静态构型（116 帧）；
 *  - animations/index.json + animations/<拼音>.json：全音节构音动画序列（461 条）；
 *  - registered-head.json：注册头部剪影（渲染器人脸轮廓与鼻腔参考）。
 * 组件按需 HTTP fetch（索引先行、大文件懒加载），本模块按 URL 做进程级缓存，
 * 同页多实例（关卡页 / 对比页）共享一次请求。
 */

import { prepareHead, type Point, type RegisteredHead, type VtlFrameGeometry, type VtlHeadContext } from './vocalTractRenderer'

/* ------------------------------ 媒体载荷约定 ------------------------------ */

/**
 * 内容契约 ArticulationMedia 目前只有 mediaId/kind/altText/component 四个字段。
 * 在后端契约扩展配置字段之前，本组组件经 ArticulationFigure 注册表挂载时，
 * 以 mediaId 前缀承载目标数据（fixtures 与后端种子同口径）：
 *  - `vtl-pose:<构型键>`        → VocalTractProfileView（如 vtl-pose:initial:m）
 *  - `vtl-syllable:<拼写拼音>`  → VocalTractSequencePlayer（如 vtl-syllable:ma）
 * 组件也可直接传 poseKey / syllable 属性（外部驱动模式，优先于 mediaId 载荷）。
 */
export const VTL_POSE_MEDIA_PREFIX = 'vtl-pose:'
export const VTL_SYLLABLE_MEDIA_PREFIX = 'vtl-syllable:'

/** 从媒体 mediaId 解析静态构型键；非本组件载荷返回 null */
export function poseKeyFromMediaId(mediaId: string | null | undefined): string | null {
  if (!mediaId || !mediaId.startsWith(VTL_POSE_MEDIA_PREFIX)) return null
  return mediaId.slice(VTL_POSE_MEDIA_PREFIX.length) || null
}

/** 从媒体 mediaId 解析音节键（拼写拼音，ü 保留）；非本组件载荷返回 null */
export function syllableFromMediaId(mediaId: string | null | undefined): string | null {
  if (!mediaId || !mediaId.startsWith(VTL_SYLLABLE_MEDIA_PREFIX)) return null
  return mediaId.slice(VTL_SYLLABLE_MEDIA_PREFIX.length) || null
}

/* ------------------------------ 数据形态 ------------------------------ */

/** 静态构型索引（svs-vtl-mandarin-index-v1） */
export interface VtlStaticIndex {
  schema: string
  dataFile: string
  initials: Record<string, { ipa: string; kind: string; poses: string[] }>
  finals: Record<string, { ipa: string; poses: string[] }>
}

/** 静态构型帧（svs-vtl-mandarin-v1 的 poses 值） */
export interface VtlStaticPose extends VtlFrameGeometry {
  ipa: string
  amin_tube_index: number
  uvula_contact_lift_cm: number
  tube_areas_cm2: number[]
  tube_lengths_cm: number[]
  phase: string
  holdFraction: number
}

/** 静态构型数据文件（svs-vtl-mandarin-v1） */
export interface VtlStaticData {
  schema: string
  poses: Record<string, VtlStaticPose>
}

/** 动画序列索引（svs-vtl-mandarin-animations-index-v1）中的音节条目 */
export interface VtlAnimationIndexEntry {
  file: string
  pinyin: string
  char: string
  initial: string
  final: string
  frames: number
  durationSec: number
  poses: string[]
}

/** 动画序列索引（svs-vtl-mandarin-animations-index-v1） */
export interface VtlAnimationIndex {
  schema: string
  animationDir: string
  fps: number
  syllables: Record<string, VtlAnimationIndexEntry>
  restTransitions: Record<string, unknown>
}

/** 序列关键帧标注（烘焙数据自带） */
export interface VtlSequenceKeyframe {
  pose: string
  label: string
  frame: number
}

/** 动画序列帧（vtl-animation-sequence-v1 的 frames 值） */
export interface VtlAnimationFrame extends VtlFrameGeometry {
  i: number
  t: number
  alpha: number
  stage: string
  phase: string
  active_label: string
}

/** 动画序列文件（vtl-animation-sequence-v1） */
export interface VtlSequence {
  schema: string
  id: string
  kind: 'syllable' | 'rest-enter' | 'rest-leave'
  pinyin: string
  char: string
  title: string
  description: string
  fps: number
  frame_count: number
  keyframes: VtlSequenceKeyframe[]
  frames: VtlAnimationFrame[]
}

/* ------------------------------ 播放时间映射 ------------------------------ */

/** 将帧序号钳制到有效范围（0..frameCount-1） */
export function clampFrameIndex(index: number, frameCount: number): number {
  return Math.max(0, Math.min(frameCount - 1, Math.round(index)))
}

/** 播放头时间 → 帧序号（向下取整，末端钳制） */
export function frameIndexAtTime(playheadSec: number, fps: number, frameCount: number): number {
  return clampFrameIndex(Math.floor(playheadSec * fps + 1e-6), frameCount)
}

/** 序列总时长（秒）：末帧时间戳口径（(frameCount-1)/fps），与进度条一致 */
export function sequenceDurationSec(frameCount: number, fps: number): number {
  return frameCount > 0 ? (frameCount - 1) / fps : 0
}

/* ------------------------------ 懒加载与缓存 ------------------------------ */

const ARTICULATION_BASE = `${import.meta.env.BASE_URL}articulation/`

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`声道几何数据加载失败（HTTP ${response.status}）：${url}`)
  }
  return (await response.json()) as T
}

function cached<T>(slot: { promise: Promise<T> | null }, load: () => Promise<T>): Promise<T> {
  if (!slot.promise) slot.promise = load()
  return slot.promise
}

const headSlot: { promise: Promise<VtlHeadContext> | null } = { promise: null }

/** 注册头部剪影（渲染器人脸轮廓与鼻腔参考；一次加载，进程级缓存） */
export function loadRegisteredHead(): Promise<VtlHeadContext> {
  return cached(headSlot, async () => {
    const head = await fetchJson<RegisteredHead>(`${ARTICULATION_BASE}registered-head.json`)
    return prepareHead({ outline: head.outline as Point[], nasal: head.nasal as Point[][] })
  })
}

const staticSlot: { promise: Promise<{ index: VtlStaticIndex; data: VtlStaticData }> | null } = { promise: null }

/** 全音素静态构型（索引 + 数据文件；一次加载，进程级缓存） */
export function loadStaticGeometry(): Promise<{ index: VtlStaticIndex; data: VtlStaticData }> {
  return cached(staticSlot, async () => {
    const index = await fetchJson<VtlStaticIndex>(`${ARTICULATION_BASE}mandarin-vtl-jd2-index.json`)
    const data = await fetchJson<VtlStaticData>(`${ARTICULATION_BASE}${index.dataFile}`)
    return { index, data }
  })
}

/** 校验并取静态构型：构型键必须在索引登记（避免盲取大文件中的未知键） */
export async function loadStaticPose(poseKey: string): Promise<VtlStaticPose> {
  const { index, data } = await loadStaticGeometry()
  const registered = [...Object.values(index.initials), ...Object.values(index.finals)].some((entry) =>
    entry.poses.includes(poseKey),
  )
  if (!registered) {
    throw new Error(`构型键 ${poseKey} 不在静态几何索引中`)
  }
  const pose = data.poses[poseKey]
  if (!pose) {
    throw new Error(`构型键 ${poseKey} 在索引中登记但数据缺失`)
  }
  return pose
}

const animationIndexSlot: { promise: Promise<VtlAnimationIndex> | null } = { promise: null }

/** 全音节动画索引（一次加载，进程级缓存） */
export function loadAnimationIndex(): Promise<VtlAnimationIndex> {
  return cached(animationIndexSlot, () => fetchJson<VtlAnimationIndex>(`${ARTICULATION_BASE}animations/index.json`))
}

const sequenceSlots = new Map<string, Promise<VtlSequence>>()

/** 按文件名懒加载单条动画序列（每文件一次，进程级缓存） */
export function loadSequenceFile(fileName: string): Promise<VtlSequence> {
  let slot = sequenceSlots.get(fileName)
  if (!slot) {
    slot = fetchJson<VtlSequence>(`${ARTICULATION_BASE}animations/${fileName}`)
    sequenceSlots.set(fileName, slot)
  }
  return slot
}

/** 按拼写拼音解析并加载音节序列（索引先行校验，ü 与音系表拼写一致） */
export async function loadSyllableSequence(syllable: string): Promise<VtlSequence> {
  const index = await loadAnimationIndex()
  const entry = index.syllables[syllable]
  if (!entry) {
    throw new Error(`音节 ${syllable} 不在构音动画索引中`)
  }
  return loadSequenceFile(entry.file)
}
