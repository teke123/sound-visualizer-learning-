<script setup lang="ts">
/**
 * ZonePathMap：P03 六区闯关定位图（FR-401–404）。
 * 蛇形交错路径：分区胶囊分隔六区（声调 → 单韵母 → 声母 → 复韵母与鼻韵母 →
 * 拼读与拼写 → 易混专项），关卡节点左右交错排布、箭头连线相连；
 * 连线按完成状态区分（已完成段绿色实线，未完成段灰色虚线）；
 * 易混对节点（并排比较）与发音原理文章节点并入路径；底部图例说明节点形态。
 * 布局程序化生成：节点坐标由分区序列推算（蛇形交错、纵向滚动），不逐节点硬编码。
 */
import { computed } from 'vue'
import type { ArticleSummary, ConfusablePair, LevelSkeleton, LevelSummary } from '@/api'
import { matchLevel } from '@/phonology/mandarin'
import AppIcon from '@/components/ui/AppIcon.vue'

const props = withDefaults(
  defineProps<{
    levels: LevelSummary[]
    skeletons?: LevelSkeleton[]
    completedIds?: ReadonlySet<string>
    pairs?: ConfusablePair[]
    nextLevelId?: string | null
    articles?: ArticleSummary[]
  }>(),
  {
    skeletons: () => [],
    completedIds: () => new Set<string>(),
    pairs: () => [],
    nextLevelId: null,
    articles: () => [],
  },
)

const emit = defineEmits<{ (e: 'compare', pair: ConfusablePair): void }>()

// 箭头颜色供 SVG marker 引用（marker 的 fill 不走 CSS 变量，取设计稿色值）
const ARROW_COLORS = { gray: '#a3a3a3', green: '#047857' }

/** 关卡摘要索引（易混对标签显示目标音用） */
const levelsById = computed(() => new Map(props.levels.map((level) => [level.id, level])))

/* ---------------- 布局常量（照 references/Map-html 设计稿取值） ---------------- */
const CANVAS_W = 880
const NODE_SIZE = 64
const ROW_PITCH = 52
const LEFT_X = 368    // 左列节点 x（节点中心 400）
const RIGHT_X = 448   // 右列节点 x（节点中心 480）
const HEADER_BLOCK = 68
const ZONE_GAP = 30

const ZONES = [
  { key: 'tone', name: '声调' },
  { key: 'vowel', name: '单韵母' },
  { key: 'initial', name: '声母' },
  { key: 'final', name: '复韵母与鼻韵母' },
  { key: 'syllable', name: '拼读与拼写' },
] as const

type Side = 'left' | 'right'
type NodeState = 'completed' | 'current' | 'open' | 'closed'

interface PathItem {
  kind: 'header' | 'level' | 'pair' | 'article'
  key: string
  y: number
  side: Side
  x: number
  /** header 分区名 */
  zoneName?: string
  /** level */
  level?: LevelSummary
  state?: NodeState
  label?: string
  ipa?: string | null
  /** pair / article */
  pair?: ConfusablePair
  article?: ArticleSummary
}

/* ---------------- 关卡节点标签与音标 ---------------- */

function levelLabel(level: LevelSummary): string {
  const pinyin = level.pinyin || level.targetSound
  return pinyin.length <= 6 ? pinyin : level.targetSound
}

function levelIpa(level: LevelSummary): string | null {
  return matchLevel({
    layer: level.layer,
    targetSound: level.targetSound,
    pinyin: level.pinyin,
  }).ipa ?? null
}

/* ---------------- 路径序列（分区 → 关卡 → 文章 → 易混对） ---------------- */

