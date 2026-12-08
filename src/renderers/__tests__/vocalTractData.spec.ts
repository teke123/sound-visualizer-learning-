/**
 * VTL 声道数据加载模块单测：
 *  - 媒体条目 mediaId 载荷解析（vtl-pose: / vtl-syllable: 前缀约定）；
 *  - 播放时间映射（帧序号钳制、播放头 → 帧）；
 *  - 索引与烘焙数据一致性（反漂移）：静态索引构型键覆盖、动画索引音节文件存在与帧数一致、
 *    fixtures 的 VTL 演示条目与真实烘焙索引互相对应。
 */
import { describe, expect, it } from 'vitest'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  clampFrameIndex,
  frameIndexAtTime,
  poseKeyFromMediaId,
  sequenceDurationSec,
  syllableFromMediaId,
  type VtlAnimationIndex,
  type VtlSequence,
  type VtlStaticIndex,
} from '../vocalTractData'
import { LEVEL_DETAILS, PHONEME_ARTICULATION_ENTRIES } from '@/mocks/fixtures'

const PUBLIC_ARTICULATION = join(process.cwd(), 'public', 'articulation')

/** 任务 02 烘焙的静态几何索引 */
const staticIndex = JSON.parse(readFileSync(join(PUBLIC_ARTICULATION, 'mandarin-vtl-jd2-index.json'), 'utf8')) as VtlStaticIndex

/** 任务 03 烘焙的动画索引 */
const animationIndex = JSON.parse(readFileSync(join(PUBLIC_ARTICULATION, 'animations', 'index.json'), 'utf8')) as VtlAnimationIndex

describe('mediaId 载荷解析', () => {
  it('vtl-pose: 前缀 → 构型键；vtl-syllable: 前缀 → 音节键', () => {
    expect(poseKeyFromMediaId('vtl-pose:initial:m')).toBe('initial:m')
    expect(poseKeyFromMediaId('vtl-pose:final:a:1')).toBe('final:a:1')
    expect(syllableFromMediaId('vtl-syllable:ma')).toBe('ma')
    expect(syllableFromMediaId('vtl-syllable:nv')).toBe('nv')
  })

  it('非本组件载荷、空值与裸前缀返回 null', () => {
    expect(poseKeyFromMediaId('vtl-syllable:ma')).toBeNull()
    expect(poseKeyFromMediaId('img-L01-mouth')).toBeNull()
    expect(poseKeyFromMediaId('vtl-pose:')).toBeNull()
    expect(poseKeyFromMediaId(null)).toBeNull()
    expect(poseKeyFromMediaId(undefined)).toBeNull()
    expect(syllableFromMediaId('vtl-pose:initial:m')).toBeNull()
    expect(syllableFromMediaId('')).toBeNull()
    expect(syllableFromMediaId(undefined)).toBeNull()
  })
})

describe('播放时间映射', () => {
  it('clampFrameIndex：负值归零、越界钳到末帧、四舍五入', () => {
    expect(clampFrameIndex(-5, 26)).toBe(0)
    expect(clampFrameIndex(99, 26)).toBe(25)
    expect(clampFrameIndex(3.6, 26)).toBe(4)
    expect(clampFrameIndex(0, 26)).toBe(0)
  })

  it('frameIndexAtTime：播放头按帧率向下取整，末端钳制', () => {
    expect(frameIndexAtTime(0, 20, 26)).toBe(0)
    expect(frameIndexAtTime(0.049, 20, 26)).toBe(0)
    expect(frameIndexAtTime(0.05, 20, 26)).toBe(1)
    expect(frameIndexAtTime(1.25, 20, 26)).toBe(25)
    expect(frameIndexAtTime(9, 20, 26)).toBe(25)
  })

  it('sequenceDurationSec：末帧时间戳口径，空序列为 0', () => {
    expect(sequenceDurationSec(26, 20)).toBeCloseTo(1.25, 10)
    expect(sequenceDurationSec(1, 20)).toBe(0)
    expect(sequenceDurationSec(0, 20)).toBe(0)
  })
})

describe('静态几何索引（任务 02 数据）', () => {
  it('索引登记的构型键去重后恰为 116，与数据文件 poseCount 一致', () => {
    const keys = new Set<string>()
    for (const entry of Object.values(staticIndex.initials)) {
      for (const pose of entry.poses) keys.add(pose)
    }
    for (const entry of Object.values(staticIndex.finals)) {
      for (const pose of entry.poses) keys.add(pose)
    }
    expect(keys.size).toBe(116)
    const data = JSON.parse(readFileSync(join(PUBLIC_ARTICULATION, 'mandarin-vtl-jd2.json'), 'utf8')) as {
      poseCount: number
      poses: Record<string, unknown>
    }
    expect(data.poseCount).toBe(116)
    expect(Object.keys(data.poses)).toHaveLength(116)
    for (const key of keys) expect(data.poses[key], `构型 ${key} 应在数据文件中`).toBeDefined()
  })
})

describe('动画索引（任务 03 数据）', () => {
  it('全部音节条目的序列文件存在，帧数与文件一致', () => {
    const entries = Object.values(animationIndex.syllables)
    expect(entries.length).toBeGreaterThanOrEqual(390)
    for (const entry of entries) {
      const file = join(PUBLIC_ARTICULATION, 'animations', entry.file)
      expect(existsSync(file), `序列文件 ${entry.file} 应存在`).toBe(true)
    }
    for (const pinyin of ['a', 'ba', 'pa', 'na', 'la', 'ma', 'zhi', 'nü', 'gua']) {
      const entry = animationIndex.syllables[pinyin]
      expect(entry, `音节 ${pinyin} 应在索引中`).toBeDefined()
      const seq = JSON.parse(readFileSync(join(PUBLIC_ARTICULATION, 'animations', entry!.file), 'utf8')) as VtlSequence
      expect(seq.frame_count).toBe(entry!.frames)
      expect(seq.frames).toHaveLength(entry!.frames)
      expect(seq.fps).toBe(animationIndex.fps)
      expect(seq.frames[0]!.pts).toHaveLength(230)
    }
  })
})

