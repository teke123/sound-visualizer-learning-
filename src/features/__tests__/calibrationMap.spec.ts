/**
 * 标定元音空间图纯函数契约（features/calibrationMap.ts）：
 * 视野拟合 —— 空会话回落默认大范围、单点按最小半收取景并把当前阈值框
 * 包入、第二元音加入后视野扩张且旧锚点仍被包住；
 * Hz→SVG 投影 —— 方向反转（F2 大靠左、F1 大靠下）、实时点超出视野夹在
 * 边缘与阈值内外判定、阈值框只画当前元音、其它元音锚点带标签、待决断点
 * 投影。
 */
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  ApiError: class ApiError extends Error {},
  DEFAULT_RETRY_AFTER_MS: 2000,
  detectionApi: {},
  identityApi: {},
}))

import type { CalibrationVowelProgress } from '@/api'
import { DEFAULT_VOWEL_VIEW } from '@/renderers/vowelSpace'
import { buildCalibrationMap, fitCalibrationView } from '../calibrationMap'

/** 元音进度替身：条目与中位数按场景给定 */
function vowel(overrides: Partial<CalibrationVowelProgress> = {}): CalibrationVowelProgress {
  return {
    key: 'i',
    displayText: '衣',
    pinyin: 'yī',
    ipa: '[i]',
    targetTakes: 2,
    acceptedTakes: 0,
    done: false,
    takes: [],
    f1Median: null,
    f2Median: null,
    dispersion: null,
    ...overrides,
  }
}

function take(f1: number, f2: number, ordinal = 1) {
  return { f1, f2, f3: 3200, f4: 4000, stability: 0.9, ordinal }
}

/** 已采纳 i 锚点（F1 300 / F2 2300） */
function vowelI() {
  return vowel({
    acceptedTakes: 1,
    done: true,
    takes: [take(300, 2300)],
    f1Median: 300,
    f2Median: 2300,
  })
}

describe('fitCalibrationView', () => {
  it('无任何已采纳数据时回落默认大范围', () => {
    expect(fitCalibrationView([vowel()], 'i')).toEqual(DEFAULT_VOWEL_VIEW)
  })

  it('单点按最小半收取景，并把当前元音阈值框包入视野', () => {
    const view = fitCalibrationView([vowelI()], 'i')
    // F1 包围盒 255–345（框角），半跨 max(45×1.45, 150)=150，中心 300
    expect(view.f1Min).toBeCloseTo(150)
    expect(view.f1Max).toBeCloseTo(450)
    // F2 包围盒 2070–2530，半跨 max(230×1.45, 250)=333.5，中心 2300
    expect(view.f2Min).toBeCloseTo(1966.5)
    expect(view.f2Max).toBeCloseTo(2633.5)
    // 阈值框角点（中位数 ±15% / ±10%）必须落在视野内
    expect(view.f1Min).toBeLessThanOrEqual(300 * (1 - 0.15))
    expect(view.f1Max).toBeGreaterThanOrEqual(300 * (1 + 0.15))
    expect(view.f2Min).toBeLessThanOrEqual(2300 * (1 - 0.1))
    expect(view.f2Max).toBeGreaterThanOrEqual(2300 * (1 + 0.1))
  })

  it('第二元音加入后视野扩张，旧锚点仍在视野内', () => {
    const u = vowel({
      key: 'u',
      displayText: '乌',
      pinyin: 'wū',
      ipa: '[u]',
      acceptedTakes: 1,
      done: true,
      takes: [take(320, 800)],
      f1Median: 320,
      f2Median: 800,
    })
    const view = fitCalibrationView([vowelI(), u], 'u')
    expect(view.f2Min).toBeLessThan(800)
    expect(view.f2Max).toBeGreaterThan(2300)
    expect(view.f1Min).toBeLessThan(300)
    expect(view.f1Max).toBeGreaterThan(320)
    // u 的阈值框角点也被包入
    expect(view.f2Min).toBeLessThanOrEqual(800 * (1 - 0.1))
    expect(view.f2Max).toBeGreaterThanOrEqual(800 * (1 + 0.1))
  })
})

