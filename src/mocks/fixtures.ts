/**
 * MSW 固定样例数据：六区学习路径的代表性样例关卡（与后端种子同口径的 order/zone/
 * mode），覆盖声调（含听辨型 L89/L90 与多字综合 L91）、单韵母、声母（含送气专项）、
 * 复韵母与鼻韵母（含后响 ia 与综合）、拼读与拼写（含整体认读与单音节字词），
 * 外加 L08/L13/L14 支撑易混对。骨架与易混对同六区归属。
 */
import type {
  ArticleCategory,
  ArticleDetail,
  ArticleSummary,
  ArticulationMedia,
  LevelDetail,
  LevelSkeleton,
  LevelSummary,
  PhonemeArticulationEntry,
  ReferenceBand,
} from '@/api'
import { toneOfPinyin } from '@/utils/realtimeAcoustics'


/* --------------------------------- 关卡 ---------------------------------- */

interface LevelSeed {
  id: string
  order: number
  layer: LevelSummary['layer']
  zone: LevelSummary['zone']
  mode?: 'listening'
  type: LevelSummary['type']
  targetSound: string
  pinyin: string
  representativeChar?: string
  title: string
  promptText: string
}

/** ma 四声拼读关：构形内容走真实形态（VTL 剖面与构音动画），与后端种子同口径 */
const MA_LEVEL_IDS = new Set(['L30', 'L31', 'L32', 'L33'])

/** 四声的简化五度走向（归一化时间 → 五度值），供参考带样例插值 */
const TONE_BAND_OUTLINE: Record<number, Array<[number, number]>> = {
  1: [[0, 4.6], [1, 4.6]],
  2: [[0, 2.8], [1, 4.7]],
  3: [[0, 3.2], [0.45, 2.0], [1, 4.2]],
  4: [[0, 4.8], [1, 2.2]],
}

/** 关卡目标音的六人五度离散带样例：按声调走向插值，均值 ±0.35 度，21 比较点 */
function mockReferenceBand(tone: number): ReferenceBand {
  const outline = TONE_BAND_OUTLINE[tone] ?? TONE_BAND_OUTLINE[1]!
  const degreeAt = (u: number) => {
    for (let k = 0; k < outline.length - 1; k += 1) {
      const [t0, d0] = outline[k]!
      const [t1, d1] = outline[k + 1]!
      if (u <= t1) return d0 + ((u - t0) / (t1 - t0)) * (d1 - d0)
    }
    return outline[outline.length - 1]![1]
  }
  return {
    kind: 'degree_mean_sd',
    points: 21,
    segments: [{
      mean: Array.from({ length: 21 }, (_, i) => Number(degreeAt(i / 20).toFixed(3))),
      sd: Array.from({ length: 21 }, () => 0.35),
      count: Array.from({ length: 21 }, () => 6),
    }],
  }
}

/**
 * 关卡演示媒体条目构造（与后端 _vtl_media 同口径）：声道剖面（vtl-profile 单帧静态构型），
 * 音节拼读关另配构音动画（vtl-sequence）。构型键与音节键取自任务 02/03 烘焙数据的索引口径
 * （mandarin-vtl-jd2-index.json / animations/index.json），经 mediaId 前缀载荷传给组件。
 */
function vtlMedia(poseKey: string, syllable?: string): ArticulationMedia[] {
  const poseSuffix = poseKey.endsWith(':closure') ? '（闭塞持阻构型）' : ''
  const media: ArticulationMedia[] = [
    {
      mediaId: `vtl-pose:${poseKey}`,
      kind: 'animation' as const,
      component: 'vtl-profile',
      altText: `声道矢状面剖面：${poseKey}${poseSuffix}（VTL 引擎几何）`,
    },
  ]
  if (syllable) {
    media.push({
      mediaId: `vtl-syllable:${syllable}`,
      kind: 'animation' as const,
      component: 'vtl-sequence',
      altText: `${syllable} 构音动画：VTL 声道逐帧几何，可变速播放与逐帧检视`,
    })
  }
  return media
}

/** 关卡 →（本体构型键, 演示音节或缺省）。单韵母/声母关只保留静态构型剖面；
 * 鼻韵母关配韵腹剖面与整音节构音动画（与后端 _VTL_LEVEL_DEMO 同口径） */
