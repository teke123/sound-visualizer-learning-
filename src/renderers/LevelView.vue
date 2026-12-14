<script setup lang="ts">
/**
 * LevelView：关卡页纯展示组件（FR-601 统一结构；docs §3.1 桌面双栏工作台）。
 * 头部冻结在页面顶部（sticky）：滚动时标题与拼音一直可见；
 * 头部只保留标题 + 拼音 + IPA 徽章（不显示关卡编号、示例汉字与语音学特征标签）。
 * ≥1024px：左栏为主（更宽，构形 / 目标调型 / 元音空间 / 示范常驻参照，sticky），
 *          右栏训练与检测流（跟练 → 录音 → 页内结果）。
 * <1024px：单列认知顺序：构形 → 目标调型 → 元音空间 → 示范 → 发音要领 → 录音 → 结果。
 * 头部 IPA 徽章由音系数据（matchLevel）补齐。
 * 误区与专业说明已按需求调整移出关卡页（专业说明移至完整检测结果页）。
 * 录音区（#assessment slot）与结果区（#result slot）由页面挂载；
 * 结果区仅在页面提交检测后（hasResult）出现，避免空标题。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { LevelDetail } from '@/api'
import { matchLevel } from '@/phonology/mandarin'
import { corpusKeyOfFinal } from '@/data/corpus'
import { toneOfPinyin, type PitchRangeHz } from '@/utils/realtimeAcoustics'
import ArticulationFigure from './ArticulationFigure.vue'
import ToneTargetCard from './ToneTargetCard.vue'
import VowelSpaceChart from './VowelSpaceChart.vue'
import LobanovVowelSpace from '@/components/LobanovVowelSpace.vue'
import DemoPlayer from '@/components/DemoPlayer.vue'
import PracticeTextList from '@/components/PracticeTextList.vue'

const props = withDefaults(
  defineProps<{
    level: LevelDetail
    mediaResolver: (mediaId: string) => string
    /** 页内检测结果是否已产生（提交成功后置真）：控制「检测结果」区显隐 */
    hasResult?: boolean
    /** 个人参考音域（已标定时传入）：目标调型卡的五度→Hz 标注按个人音域换算 */
    rangeHz?: PitchRangeHz | null
    /** 页面滚动模式（如带小测的关卡，桌面端整页随文档滚动）：
     *  两栏不再是内部滚动容器——若保留 overflow-y: auto + overscroll-behavior: contain，
     *  内容不溢出时滚轮会被滚动容器吞掉、不向文档链式传递，整页滚不动 */
    pageScroll?: boolean
  }>(),
  { hasResult: false, rangeHz: null, pageScroll: false },
)

/** 关卡 → 音系单元格（IPA 徽章与语音学特征标签的兜底数据源，§5.1） */
const phonology = computed(() =>
  matchLevel({
    layer: props.level.layer,
    targetSound: props.level.targetSound,
    pinyin: props.level.pinyin,
  }),
)

/** 目标调型：取关卡拼音的声调符号；无调号（如纯声母关）不展示调型卡 */
const targetTone = computed(() => toneOfPinyin(props.level.pinyin))

/** 目标元音：本关韵母键，落在单元音参考系内的将被元音空间图高亮 */
const targetFinal = computed(() => phonology.value.final?.key ?? null)

/** 目标韵母的语料键（Lobanov 参考图高亮；鼻音韵尾等无语料韵母为 null） */
const corpusFinal = computed(() => corpusKeyOfFinal(targetFinal.value))

/* ------------------- 粘性头部的让位测量（运行时实测） ------------------- */
const headerEl = ref<HTMLElement | null>(null)

/** 顶部让位：窄屏顶部品牌条（sticky）实测高度；桌面隐藏时为 0 */
const topOffsetPx = ref(0)
/** 头部实际高度：sticky 冻结后，左栏参照区的让位距离 */
const headerHeightPx = ref(0)

function readOffsets() {
  const appTopBar = document.querySelector('.app-shell .app-header')
  const barH = appTopBar ? appTopBar.getBoundingClientRect().height : 0
  topOffsetPx.value = barH > 0 ? Math.round(barH) : 0
  headerHeightPx.value = headerEl.value
    ? Math.round(headerEl.value.getBoundingClientRect().height)
    : 0
}

