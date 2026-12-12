/**
 * 入口来源（纪要待办：确定用户入口来源记录方式，影响跳关推荐）。
 *
 * 口径（与 E 的任务单一致，改口径要同步改那里）：
 * - 结果页点推荐卡 → /learn/<关卡id>?from=result
 * - 关卡页点上一关 / 下一关 → ?from=level
 * - 首页、发音地图进入 → ?from=home
 * 不带 from 的通用路径照常直达，按「未记录来源」处理，不编造。
 *
 * 落地：关卡页读到 from 后写入 sessionStorage（键 vs_entry_from），
 * 供跳关统计读取；本轮不落后端字段，等 C 加接口后再上报。
 */
export type EntrySource = 'result' | 'level' | 'home'

export const ENTRY_SOURCES: readonly EntrySource[] = ['result', 'level', 'home']

export const ENTRY_STORAGE_KEY = 'vs_entry_from'

export interface EntryRecord {
  /** 来源入口 */
  from: EntrySource
  /** 进入的关卡 */
  levelId: string
  /** 进入时间（ISO） */
  at: string
}

export function isEntrySource(value: unknown): value is EntrySource {
  return value === 'result' || value === 'level' || value === 'home'
}

/** 把路由 query 里的 from 收敛成合法来源；不认识的一律当没有 */
export function parseEntrySource(value: unknown): EntrySource | null {
  if (Array.isArray(value)) return parseEntrySource(value[0])
  return isEntrySource(value) ? value : null
}

/** 拼链接用：只给合法来源加 query，不合法就不加，避免脏参数流进 URL */
export function entryQuery(from: EntrySource): { from: EntrySource } {
  return { from }
}

/** 关卡页进入时调用：把来源记进 sessionStorage（隐私模式写不进也不报错） */
export function rememberEntry(levelId: string, from: unknown): EntryRecord | null {
  const source = parseEntrySource(from)
  if (!source || !levelId) return null
  const record: EntryRecord = { from: source, levelId, at: new Date().toISOString() }
  try {
    sessionStorage.setItem(ENTRY_STORAGE_KEY, JSON.stringify(record))
  } catch {
    /* 无 storage 环境（隐私模式 / 测试）不阻断页面 */
  }
  return record
}

/** 读取最近一次入口来源（统计用） */
export function readEntry(): EntryRecord | null {
  try {
    const raw = sessionStorage.getItem(ENTRY_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<EntryRecord>
    if (!isEntrySource(parsed.from) || typeof parsed.levelId !== 'string') return null
    return { from: parsed.from, levelId: parsed.levelId, at: String(parsed.at ?? '') }
  } catch {
    return null
  }
}