const VTL_DEMO_BY_LEVEL: Record<string, { poseKey: string; syllable?: string }> = {
  L01: { poseKey: 'final:a:1' },
  L07: { poseKey: 'initial:b:closure' },
  L08: { poseKey: 'initial:p:closure' },
  L13: { poseKey: 'initial:n' },
  L14: { poseKey: 'initial:l' },
  L34: { poseKey: 'final:an:1', syllable: 'an' },
  L35: { poseKey: 'final:ang:1', syllable: 'ang' },
  L36: { poseKey: 'final:en:1', syllable: 'en' },
  L37: { poseKey: 'final:eng:1', syllable: 'eng' },
  L38: { poseKey: 'final:in:1', syllable: 'yin' },
  L39: { poseKey: 'final:ing:1', syllable: 'ying' },
  L89: { poseKey: 'initial:m', syllable: 'ma' },
  L90: { poseKey: 'initial:m', syllable: 'ma' },
  L91: { poseKey: 'initial:m', syllable: 'ma' },
  L92: { poseKey: 'final:iii:1', syllable: 'zhi' },
  L94: { poseKey: 'initial:p:closure', syllable: 'pa' },
  L96: { poseKey: 'final:ia:2', syllable: 'ya' },
  L108: { poseKey: 'final:ai:1', syllable: 'ai' },
  L109: { poseKey: 'final:iii:1', syllable: 'zhi' },
  L111: { poseKey: 'final:a:1' },
}

function vtlMediaEntries(levelId: string): ArticulationMedia[] {
  const demo = VTL_DEMO_BY_LEVEL[levelId]
  return demo ? vtlMedia(demo.poseKey, demo.syllable) : []
}

/** ma 拼读四关共用（声调不改变构型）：声母 m 构型 + ma 构音动画 */
const MA_VTL_MEDIA = vtlMedia('initial:m', 'ma')

