/**
 * 场景标签（AC04）：通用 / 备考 / 职场。
 * 只改入口与文案，不改关卡内容——同一关从哪个人口进都是同一份内容。
 * 选择写进 localStorage；链接上用 ?tag= 传递，通用路径（不带 tag）仍然直达。
 */
import { ref } from 'vue'

export type SceneTag = 'general' | 'exam' | 'work'

export const SCENE_TAGS: SceneTag[] = ['general', 'exam', 'work']

export const SCENE_LABELS: Record<SceneTag, string> = {
  general: '通用',
  exam: '备考',
  work: '职场',
}

const STORAGE_KEY = 'vs_scene_tag'

function isSceneTag(value: unknown): value is SceneTag {
  return value === 'general' || value === 'exam' || value === 'work'
}

function readStored(): SceneTag {
  try {
    const value = localStorage.getItem(STORAGE_KEY)
    return isSceneTag(value) ? value : 'general'
  } catch {
    return 'general'
  }
}

const tag = ref<SceneTag>(readStored())

export function setSceneTag(next: SceneTag): void {
  tag.value = next
  try {
    localStorage.setItem(STORAGE_KEY, next)
  } catch {
    /* 隐私模式下写不进去，本次会话仍然生效 */
  }
}

/** 从 URL 的 ?tag= 同步（链接带过来时优先于本地存储） */
export function syncSceneTagFromQuery(value: unknown): void {
  if (isSceneTag(value)) setSceneTag(value)
}

export function useSceneTag() {
  return { tag, setSceneTag, tags: SCENE_TAGS, labels: SCENE_LABELS }
}
