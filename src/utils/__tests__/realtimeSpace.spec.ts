/**
 * 实时元音空间口径单测：
 *  - Traunmüller Hz→Bark 标度的已知值与单调性；
 *  - mapToSpace 四种空间（Hz / Bark 差值 / Lobanov z / 个人锚点 z）的映射与
 *    缺 F3、统计未成形、未标定、统计量退化时的定位行为；
 *  - RunningStats 的均值/总体标准差（自由度 n）与复位；
 *  - 视野与空间元数据的不变量。
 */
import { describe, expect, it } from 'vitest'
import { DEFAULT_VOWEL_VIEW } from '../../renderers/vowelSpace'
import {
  REALTIME_SPACES,
  REALTIME_SPACE_INFO,
  REALTIME_VIEWS,
  RunningStats,
  hzToBark,
  mapToSpace,
  type LobanovStats,
  type PersonalLobanovStats,
} from '../realtimeSpace'

/** 会话 Lobanov 统计量（任意可用形状） */
const SESSION_STATS: LobanovStats = { mean1: 500, std1: 100, mean2: 1500, std2: 300 }

/** 个人标定统计量（锚点口径，与 vowelSpaceGlobal 前两共振峰分量同形） */
const PERSONAL: PersonalLobanovStats = { mean1: 320, std1: 60, mean2: 1400, std2: 250 }

describe('hzToBark（Traunmüller 1990）', () => {
  it('已知参考值：1 kHz 约 8.53 Bark、200 Hz 约 1.95 Bark', () => {
    expect(hzToBark(1000)).toBeCloseTo(8.5274, 3)
    expect(hzToBark(200)).toBeCloseTo(1.9524, 3)
  })

  it('频率越高 Bark 越大（单调递增）', () => {
    for (const [low, high] of [[200, 400], [1000, 2000], [3000, 4000]] as const) {
      expect(hzToBark(high)).toBeGreaterThan(hzToBark(low))
    }
  })
})

describe('mapToSpace：hz', () => {
  it('横轴取 F2、纵轴取 F1（渲染层再负责方向反转）', () => {
    expect(mapToSpace('hz', 600, 1200, null)).toEqual([1200, 600])
  })
})

describe('mapToSpace：bark', () => {
  it('缺 F3 的帧无法定位纵轴，返回 null', () => {
    expect(mapToSpace('bark', 600, 1200, null)).toBeNull()
  })

  it('横轴 Z2−Z1、纵轴 Z3−Z2（逐点换算）', () => {
    const [x, y] = mapToSpace('bark', 600, 1200, 2500)!
    expect(x).toBeCloseTo(hzToBark(1200) - hzToBark(600), 10)
    expect(y).toBeCloseTo(hzToBark(2500) - hzToBark(1200), 10)
  })
})

describe('mapToSpace：lobanov（会话累积统计）', () => {
  it('按会话均值/标准差换算 z 分数', () => {
    const [x, y] = mapToSpace('lobanov', 600, 1800, null, { stats: SESSION_STATS })
    expect(x).toBeCloseTo((1800 - 1500) / 300, 10)
    expect(y).toBeCloseTo((600 - 500) / 100, 10)
  })

  it('统计未成形（标准差为 0，通常只发了一个元音）时定位到原点', () => {
    expect(mapToSpace('lobanov', 600, 1800, null)).toEqual([0, 0])
    expect(mapToSpace('lobanov', 600, 1800, null, { stats: { mean1: 500, std1: 0, mean2: 1500, std2: 300 } })).toEqual([0, 0])
  })
})

describe('mapToSpace：personalLobanov（个人锚点口径）', () => {
  it('未标定时该帧不定位（返回 null，不落原点）', () => {
    expect(mapToSpace('personalLobanov', 600, 1200, null)).toBeNull()
    expect(mapToSpace('personalLobanov', 600, 1200, null, { personal: null })).toBeNull()
  })

  it('统计量退化（标准差为 0）时返回 null', () => {
    expect(mapToSpace('personalLobanov', 600, 1200, null, { personal: { mean1: 320, std1: 0, mean2: 1400, std2: 250 } })).toBeNull()
  })

  it('z = ((F2−μ2)/σ2, (F1−μ1)/σ1)，与语料侧锚点口径同式', () => {
    const [x, y] = mapToSpace('personalLobanov', 500, 1900, null, { personal: PERSONAL })!
    expect(x).toBeCloseTo((1900 - 1400) / 250, 10)
    expect(y).toBeCloseTo((500 - 320) / 60, 10)
  })

  it('锚点均值处的点落在原点', () => {
    const [x, y] = mapToSpace('personalLobanov', PERSONAL.mean1, PERSONAL.mean2, null, { personal: PERSONAL })!
    expect(x).toBeCloseTo(0, 10)
    expect(y).toBeCloseTo(0, 10)
  })
})

describe('RunningStats（总体标准差，自由度 n）', () => {
  it('均值与总体标准差：[2, 4] → mean 3、std 1', () => {
    const stats = new RunningStats()
    stats.push(2)
    stats.push(4)
    expect(stats.stats.mean).toBe(3)
    expect(stats.stats.std).toBe(1)
  })

  it('单帧标准差为 0（统计未成形的来源）', () => {
    const stats = new RunningStats()
    stats.push(7)
    expect(stats.stats).toEqual({ mean: 7, std: 0 })
  })

  it('空统计为 0/0；reset 后归零', () => {
    const stats = new RunningStats()
    expect(stats.stats).toEqual({ mean: 0, std: 0 })
    stats.push(1)
    stats.push(3)
    stats.reset()
    expect(stats.stats).toEqual({ mean: 0, std: 0 })
  })
})

describe('视野与空间元数据', () => {
  it('Hz 空间沿用默认元音视野，归一化空间固定 ±3', () => {
    expect(REALTIME_VIEWS.hz).toEqual(DEFAULT_VOWEL_VIEW)
    for (const id of ['lobanov', 'personalLobanov'] as const) {
      expect(REALTIME_VIEWS[id]).toEqual({ f1Min: -3, f1Max: 3, f2Min: -3, f2Max: 3 })
    }
  })

  it('四种空间元数据齐全，仅 Hz 空间画参考光斑', () => {
    expect(REALTIME_SPACES).toEqual(['hz', 'bark', 'lobanov', 'personalLobanov'])
    for (const id of REALTIME_SPACES) {
      const info = REALTIME_SPACE_INFO[id]
      expect(info.label.length).toBeGreaterThan(0)
      expect(info.note.length).toBeGreaterThan(0)
      expect(info.refsOn).toBe(id === 'hz')
    }
  })
})