const SEEDS: LevelSeed[] = [
  // 第 1 区 声调（含听辨型样例与多字综合，与后端学习顺序同口径）
  {
    id: 'L30',
    order: 1,
    layer: 'syllable',
    zone: 'tone',
    type: '拼读',
    targetSound: 'mā',
    pinyin: 'mā',
    representativeChar: '妈',
    title: '拼读「妈」：m 和 a 连起来',
    promptText: '请朗读：「妈」',
  },
  {
    id: 'L31',
    order: 2,
    layer: 'syllable',
    zone: 'tone',
    type: '拼读',
    targetSound: 'má',
    pinyin: 'má',
    representativeChar: '麻',
    title: '拼读「麻」：阳平从中间升上去',
    promptText: '请朗读：「麻」',
  },
  {
    id: 'L32',
    order: 3,
    layer: 'syllable',
    zone: 'tone',
    type: '拼读',
    targetSound: 'mǎ',
    pinyin: 'mǎ',
    representativeChar: '马',
    title: '拼读「马」：上声先降后升',
    promptText: '请朗读：「马」',
  },
  {
    id: 'L33',
    order: 4,
    layer: 'syllable',
    zone: 'tone',
    type: '拼读',
    targetSound: 'mà',
    pinyin: 'mà',
    representativeChar: '骂',
    title: '拼读「骂」：去声从高处落下来',
    promptText: '请朗读：「骂」',
  },
  {
    id: 'L89',
    order: 7,
    layer: 'syllable',
    zone: 'tone',
    mode: 'listening',
    type: '声调',
    targetSound: '轻声',
    pinyin: 'mā·ma',
    representativeChar: '妈',
    title: '轻声：又短又轻的第二字',
    promptText: '',
  },
  {
    id: 'L90',
    order: 8,
    layer: 'syllable',
    zone: 'tone',
    mode: 'listening',
    type: '声调听辨',
    targetSound: '听辨',
    pinyin: 'mā má mǎ mà',
    representativeChar: '妈',
    title: '四声听辨：只听不说',
    promptText: '',
  },
  {
    id: 'L91',
    order: 9,
    layer: 'syllable',
    zone: 'tone',
    type: '声调综合',
    targetSound: '四声',
    pinyin: 'mā má mǎ mà',
    representativeChar: '妈',
    title: '单字声调综合：妈麻马骂',
    promptText: '请逐字朗读：妈，麻，马，骂',
  },
  // 第 2 区 单韵母
  {
    id: 'L01',
    order: 10,
    layer: 'vowel',
    zone: 'vowel',
    type: '单韵母',
    targetSound: 'a',
    pinyin: 'ā',
    representativeChar: '啊',
    title: '单韵母 a：把嘴张大',
    promptText: '请朗读：「啊」',
  },
  // 第 3 区 声母
  {
    id: 'L07',
    order: 18,
    layer: 'initial',
    zone: 'initial',
    type: '声母',
    targetSound: 'b',
    pinyin: 'b',
    representativeChar: '波',
    title: '声母 b：双唇一抿就放开',
    promptText: '请朗读：「波」',
  },
  {
    id: 'L08',
    order: 19,
    layer: 'initial',
    zone: 'initial',
    type: '声母',
    targetSound: 'p',
    pinyin: 'p',
    representativeChar: '坡',
    title: '声母 p：和 b 差在一口气',
    promptText: '请朗读：「坡」',
  },
  {
    id: 'L13',
    order: 24,
    layer: 'initial',
    zone: 'initial',
    type: '声母',
    targetSound: 'n',
    pinyin: 'n',
    representativeChar: '呢',
    title: '声母 n：舌尖顶住上齿龈',
    promptText: '请朗读：「呢」',
  },
  {
    id: 'L14',
    order: 25,
    layer: 'initial',
    zone: 'initial',
    type: '声母',
    targetSound: 'l',
    pinyin: 'l',
    representativeChar: '勒',
    title: '声母 l：舌尖轻抵、气从两边走',
    promptText: '请朗读：「勒」',
  },
  {
    id: 'L94',
    order: 41,
    layer: 'initial',
    zone: 'initial',
    type: '送气专项',
    targetSound: '送气',
    pinyin: 'bà pá',
    representativeChar: '怕',
    title: '送气专项：一口气定区别',
    promptText: '请逐字朗读：爸，怕',
  },
  // 第 4 区 复韵母与鼻韵母
  {
    id: 'L34',
    order: 43,
    layer: 'final',
    zone: 'final',
    type: '鼻韵母',
    targetSound: 'an',
    pinyin: 'an',
    representativeChar: '安',
    title: '鼻韵母 an',
    promptText: '请朗读：「安」',
  },
  {
    id: 'L35',
    order: 44,
    layer: 'final',
    zone: 'final',
    type: '鼻韵母',
    targetSound: 'ang',
    pinyin: 'ang',
    representativeChar: '昂',
    title: '鼻韵母 ang',
    promptText: '请朗读：「昂」',
  },
  {
    id: 'L36',
    order: 45,
    layer: 'final',
    zone: 'final',
    type: '鼻韵母',
    targetSound: 'en',
    pinyin: 'en',
    representativeChar: '恩',
    title: '鼻韵母 en',
    promptText: '请朗读：「恩」',
  },
  {
    id: 'L37',
    order: 46,
    layer: 'final',
    zone: 'final',
    type: '鼻韵母',
    targetSound: 'eng',
    pinyin: 'eng',
    representativeChar: '鞥',
    title: '鼻韵母 eng',
    promptText: '请朗读：「鞥」',
  },
  {
    id: 'L38',
    order: 47,
    layer: 'final',
    zone: 'final',
    type: '鼻韵母',
    targetSound: 'in',
    pinyin: 'in',
    representativeChar: '音',
    title: '鼻韵母 in',
    promptText: '请朗读：「音」',
  },
  {
    id: 'L39',
    order: 48,
    layer: 'final',
    zone: 'final',
    type: '鼻韵母',
    targetSound: 'ing',
    pinyin: 'ing',
    representativeChar: '英',
    title: '鼻韵母 ing',
    promptText: '请朗读：「英」',
  },
  {
    id: 'L96',
    order: 61,
    layer: 'final',
    zone: 'final',
    type: '复韵母',
    targetSound: 'ia',
    pinyin: 'ia',
    representativeChar: '丫',
    title: '复韵母 ia：从 i 滑到 a',
    promptText: '请朗读：「丫」',
  },
  {
    id: 'L108',
    order: 73,
    layer: 'final',
    zone: 'final',
    type: '复韵母综合',
    targetSound: '复韵母',
    pinyin: 'āi èi ǎo ōu',
    representativeChar: '爱',
    title: '复韵母综合：爱妹袄欧耶月',
    promptText: '请逐字朗读：爱，妹，袄，欧，耶，月',
  },
  // 第 5 区 拼读与拼写
  {
    id: 'L109',
    order: 109,
    layer: 'syllable',
    zone: 'syllable',
    type: '整体认读',
    targetSound: '整体认读',
    pinyin: 'zhī chī shī rì zì cì sì',
    representativeChar: '知',
    title: '整体认读（一）：zhi chi shi ri zi ci si',
    promptText: '请逐字朗读：知，吃，诗，日，字，次，四',
  },
  {
    id: 'L111',
    order: 111,
    layer: 'syllable',
    zone: 'syllable',
    type: '单音节字词',
    targetSound: '字词',
    pinyin: '',
    representativeChar: '妈',
    title: '单音节字词：普通话水平测试第一题型口径',
    promptText: '请逐字朗读：妈，麻，马，骂，八，怕，他，地，你，路，哥，课，花，家，七，星，书，日，字，四',
  },
]