const items = computed<PathItem[]>(() => {
  const out: PathItem[] = []
  let y = 0
  let side: Side = 'left'
  const flip = () => {
    side = side === 'left' ? 'right' : 'left'
  }
  const columnX = (w: number) => ((side === 'left' ? LEFT_X : RIGHT_X) + (NODE_SIZE - w) / 2)
  const placedArticleSlugs = new Set<string>()

  for (const zone of ZONES) {
    if (out.length > 0) y += ZONE_GAP
    out.push({ kind: 'header', key: `zone-${zone.key}`, y, side, x: 0, zoneName: zone.name })
    y += HEADER_BLOCK

    const zoneLevelIds = new Set<string>()
    const zoneLevels = props.levels
      .filter((level) => level.zone === zone.key)
      .sort((a, b) => a.order - b.order)
    const zoneSkeletons = props.skeletons
      .filter((skeleton) => skeleton.zone === zone.key)
      .sort((a, b) => a.order - b.order)
    const merged = [
      ...zoneLevels.map((level) => ({ id: level.id, order: level.order, summary: level as LevelSummary | null })),
      ...zoneSkeletons.map((skeleton) => ({ id: skeleton.id, order: skeleton.order, summary: null })),
    ].sort((a, b) => a.order - b.order)
    for (const node of merged) {
      zoneLevelIds.add(node.id)
      const summary = node.summary
      const state: NodeState = summary === null
        ? 'closed'
        : props.completedIds.has(node.id)
          ? 'completed'
          : node.id === props.nextLevelId
            ? 'current'
            : 'open'
      out.push({
        kind: 'level', key: node.id, y, side, x: columnX(NODE_SIZE),
        level: summary ?? undefined,
        state,
        label: summary ? levelLabel(summary) : (zoneSkeletons.find((s) => s.id === node.id)?.targetSound ?? node.id),
        ipa: summary ? levelIpa(summary) : null,
      })
      y += ROW_PITCH
      flip()
    }

    // 文章节点：relatedLevelIds 命中本区关卡的文章挂到本区路径上（每篇只挂一次）
    for (const article of props.articles) {
      if (placedArticleSlugs.has(article.slug)) continue
      if (!(article.relatedLevelIds ?? []).some((id) => zoneLevelIds.has(id))) continue
      placedArticleSlugs.add(article.slug)
      out.push({
        kind: 'article', key: `article-${article.slug}`, y, side, x: columnX(48), article,
      })
      y += ROW_PITCH
      flip()
    }
  }

  // 第 6 区 易混专项：易混对聚合导航（不新建关卡，点击进入并排比较）；
  // 仅展示双方均已开放的对（FR-403 口径，骨架关不成对）
  y += ZONE_GAP
  out.push({ kind: 'header', key: 'zone-confusable', y, side, x: 0, zoneName: '易混专项' })
  y += HEADER_BLOCK
  for (const pair of props.pairs) {
    if (!levelsById.value.has(pair.a) || !levelsById.value.has(pair.b)) continue
    out.push({ kind: 'pair', key: `pair-${pair.a}-${pair.b}`, y, side, x: columnX(56), pair })
    y += ROW_PITCH
    flip()
  }
  return out
})

const canvasH = computed(() => (items.value.at(-1)?.y ?? 0) + NODE_SIZE + 8)

/* ---------------- 连线（节点中心连线，两端各收缩留出元素边缘） ---------------- */

interface Connector { x1: number; y1: number; x2: number; y2: number; tone: 'green' | 'gray'; dashed: boolean }

function centerOf(item: PathItem): { x: number; y: number } {
  if (item.kind === 'header') return { x: CANVAS_W / 2, y: item.y + 22 }
  if (item.kind === 'level') return { x: item.x + NODE_SIZE / 2, y: item.y + NODE_SIZE / 2 }
  return { x: item.x + 28, y: item.y + 17 }
}

const connectors = computed<Connector[]>(() => {
  const list: Connector[] = []
  for (let i = 0; i < items.value.length - 1; i += 1) {
    const a = items.value[i]!
    const b = items.value[i + 1]!
    if (a.kind === 'header' && b.kind === 'header') continue
    const from = centerOf(a)
    const to = centerOf(b)
    const dx = to.x - from.x
    const dy = to.y - from.y
    const len = Math.hypot(dx, dy) || 1
    // 两端各收缩 30px（约节点半径），箭头落在目标元素边缘
    const shrink = 30
    const tone: Connector['tone'] =
      a.kind === 'level' && a.state === 'completed' && (b.kind !== 'level' || b.state !== 'closed')
        ? 'green'
        : 'gray'
    const dashed = b.kind === 'level' && b.state === 'closed'
    list.push({
      x1: from.x + (dx / len) * shrink,
      y1: from.y + (dy / len) * shrink,
      x2: to.x - (dx / len) * shrink,
      y2: to.y - (dy / len) * shrink,
      tone,
      dashed,
    })
  }
  return list
})

/* ---------------- 标签定位（左右交替，靠节点一侧对齐） ---------------- */

const LABEL_W = 220

function labelStyle(item: PathItem) {
  const top = `${item.y + (item.kind === 'level' ? 12 : 6)}px`
  if (item.side === 'left') {
    return { top, right: `${CANVAS_W - LEFT_X + 14}px`, width: `${LABEL_W}px`, textAlign: 'right' as const }
  }
  return { top, left: `${RIGHT_X + NODE_SIZE + 14}px`, width: `${LABEL_W}px`, textAlign: 'left' as const }
}

const STATE_TEXT: Record<NodeState, string> = {
  completed: '已完成',
  current: '当前可进入',
  // 已开放的普通关不再叠加文字提示，节点形态（白底描边）与图例表达状态
  open: '',
  closed: '未开放',
}