describe('fixtures 的 VTL 演示条目与烘焙索引互相对应', () => {
  /** 从关卡详情收集 component = 'vtl-profile' / 'vtl-sequence' 的媒体条目 */
  function collectVtlEntries(): Array<{ levelId: string; component: string; mediaId: string }> {
    const entries: Array<{ levelId: string; component: string; mediaId: string }> = []
    for (const [levelId, level] of Object.entries(LEVEL_DETAILS)) {
      for (const media of level.articulation?.media ?? []) {
        if (media.component === 'vtl-profile' || media.component === 'vtl-sequence') {
          entries.push({ levelId, component: media.component, mediaId: media.mediaId })
        }
      }
    }
    return entries
  }

  it('每关同时具备剖面与序列两类条目，载荷前缀与 component 对应', () => {
    const entries = collectVtlEntries()
    expect(entries.length).toBeGreaterThanOrEqual(12)
    for (const entry of entries) {
      if (entry.component === 'vtl-profile') {
        expect(entry.mediaId.startsWith('vtl-pose:'), `${entry.levelId} 剖面条目载荷前缀`).toBe(true)
      } else {
        expect(entry.mediaId.startsWith('vtl-syllable:'), `${entry.levelId} 序列条目载荷前缀`).toBe(true)
      }
    }
  })

  it('载荷构型键全部登记在静态索引，载荷音节全部在动画索引且有文件', () => {
    for (const entry of collectVtlEntries()) {
      if (entry.component === 'vtl-profile') {
        const poseKey = poseKeyFromMediaId(entry.mediaId)
        const registered =
          [...Object.values(staticIndex.initials), ...Object.values(staticIndex.finals)].some((e) => e.poses.includes(poseKey!))
        expect(registered, `构型 ${poseKey} 应登记在静态索引`).toBe(true)
      } else {
        const syllable = syllableFromMediaId(entry.mediaId)
        const indexEntry = animationIndex.syllables[syllable!]
        expect(indexEntry, `音节 ${syllable} 应在动画索引中`).toBeDefined()
        expect(existsSync(join(PUBLIC_ARTICULATION, 'animations', indexEntry!.file))).toBe(true)
      }
    }
  })
})

describe('全音素发音媒体库（fixtures mock 数据）与烘焙索引互相对应', () => {
  it('声母/韵母键覆盖与静态烘焙索引完全一致（25 声母键 + 39 韵母键）', () => {
    const initialKeys = PHONEME_ARTICULATION_ENTRIES
      .filter((entry) => entry.soundType === 'initial')
      .map((entry) => entry.soundKey)
    const finalKeys = PHONEME_ARTICULATION_ENTRIES
      .filter((entry) => entry.soundType === 'final')
      .map((entry) => entry.soundKey)
    expect(new Set(initialKeys)).toEqual(new Set(Object.keys(staticIndex.initials)))
    expect(new Set(finalKeys)).toEqual(new Set(Object.keys(staticIndex.finals)))
  })

  it('每条目具备声道剖面（vtl-profile），载荷构型键登记在静态索引', () => {
    for (const entry of PHONEME_ARTICULATION_ENTRIES) {
      const profiles = entry.media.filter((m) => m.component === 'vtl-profile')
      expect(profiles.length, `${entry.soundType}/${entry.soundKey} 应恰一条剖面`).toBe(1)
      const poseKey = poseKeyFromMediaId(profiles[0]!.mediaId)
      expect(poseKey, `${entry.soundType}/${entry.soundKey} 载荷前缀`).toBeTruthy()
      const registered =
        [...Object.values(staticIndex.initials), ...Object.values(staticIndex.finals)].some((e) =>
          e.poses.includes(poseKey!),
        )
      expect(registered, `构型 ${poseKey} 应登记在静态索引`).toBe(true)
    }
  })

  it('带构音动画的条目载荷音节在动画索引且有文件；单韵母/ŋ/ê/er 只配剖面', () => {
    // 单独音素不配构音动画：ŋ 仅作韵尾；单韵母 a/o/e/i/u/ü 与 ê/er 无段间过渡
    const NO_SEQUENCE_KEYS = new Set(['ŋ', 'ê', 'er', 'a', 'o', 'e', 'i', 'u', 'ü'])
    for (const entry of PHONEME_ARTICULATION_ENTRIES) {
      const sequences = entry.media.filter((m) => m.component === 'vtl-sequence')
      if (NO_SEQUENCE_KEYS.has(entry.soundKey)) {
        expect(sequences.length, `${entry.soundType}/${entry.soundKey} 不配动画`).toBe(0)
        continue
      }
      expect(sequences.length, `${entry.soundType}/${entry.soundKey} 应配构音动画`).toBe(1)
      const syllable = syllableFromMediaId(sequences[0]!.mediaId)
      const indexEntry = animationIndex.syllables[syllable!]
      expect(indexEntry, `音节 ${syllable} 应在动画索引中`).toBeDefined()
      expect(existsSync(join(PUBLIC_ARTICULATION, 'animations', indexEntry!.file))).toBe(true)
    }
  })

  it('全部媒体条目 kind=animation 且 altText 非空', () => {
    for (const entry of PHONEME_ARTICULATION_ENTRIES) {
      for (const media of entry.media) {
        expect(media.kind).toBe('animation')
        expect(media.altText.length).toBeGreaterThan(0)
      }
    }
  })
})