describe('buildCalibrationMap', () => {
  // 干净刻度的视野：宽高各 100，F1 200–400、F2 2000–2400
  const VIEW = { f1Min: 200, f1Max: 400, f2Min: 2000, f2Max: 2400 }

  it('投影方向反转：F2 大靠左、F1 小靠上', () => {
    const layout = buildCalibrationMap({
      vowels: [vowelI()],
      currentVowelKey: 'i',
      live: null,
      pending: null,
      view: VIEW,
      width: 100,
      height: 100,
    })
    expect(layout.dots[0]).toEqual({ x: 25, y: 50, current: true })
  })

  it('实时点按阈值判定 ok，超出视野夹在边缘', () => {
    const input = {
      vowels: [vowelI()],
      currentVowelKey: 'i',
      pending: null,
      view: VIEW,
      width: 100,
      height: 100,
    }
    // F1 340（相对差 0.117 ≤0.15）、F2 2140（0.027 ≤0.1）：入框
    const inside = buildCalibrationMap({ ...input, live: { f1: 340, f2: 2140, f3: null, f4: null, clarity: 1, rmsDb: -20 } })
    expect(inside.live).toEqual({ x: 65, y: 70, ok: true })
    // F1 500（相对差 0.4 >0.15）：越框且越出视野下缘，夹在边缘
    const outside = buildCalibrationMap({ ...input, live: { f1: 500, f2: 2200, f3: null, f4: null, clarity: 1, rmsDb: -20 } })
    expect(outside.live).toEqual({ x: 50, y: 100, ok: false })
    // 当前元音尚无中位数（第 1 条录音中）：无判定基准，视为 ok
    const noMedian = buildCalibrationMap({ ...input, vowels: [vowel({ takes: [] })], live: { f1: 500, f2: 2200, f3: null, f4: null, clarity: 1, rmsDb: -20 } })
    expect(noMedian.live).toEqual({ x: 50, y: 100, ok: true })
  })

  it('阈值框只画当前元音，其它元音锚点带标签', () => {
    const u = vowel({
      key: 'u',
      displayText: '乌',
      pinyin: 'wū',
      ipa: '[u]',
      acceptedTakes: 1,
      done: true,
      takes: [take(350, 2100)],
      f1Median: 350,
      f2Median: 2100,
    })
    const layout = buildCalibrationMap({
      vowels: [vowelI(), u],
      currentVowelKey: 'u',
      live: null,
      pending: null,
      view: VIEW,
      width: 100,
      height: 100,
    })
    expect(layout.passBox).not.toBeNull()
    // 当前元音锚点（叉丝）：u 在 F1 350→y=75、F2 2100→x=75
    expect(layout.anchors.find((a) => a.current)).toEqual({ key: 'u', label: '乌', x: 75, y: 75, current: true })
    // 其它元音锚点（实心点 + 标签）：i 在 F1 300→y=50、F2 2300→x=25
    expect(layout.anchors.find((a) => !a.current)).toEqual({ key: 'i', label: '衣', x: 25, y: 50, current: false })
    // 条目点按元音区分主次
    expect(layout.dots).toContainEqual({ x: 25, y: 50, current: false })
    expect(layout.dots).toContainEqual({ x: 75, y: 75, current: true })
  })

  it('无当前元音时（总览）不画阈值框', () => {
    const layout = buildCalibrationMap({
      vowels: [vowelI()],
      currentVowelKey: null,
      live: null,
      pending: null,
      view: VIEW,
      width: 100,
      height: 100,
    })
    expect(layout.passBox).toBeNull()
    expect(layout.live).toBeNull()
  })

  it('待决断点投影，超出视野夹在边缘', () => {
    const input = {
      vowels: [vowelI()],
      currentVowelKey: 'i',
      live: null,
      view: VIEW,
      width: 100,
      height: 100,
    }
    expect(buildCalibrationMap({ ...input, pending: { f1: 250, f2: 2300 } }).pending).toEqual({ x: 25, y: 25 })
    expect(buildCalibrationMap({ ...input, pending: { f1: 100, f2: 2600 } }).pending).toEqual({ x: 0, y: 0 })
    expect(buildCalibrationMap({ ...input, pending: null }).pending).toBeNull()
  })
})
