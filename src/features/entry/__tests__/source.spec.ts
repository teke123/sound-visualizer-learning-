import { describe, expect, it } from 'vitest'
import {
  ENTRY_SOURCES,
  entryQuery,
  isEntrySource,
  parseEntrySource,
  readEntry,
  rememberEntry,
} from '../source'

describe('入口来源：解析与收敛', () => {
  it('三个合法来源都认', () => {
    expect(parseEntrySource('result')).toBe('result')
    expect(parseEntrySource('level')).toBe('level')
    expect(parseEntrySource('home')).toBe('home')
    expect(ENTRY_SOURCES).toEqual(['result', 'level', 'home'])
  })

  it('不认识的值一律当没有，不猜', () => {
    expect(parseEntrySource('wechat')).toBeNull()
    expect(parseEntrySource('')).toBeNull()
    expect(parseEntrySource(undefined)).toBeNull()
    expect(parseEntrySource(null)).toBeNull()
    expect(parseEntrySource(123)).toBeNull()
  })

  it('query 里重复参数取第一个', () => {
    expect(parseEntrySource(['level', 'result'])).toBe('level')
    expect(parseEntrySource(['wechat'])).toBeNull()
  })

  it('isEntrySource 只对三个枚举返回 true', () => {
    expect(isEntrySource('home')).toBe(true)
    expect(isEntrySource('HOME')).toBe(false)
    expect(isEntrySource({})).toBe(false)
  })

  it('拼链接只带合法来源', () => {
    expect(entryQuery('result')).toEqual({ from: 'result' })
  })
})

describe('入口来源：记录', () => {
  it('来源不合法或没有关卡时什么都不记', () => {
    expect(rememberEntry('L01', 'wechat')).toBeNull()
    expect(rememberEntry('L01', undefined)).toBeNull()
    expect(rememberEntry('', 'home')).toBeNull()
  })

  it('合法来源返回记录，字段完整', () => {
    const record = rememberEntry('L01', 'home')
    expect(record).not.toBeNull()
    expect(record?.from).toBe('home')
    expect(record?.levelId).toBe('L01')
    expect(Number.isNaN(Date.parse(record?.at ?? ''))).toBe(false)
  })

  it('没有 storage 的环境（node）读取返回 null，不抛错', () => {
    rememberEntry('L01', 'result')
    expect(readEntry()).toBeNull()
  })
})