export const PUBLISHED_IDS = SEEDS.map((seed) => seed.id)

/** 地图骨架：其余关卡仅身份 + 未开放（模拟 skeletonPublic 标记，order 与六区归属同后端口径） */
export const SKELETONS: LevelSkeleton[] = [
  { id: 'L02', order: 11, layer: 'vowel', zone: 'vowel', targetSound: 'o', availability: 'closed' },
  { id: 'L03', order: 12, layer: 'vowel', zone: 'vowel', targetSound: 'e', availability: 'closed' },
  { id: 'L04', order: 13, layer: 'vowel', zone: 'vowel', targetSound: 'i', availability: 'closed' },
  { id: 'L05', order: 14, layer: 'vowel', zone: 'vowel', targetSound: 'u', availability: 'closed' },
  { id: 'L06', order: 15, layer: 'vowel', zone: 'vowel', targetSound: 'ü', availability: 'closed' },
  { id: 'L15', order: 26, layer: 'initial', zone: 'initial', targetSound: 'g', availability: 'closed' },
  { id: 'L21', order: 32, layer: 'initial', zone: 'initial', targetSound: 'zh', availability: 'closed' },
]

/** 易混对（双方均已开放才展示） */
export const CONFUSABLE_PAIRS = [
  { a: 'L07', b: 'L08' },
  { a: 'L13', b: 'L14' },
  { a: 'L04', b: 'L06' },
]