/** 关卡节点的可读名称（无障碍）：编号 + 目标音 + 有文字的状态 */
function levelAria(item: PathItem): string {
  const state = STATE_TEXT[item.state!]
  return `${item.level!.id} ${item.label}${state ? `，${state}` : ''}`
}

/** 节点旁标签的副行：音标 + 有文字的状态（open 状态不显示文字） */
function labelSub(item: PathItem): string {
  const parts: string[] = []
  if (item.ipa) parts.push(`[${item.ipa}]`)
  const state = STATE_TEXT[item.state!]
  if (state) parts.push(state)
  return parts.join(' · ')
}
</script>

<template>
  <div class="zone-map">
    <div class="map-scroll">
      <div class="map-canvas" :style="{ width: `${CANVAS_W}px`, height: `${canvasH}px` }">
        <svg class="map-links" :width="CANVAS_W" :height="canvasH" aria-hidden="true">
          <defs>
            <marker id="zone-map-arrow-gray" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">
              <path d="M0 0 L7 3.5 L0 7 z" :fill="ARROW_COLORS.gray" />
            </marker>
            <marker id="zone-map-arrow-green" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">
              <path d="M0 0 L7 3.5 L0 7 z" :fill="ARROW_COLORS.green" />
            </marker>
          </defs>
          <line
            v-for="(line, index) in connectors"
            :key="index"
            :x1="line.x1" :y1="line.y1" :x2="line.x2" :y2="line.y2"
            :class="line.tone === 'green' ? 'link-green' : 'link-gray'"
            :stroke-dasharray="line.dashed ? '5 6' : undefined"
            :marker-end="`url(#zone-map-arrow-${line.tone})`"
          />
        </svg>

        <template v-for="item in items" :key="item.key">
          <!-- 分区胶囊 -->
          <div v-if="item.kind === 'header'" class="zone-pill" :style="{ top: `${item.y}px` }">
            <AppIcon name="check" size="sm" />
            <span>{{ item.zoneName }}</span>
          </div>

          <!-- 关卡节点（已开放） -->
          <RouterLink
            v-else-if="item.kind === 'level' && item.level && item.state !== 'closed'"
            class="map-node"
            :class="item.state"
            :style="{ left: `${item.x}px`, top: `${item.y}px` }"
            :to="{ path: `/learn/${item.level.id}`, query: { from: 'map' } }"
            :aria-label="levelAria(item)"
          >
            <AppIcon v-if="item.state === 'completed'" name="check" />
            <span v-else class="node-pinyin">{{ item.label }}</span>
          </RouterLink>

          <!-- 关卡骨架（未开放） -->
          <span
            v-else-if="item.kind === 'level'"
            class="map-node closed"
            :style="{ left: `${item.x}px`, top: `${item.y}px` }"
            aria-label="未开放"
          >
            <AppIcon name="lock" />
          </span>

          <!-- 易混对节点（并排比较） -->
          <button
            v-else-if="item.kind === 'pair'"
            type="button"
            class="pair-node"
            :style="{ left: `${item.x}px`, top: `${item.y}px` }"
            :aria-label="`易混对并排比较`"
            @click="emit('compare', item.pair!)"
          >
            <svg viewBox="0 0 56 34" width="56" height="34" aria-hidden="true">
              <circle cx="17" cy="17" r="14" class="pair-circle" />
              <circle cx="39" cy="17" r="14" class="pair-circle" />
            </svg>
            <span class="pair-tag">比较</span>
          </button>

          <!-- 文章节点（发音原理） -->
          <RouterLink
            v-else
            class="article-node"
            :style="{ left: `${item.x}px`, top: `${item.y}px` }"
            :to="`/principles/${item.article!.slug}`"
            :aria-label="`文章：${item.article!.title}`"
          >
            <AppIcon name="book" />
          </RouterLink>

          <!-- 节点旁标签（目标音 + 音标；编号与状态提示由节点形态与图例表达） -->
          <div v-if="item.kind === 'level' && item.level" class="node-label" :style="labelStyle(item)">
            <div class="label-title">{{ item.label }}</div>
            <div v-if="labelSub(item)" class="label-sub">{{ labelSub(item) }}</div>
          </div>
          <div v-else-if="item.kind === 'pair'" class="node-label" :style="labelStyle(item)">
            <div class="label-title">
              {{ levelsById.get(item.pair!.a)?.targetSound ?? item.pair!.a }}
              ↔
              {{ levelsById.get(item.pair!.b)?.targetSound ?? item.pair!.b }}
            </div>
            <div class="label-sub">易混对 · 并排比较</div>
          </div>
          <div v-else-if="item.kind === 'article'" class="node-label label-article" :style="labelStyle(item)">
            <div class="label-title label-title--article">{{ item.article!.title }}</div>
            <div class="label-sub">发音原理 · 文章</div>
          </div>
        </template>
      </div>
    </div>

    <div class="map-legend" aria-label="图例">
      <span><i class="dot dot-completed" />已完成</span>
      <span><i class="dot dot-current" />当前可进入</span>
      <span><i class="dot dot-closed" />未开放</span>
      <span><i class="dot dot-article" />文章</span>
      <span><i class="dot dot-pair" />易混对挑战</span>
    </div>
  </div>