const cssVars = computed(() => ({
  '--lv-top': `${topOffsetPx.value}px`,
  '--lv-head-h': `${headerHeightPx.value}px`,
}))

let headerObserver: ResizeObserver | null = null

onMounted(() => {
  readOffsets()
  window.addEventListener('resize', readOffsets)
  if (headerEl.value && typeof ResizeObserver !== 'undefined') {
    headerObserver = new ResizeObserver(readOffsets)
    headerObserver.observe(headerEl.value)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', readOffsets)
  headerObserver?.disconnect()
  headerObserver = null
})
</script>

<template>
  <article class="level-view" :class="{ 'page-scroll': pageScroll }" :style="cssVars">
    <!-- 关卡头部：类型 / 拼音 / IPA；冻结于页面顶部，滚动可见 -->
    <header ref="headerEl" class="level-header">
      <div class="level-identity">
        <span class="vs-tag">{{ level.type }}</span>
        <h1>{{ level.title }}</h1>
        <span class="level-pinyin">{{ level.pinyin }}</span>
        <span v-if="phonology.ipa" class="ipa-badge">[{{ phonology.ipa }}]</span>
      </div>
    </header>

    <aside class="level-aside">
      <!-- 看得见的构形（FR-603）：内容媒体（图 / 动画 / 视频） -->
      <section id="figure" class="level-section sec-figure" aria-label="构形">
        <ArticulationFigure :articulation="level.articulation" :media-resolver="mediaResolver" />
      </section>

      <!-- 目标调型（赵氏五度）：关卡拼音带调号才展示（纯声母关无调型目标） -->
      <section v-if="targetTone" id="tone-target" class="level-section sec-tone" aria-label="目标调型">
        <h2>目标调型</h2>
        <ToneTargetCard :tone="targetTone" :range-hz="rangeHz" />
      </section>

      <!-- 元音空间（F1–F2）：单元音参考系，本关目标元音高亮 -->
      <section id="vowel-space" class="level-section sec-vowel" aria-label="元音空间">
        <h2>元音空间</h2>
        <VowelSpaceChart :target-final="targetFinal" />
      </section>

      <!-- 参考说话人元音空间（Lobanov 归一化）：6 发音人语料的锚点 z 空间，本关目标韵母高亮 -->
      <section id="vowel-space-lobanov" class="level-section sec-vowel-lobanov" aria-label="参考说话人元音空间">
        <h2>参考说话人元音空间</h2>
        <p class="lobanov-note">
          淡色小点为六位发音人的录音，椭圆为每个元音的主要分布范围；
          完成个人标定后，你的发音位置可直接画在同一坐标系里比较。
        </p>
        <LobanovVowelSpace :highlight-final="corpusFinal" :height="300" />
      </section>

      <!-- 示范音（FR-604）：小标题省略，发音人按钮即标识 -->
      <section id="demo" class="level-section sec-demo" aria-label="示范">
        <DemoPlayer :items="level.demos ?? []" :media-resolver="mediaResolver" />
      </section>
    </aside>

    <main class="level-main">
      <!-- 1 发音要领（FR-605 改版）：发音步骤与方法的纯文本列表 -->
      <section id="practice" class="level-section sec-practice" aria-label="发音要领">
        <h2>发音要领</h2>
        <PracticeTextList :steps="level.practice ?? []" />
      </section>

      <!-- 2 本关录音（FR-609）：由页面挂载 assessment 区；
           已提交后整卡收起（FR-611 录音区收起、结果区原地展开），重录时复原 -->
      <section
        v-if="$slots.assessment && !hasResult"
        id="record"
        class="level-section sec-record"
        aria-label="本关录音"
      >
        <slot name="assessment" />
      </section>

      <!-- 3 检测结果（docs §3.2 页内闭环）：提交成功后才出现，由页面挂载 result 区 -->
      <section
        v-if="$slots.result && hasResult"
        id="result"
        class="level-section sec-result"
        aria-label="检测结果"
      >
        <slot name="result" />
      </section>
    </main>
  </article>
</template>

<style scoped lang="sass">
/* 窄屏（默认）：单列认知顺序。aside/main 摊平（display:contents）。 */
.level-view
  max-width: 820px
  margin: 0 auto
  display: flex
  flex-direction: column

.level-aside,
.level-main
  display: contents

.level-header
  order: 0

.sec-figure
  order: 1

.sec-tone
  order: 2

.sec-vowel
  order: 3

.sec-vowel-lobanov
  order: 3

.sec-demo
  order: 4

.sec-practice
  order: 5

.sec-record
  order: 6

.sec-result
  order: 7

/* 头部冻结：贴着页面顶部（顶栏下方），滚动时常驻可见；底色与页面一致 + 模糊，卡片从下方穿过。
   高度收紧（小上下内边距 + 紧凑标题字号），给主题内容让出更多空间。 */
.level-header
  position: sticky
  top: var(--lv-top, 0px)
  z-index: 50
  background: rgba(var(--vs-bg-rgb), 0.92)
  -webkit-backdrop-filter: blur(10px)
  backdrop-filter: blur(10px)
  margin-bottom: 8px
  padding: 4px 0
  border-bottom: 1px solid var(--vs-line2)

.level-identity
  display: flex
  align-items: center
  gap: 8px
  flex-wrap: wrap

.level-header h1
  font-family: var(--vs-font-display)
  font-size: 20px
  margin: 0
  line-height: 1.25
  font-weight: 600
  letter-spacing: -0.01em

.level-pinyin
  color: var(--vs-ink2)
  font-size: 15px

.ipa-badge
  font-size: 15px
  color: var(--vs-coffee)
  background: var(--vs-soft)
  border: 1px solid var(--vs-brand-line)
  border-radius: 6px
  padding: 0 6px
  font-family: var(--font-ipa)

/* 每个模块一张卡：内容区留白与边框统一 */
.level-section
  margin-top: 16px
  background: var(--vs-card)
  border: 1px solid var(--vs-line)
  border-radius: 8px
  padding: 24px
  box-shadow: var(--vs-sh-1)
  h2
    font-size: 20px
    font-weight: 900
    letter-spacing: -0.3px
    color: var(--vs-ink)
    margin: 0 0 12px
    display: flex
    align-items: center
    gap: 8px
  h2::before
    content: ''
    display: block
    flex: none
    width: 4px
    height: 18px
    border-radius: 2px
    background: linear-gradient(180deg, var(--vs-sand), var(--vs-brand))

.lobanov-note
  margin: 0 0 10px
  font-size: 13px
  color: var(--vs-sub)
  line-height: 1.7

/* 构形自带卡片外观，不再套一层 */
.sec-figure
  background: transparent
  border: none
  box-shadow: none
  padding: 0

/* 每栏首个内容模块紧贴标题栏，不吃 section 的上边距 */
.level-aside .level-section:first-child,
.level-main .level-section:first-child,
.sec-figure
  margin-top: 0

/* 宽屏放宽两栏上限：1440 下右栏（训练与检测流）原来只有约 420px，录音区与结果区都挤。
   1280 起把上限提到 1240px，栏宽比不变（58:42）。 */
@media (min-width: 1280px)
  .level-view
    max-width: 1240px

/* 桌面（≥1024px）：双栏工作台。整页高度固定为一屏，
   左栏（构形 / 目标调型 / 元音空间 / 示范）与头部完全不动，只有右栏（训练与检测流）内部滚动。 */
@media (min-width: 1024px)
  .level-view
    max-width: 1100px
    flex: 1 1 auto
    min-height: 0
    display: grid
    grid-template-columns: 58fr 42fr
    grid-template-rows: auto minmax(0, 1fr)
    grid-template-areas: "header header" "aside main"
    gap: 10px 28px
    align-content: stretch

  .level-header
    grid-area: header
    position: static
    backdrop-filter: none
    -webkit-backdrop-filter: none
    background: transparent

  .level-aside
    display: block
    grid-area: aside
    position: static
    align-self: stretch
    overflow-y: auto
    padding-right: 4px
    overscroll-behavior: contain

  .level-main
    display: block
    grid-area: main
    overflow-y: auto
    padding-right: 8px
    overscroll-behavior: contain

  /* 页面滚动模式（带小测的关卡，整页随文档滚动）：两栏不再是内部滚动容器，
     滚轮直接驱动文档滚动（否则不可滚动的滚动容器 + contain 会吞掉整页滚轮） */
  .level-view.page-scroll .level-aside,
  .level-view.page-scroll .level-main
    overflow-y: visible
    overscroll-behavior: auto
</style>