/** 听辨型关卡（L89 轻声 / L90 四声听辨）的听辨题组样例（真实题目口径与后端种子一致） */
const LISTENING_QUIZZES: Record<string, LevelDetail['quizzes']> = {
  L89: [
    {
      id: 'L89-Q1',
      stimulusMediaId: 'aud-L89-quiz1',
      prompt: '听录音：这个音节读得又长又稳，它是重读音节还是轻声？',
      options: [{ text: '重读音节（调型完整）' }, { text: '轻声（短促轻弱）' }],
      answerIndex: 0,
      explanation: '「妈 mā」读得饱满、调型完整，是重读音节；轻声短而轻，没有稳定的调型。',
    },
    {
      id: 'L89-Q2',
      stimulusMediaId: 'aud-L89-quiz2',
      prompt: '轻声一般出现在词语的哪个位置？',
      options: [{ text: '词的后一个字（如「妈妈的 ma」）' }, { text: '词的第一个字' }],
      answerIndex: 0,
      explanation: '普通话的轻声多出现在双音节词的后一个字，如「妈妈」「石头」「桌子」的第二个字。',
    },
  ],
  L90: [
    {
      id: 'L90-Q1',
      stimulusMediaId: 'aud-L90-quiz1',
      prompt: '听录音：妈 mā。听到的是第几声？',
      options: [{ text: '一声' }, { text: '二声' }, { text: '三声' }, { text: '四声' }],
      answerIndex: 0,
      explanation: '高平调 55：音高从头到尾保持在高音区。',
    },
    {
      id: 'L90-Q2',
      stimulusMediaId: 'aud-L90-quiz2',
      prompt: '听录音：马 mǎ。听到的是第几声？',
      options: [{ text: '一声' }, { text: '二声' }, { text: '三声' }, { text: '四声' }],
      answerIndex: 2,
      explanation: '上声 214：先降到低音区再回升，有明显的低谷。',
    },
    {
      id: 'L90-Q3',
      stimulusMediaId: 'aud-L90-quiz3',
      prompt: '听录音：时 shí。听到的是第几声？',
      options: [{ text: '一声' }, { text: '二声' }, { text: '三声' }, { text: '四声' }],
      answerIndex: 1,
      explanation: '阳平 35：从中音区一路升到高音区。',
    },
    {
      id: 'L90-Q4',
      stimulusMediaId: 'aud-L90-quiz4',
      prompt: '听录音：意 yì。听到的是第几声？',
      options: [{ text: '一声' }, { text: '二声' }, { text: '三声' }, { text: '四声' }],
      answerIndex: 3,
      explanation: '去声 51：从高音区一直降到低音区。',
    },
    {
      id: 'L90-Q5',
      stimulusMediaId: 'aud-L90-quiz5',
      prompt: '听录音：好 hǎo。听到的是第几声？',
      options: [{ text: '一声' }, { text: '二声' }, { text: '三声' }, { text: '四声' }],
      answerIndex: 2,
      explanation: '上声 214：先降后升；对比「号 hào」是四声全降。',
    },
  ],
}

export const LEVEL_SUMMARIES: LevelSummary[] = SEEDS.map((seed) => ({
  id: seed.id,
  order: seed.order,
  layer: seed.layer,
  zone: seed.zone,
  type: seed.type,
  targetSound: seed.targetSound,
  pinyin: seed.pinyin,
  representativeChar: seed.representativeChar,
  title: seed.title,
  demoMediaId: `aud-${seed.id}-demo`,
  availability: 'open' as const,
}))

export const LEVEL_DETAILS: Record<string, LevelDetail> = Object.fromEntries(
  SEEDS.map((seed, index) => {
    const prev = SEEDS[index - 1]
    const next = SEEDS[index + 1]
    const isVowel = seed.layer === 'vowel'
    const listening = seed.mode === 'listening'
    return [
      seed.id,
      {
        id: seed.id,
        order: seed.order,
        layer: seed.layer,
        zone: seed.zone,
        mode: seed.mode ?? 'standard',
        type: seed.type,
        targetSound: seed.targetSound,
        pinyin: seed.pinyin,
        representativeChar: seed.representativeChar,
        title: seed.title,
        nav: {
          prev: prev?.id ?? null,
          next: next?.id ?? null,
          confusables:
            seed.id === 'L07' ? ['L08'] : seed.id === 'L08' ? ['L07'] : seed.id === 'L13' ? ['L14'] : seed.id === 'L14' ? ['L13'] : seed.id === 'L01' ? ['L04'] : seed.id === 'L04' ? ['L01', 'L06'] : seed.id === 'L06' ? ['L04'] : [],
        },
        articulation: MA_LEVEL_IDS.has(seed.id)
          ? {
              // ma 四声关：VTL 声道剖面与构音动画（内置组件渲染）
              media: MA_VTL_MEDIA,
            }
          : {
              media: vtlMediaEntries(seed.id),
            },
        demos: (['FV1', 'FV2', 'FV3', 'MV1', 'MV2', 'MV3'] as const).map((spk) => ({
          mediaId: `aud-${seed.id}-demo-${spk}`,
          speed: 'normal' as const,
          voice: spk,
        })),
        quizzes: LISTENING_QUIZZES[seed.id] ?? [
          {
            id: `${seed.id}-q1`,
            stimulusMediaId: `aud-${seed.id}-quiz1`,
            prompt: '占位题干。',
            options: [{ text: '占位选项 A' }, { text: '占位选项 B' }],
            answerIndex: 0,
            explanation: '占位解析。',
          },
        ],
        practice: [
          `跟着示范音读「${seed.representativeChar ?? seed.targetSound}」三遍，注意听自己的发音和示范像不像。`,
          `放慢速度再读两遍，体会${seed.type === '声母' ? '气流' : '口型'}的变化。`,
        ],
        professional: {
          description: '占位专业与声学说明。',
        },
        detection: listening
          ? undefined
          : {
              promptText: seed.promptText,
              sampleMediaId: `aud-${seed.id}-demo`,
              allowedMetrics: isVowel
                ? ['score', 'tone_curve', 'formants', 'phenomena', 'four_steps']
                : ['score', 'tone_curve', 'phenomena', 'four_steps'],
            },
        referenceBand: listening ? undefined : mockReferenceBand(toneOfPinyin(seed.pinyin) ?? 1),
      } satisfies LevelDetail,
    ]
  }),
)