</template>

<style scoped lang="sass">
/* 设计稿色值（references/Map-html）：emerald/green/orange/violet 一套 */
$emerald: #047857
$emerald-deep: #065f46
$emerald-soft: #ecfdf5
$emerald-line: #a7f3d0
$green: #22c55e
$green-deep: #15803d
$orange: #c2410c
$orange-bg: #fff7ed
$orange-line: #f97316
$violet: #7c3aed
$violet-line: #8b5cf6

.zone-map
  display: flex
  flex-direction: column
  gap: 12px

.map-scroll
  overflow-x: auto
  padding-bottom: 4px

.map-canvas
  position: relative
  margin: 0 auto

.map-links
  position: absolute
  inset: 0

.link-green
  stroke: $emerald
  stroke-width: 2.5
  fill: none

.link-gray
  stroke: #d4d4d4
  stroke-width: 2
  fill: none

/* 分区胶囊 */
.zone-pill
  position: absolute
  left: 50%
  transform: translateX(-50%)
  height: 44px
  padding: 0 28px
  border-radius: 999px
  background: $emerald-soft
  border: 1px solid $emerald-line
  color: $emerald
  display: flex
  align-items: center
  gap: 8px
  font-size: 15px
  font-weight: 800
  z-index: 1
  white-space: nowrap

/* 关卡节点（64×64 圆） */
.map-node
  position: absolute
  width: 64px
  height: 64px
  border-radius: 999px
  display: flex
  align-items: center
  justify-content: center
  text-decoration: none
  z-index: 1

.map-node.completed
  background: $green
  box-shadow: 0 4px 0 $green-deep
  color: #fff

.map-node.current
  background: $emerald
  box-shadow: 0 4px 0 $emerald-deep
  color: #fff

.map-node.open
  background: var(--vs-card)
  border: 2px solid var(--vs-line2)
  color: var(--vs-ink)
  font-weight: 800

.map-node.open:hover
  border-color: $emerald
  background: $emerald-soft

.map-node.closed
  background: var(--vs-panel)
  color: var(--vs-mute)

.node-pinyin
  font-size: 16px
  font-weight: 800

/* 易混对节点（双圆 + 比较胶囊） */
.pair-node
  position: absolute
  width: 56px
  padding: 0
  background: none
  border: none
  cursor: pointer
  display: flex
  flex-direction: column
  align-items: center
  gap: 4px
  z-index: 1

.pair-circle
  fill: var(--vs-card)
  stroke: $orange-line
  stroke-width: 2

.pair-node:hover .pair-circle
  stroke: $orange

.pair-tag
  font-size: 10px
  font-weight: 700
  padding: 2px 8px
  border-radius: 999px
  background: $orange-bg
  color: $orange

/* 文章节点（紫色书本圆点） */
.article-node
  position: absolute
  width: 48px
  height: 48px
  border-radius: 999px
  background: var(--vs-card)
  border: 2px solid $violet-line
  color: $violet
  display: flex
  align-items: center
  justify-content: center
  text-decoration: none
  z-index: 1

.article-node:hover
  border-color: $violet
  background: #f5f3ff

/* 节点旁标签 */
.node-label
  position: absolute
  z-index: 1
  pointer-events: none

.label-title
  font-size: 13px
  font-weight: 800
  color: var(--vs-ink)

.label-title--article
  font-weight: 700
  font-size: 12px
  line-height: 1.4

.label-sub
  font-size: 11px
  font-weight: 600
  color: var(--vs-sub)
  margin-top: 2px

.label-current
  color: $emerald

/* 图例 */
.map-legend
  display: flex
  justify-content: center
  flex-wrap: wrap
  gap: 20px
  font-size: 12px
  font-weight: 600
  color: var(--vs-sub)

.map-legend span
  display: inline-flex
  align-items: center
  gap: 6px

.dot
  width: 14px
  height: 14px
  border-radius: 999px
  display: inline-block

.dot-completed
  background: $green

.dot-current
  background: $emerald

.dot-closed
  background: var(--vs-panel)
  border: 1px solid var(--vs-line2)

.dot-article
  background: var(--vs-card)
  border: 2px solid $violet-line

.dot-pair
  background: var(--vs-card)
  border: 2px solid $orange-line
</style>