/* ------------------------- 全音素发音媒体（任务 05） ------------------------- */

/**
 * 全音素发音媒体库（GET /api/phoneme-articulation 的 mock 数据源）：
 * 25 声母键（21 声母 + ŋ 韵尾 + y/w/ɥ 零声母拼写）+ 39 韵母键（含舌尖 -i 前后两变体），
 * 键名与 src/phonology/mandarin.ts 及烘焙索引一致；元组 =（构型键, 演示音节或 null）。
 * 与后端 content_seed_data.py 的 _PHONEME_INITIAL_DEMO / _PHONEME_FINAL_DEMO 同表。
 */
const PHONEME_INITIAL_DEMO: Record<string, [string, string | null]> = {
  b: ['initial:b:closure', 'ba'],
  p: ['initial:p:closure', 'pa'],
  d: ['initial:d:closure', 'da'],
  t: ['initial:t:closure', 'ta'],
  g: ['initial:g:closure', 'ga'],
  k: ['initial:k:closure', 'ka'],
  z: ['initial:z:closure', 'zi'],
  c: ['initial:c:closure', 'ci'],
  zh: ['initial:zh:closure', 'zhi'],
  ch: ['initial:ch:closure', 'chi'],
  j: ['initial:j:closure', 'ji'],
  q: ['initial:q:closure', 'qi'],
  f: ['initial:f', 'fa'],
  s: ['initial:s', 'si'],
  sh: ['initial:sh', 'shi'],
  x: ['initial:x', 'xi'],
  h: ['initial:h', 'ha'],
  m: ['initial:m', 'ma'],
  n: ['initial:n', 'na'],
  'ŋ': ['final:ang:2', null],
  r: ['initial:r', 'ri'],
  y: ['initial:y', 'yi'],
  'ɥ': ['initial:yu', 'yu'],
  w: ['initial:w', 'wu'],
  l: ['initial:l', 'la'],
}

const PHONEME_FINAL_DEMO: Record<string, [string, string | null]> = {
  a: ['final:a:1', null],
  o: ['final:o:1', null],
  e: ['final:e:1', null],
  'ê': ['final:ê:1', null],
  er: ['final:er:1', null],
  '-i': ['final:ii:1', 'zi'],
  '-i-back': ['final:iii:1', 'zhi'],
  i: ['final:i:1', null],
  u: ['final:u:1', null],
  'ü': ['final:v:1', null],
  ai: ['final:ai:1', 'ai'],
  ei: ['final:ei:1', 'ei'],
  ao: ['final:ao:1', 'ao'],
  ou: ['final:ou:1', 'ou'],
  an: ['final:an:1', 'an'],
  en: ['final:en:1', 'en'],
  ang: ['final:ang:1', 'ang'],
  eng: ['final:eng:1', 'eng'],
  ong: ['final:ong:1', 'hong'],
  ia: ['final:ia:2', 'ya'],
  ie: ['final:ie:2', 'ye'],
  iao: ['final:iao:2', 'yao'],
  iou: ['final:iou:2', 'you'],
  ian: ['final:ian:2', 'yan'],
  in: ['final:in:1', 'yin'],
  iang: ['final:iang:2', 'yang'],
  ing: ['final:ing:1', 'ying'],
  ua: ['final:ua:2', 'wa'],
  uo: ['final:uo:2', 'wo'],
  uai: ['final:uai:2', 'wai'],
  uei: ['final:uei:2', 'wei'],
  uan: ['final:uan:2', 'wan'],
  uen: ['final:uen:2', 'wen'],
  uang: ['final:uang:2', 'wang'],
  ueng: ['final:ueng:2', 'weng'],
  'üe': ['final:ve:2', 'yue'],
  'üan': ['final:van:2', 'yuan'],
  'ün': ['final:vn:1', 'yun'],
  iong: ['final:iong:2', 'yong'],
}

function phonemeMedia(kindLabel: string, key: string, poseKey: string, syllable: string | null): ArticulationMedia[] {
  const poseSuffix = poseKey.endsWith(':closure') ? '（闭塞持阻构型）' : ''
  const media: ArticulationMedia[] = [
    {
      mediaId: `vtl-pose:${poseKey}`,
      kind: 'animation',
      component: 'vtl-profile',
      altText: `${kindLabel} ${key} 声道矢状面剖面：${poseKey}${poseSuffix}，含最小截面积与共振峰读数（VTL 引擎几何）`,
    },
  ]
  if (syllable !== null) {
    media.push({
      mediaId: `vtl-syllable:${syllable}`,
      kind: 'animation',
      component: 'vtl-sequence',
      altText: `${kindLabel} ${key} 构音动画（${syllable}）：VTL 声道逐帧几何，可变速播放与逐帧检视`,
    })
  }
  return media
}

export const PHONEME_ARTICULATION_ENTRIES: PhonemeArticulationEntry[] = [
  ...Object.entries(PHONEME_INITIAL_DEMO).map(([soundKey, [poseKey, syllable]]) => ({
    soundType: 'initial' as const,
    soundKey,
    media: phonemeMedia('声母', soundKey, poseKey, syllable),
  })),
  ...Object.entries(PHONEME_FINAL_DEMO).map(([soundKey, [poseKey, syllable]]) => ({
    soundType: 'final' as const,
    soundKey,
    media: phonemeMedia('韵母', soundKey, poseKey, syllable),
  })),
]

/* --------------------------------- 文章 ---------------------------------- */

export const ARTICLE_CATEGORIES: ArticleCategory[] = [
  { id: 1, name: '气' },
  { id: 2, name: '声' },
  { id: 3, name: '口型' },
]

export const ARTICLES: ArticleDetail[] = [
  {
    slug: 'where-air-comes-from',
    title: '气从哪里来：说话的动力',
    category: '气',
    summary: '说话的声音，起点是一口平稳呼出的气。',
    demo: { mediaId: 'aud-L01-demo', text: '啊' },
    markdown: [
      '## 一口气，一串音',
      '',
      '说话前，肺里存着一口气；说话时，这口气稳定地流出来。气流就像水流，没有它，再好的口型也发不出声。',
      '',
      '::: practice',
      '1. 坐直，用鼻子慢慢吸气 4 拍',
      '2. 用嘴匀速吹气 8 拍，手掌放在嘴前感受气流稳定',
      '3. 换成轻轻发「嘶——」，保持气流不断',
      ':::',
      '',
      '::: audio mediaId=aud-L01-demo',
      '示范：平稳送气后发出的 a',
      ':::',
      '',
      '::: pro',
      '语音学上把这称为呼气动能与声门下压的配合；平稳的声门下压是稳定音高与音量的前提。',
      ':::',
    ].join('\n'),
    practice: [
      { title: '匀速吹气', instruction: '坐直慢吸 4 拍，匀速吹气 8 拍' },
      { title: '嘶音保持', instruction: '轻发「嘶——」10 秒保持气流稳定' },
    ],
    references: [
      { title: '呼吸与发声（示例资料）', source: '教学团队', license: '仅本站教学使用' },
    ],
    relatedLevels: [{ levelId: 'L01', available: true }],
  },
  {
    slug: 'how-voice-works',
    title: '声音怎么响：喉咙里的小马达',
    category: '声',
    summary: '声带一开一合，气流就变成了带着音高的声音。',
    demo: { mediaId: 'aud-L07-demo', text: '波' },
    markdown: [
      '## 摸得到的振动',
      '',
      '把手轻轻放在喉咙上，说「啊——」。手指能感到轻微的抖动：这是声带在一张一合地振动。振得快，音高就高；振得慢，音高就低。',
      '',
      '::: audio mediaId=aud-L07-demo',
      '示范：声带振动的 b（不送气）',
      ':::',
      '',
      '::: image mediaId=img-L07-mouth alt=双唇闭合示意',
      '图：双唇闭合的口型',
      ':::',
      '',
      '::: levels ids=L01,L07',
      ':::',
    ].join('\n'),
    practice: [
      { title: '感受振动', instruction: '手放喉咙发「啊——」，感受振动' },
      { title: '对比清浊', instruction: '对比发「嘶」（不振动）与「啊」（振动）' },
    ],
    references: [
      { title: '发声原理（示例资料）', source: '教学团队', license: '仅本站教学使用' },
    ],
    relatedLevels: [{ levelId: 'L07', available: true }],
  },
  {
    slug: 'mouth-shapes',
    title: '嘴和舌头怎么摆：声音的调色盘',
    category: '口型',
    summary: '同样的气流，过不同的口型，就成了不同的音。',
    demo: { mediaId: 'aud-L13-demo', text: '呢' },
    markdown: [
      '## 看得见的差别',
      '',
      '嘴巴张大是 a，拢圆是 u；舌尖顶上去是 n、l，舌面抬起来是 j、q、x。口腔形状一变，声音跟着变——这是「看得见的声音」的由来。',
      '',
      '::: image mediaId=img-L13-mouth alt=舌尖抵上齿龈示意',
      '图：n 的舌尖位置',
      ':::',
      '',
      '::: audio mediaId=aud-L13-demo',
      '示范：n',
      ':::',
      '',
      '::: practice',
      '1. 张大发 a → 拢圆发 u，来回 5 次',
      '2. 舌尖抵上齿龈发 n，再轻抵发 l，各 5 次',
      ':::',
    ].join('\n'),
    practice: [
      { title: '口型轮换', instruction: 'a / u 口型来回 5 次' },
      { title: '舌尖位置', instruction: 'n / l 舌尖位置轮换各 5 次' },
    ],
    references: [
      { title: '普通话口型图集（示例）', source: '教学团队', license: '仅本站教学使用' },
    ],
    relatedLevels: [
      { levelId: 'L01', available: true },
      { levelId: 'L13', available: true },
      { levelId: 'L14', available: true },
    ],
  },
]

export const ARTICLE_SUMMARIES: ArticleSummary[] = ARTICLES.map((article) => ({
  slug: article.slug,
  title: article.title,
  category: article.category,
  summary: article.summary,
  demoMediaId: article.demo?.mediaId,
  relatedLevelIds: (article.relatedLevels ?? []).map((item) => item.levelId),
}))

/* -------------------------------- 标定文本 ------------------------------- */

/** 标定短文（与后端 content_seed_data.CALIBRATION_TEXT 对齐：文本与版本号须同步） */
export const CALIBRATION_TEXT = {
  text: '可是他吹得越厉害，行人就把大衣裹得越紧。到后来，北风没法儿了，只好算了。'
    + '接着太阳出来了。他暖洋洋的照着，没多大工夫，行人就觉得热起来，把大衣脱下来了。'
    + '这样，北风只好承认，两个人当中，还是太阳的本事大。',
  textVersion: 'v4',
}

/** 标定任务配置：边缘元音展示文字与目标条数（与后端 calibration_sessions.VOWEL_TASKS 对齐） */
export const VOWEL_TASKS = [
  { key: 'i', displayText: '衣', pinyin: 'yī', ipa: '[i]', targetTakes: 2 },
  { key: 'u', displayText: '乌', pinyin: 'wū', ipa: '[u]', targetTakes: 2 },
  { key: 'a', displayText: '啊', pinyin: 'ā', ipa: '[a]', targetTakes: 2 },
  { key: 'ü', displayText: '迂', pinyin: 'yū', ipa: '[y]', targetTakes: 2 },
] as const

