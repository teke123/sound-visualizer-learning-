<script setup lang="ts">
/**
 * SagittalProfileView：参数化 2D 矢状面声道剖面视图（FR-603 构形内容媒体，
 * component = 'sagittal-profile'）。输入构音参数（或经内容契约挂载时的默认元音
 * 基线），由 ./sagittalProfile 纯计算模块生成各发音器官的厘米坐标轮廓多边形，
 * 本组件只做 SVG 分层绘制：模型坐标（x 朝前、y 向上）翻转为面朝左的屏幕坐标。
 * 未提供 params props 时内置元音/鼻音基线构型切换（a/i/u/ü/m），用于演示同一
 * 参数化模型可生成不同构型；预设为示意基线，非生理仿真。
 * 渲染配色与 MaSagittalAnimation 同一主题变量。
 */
import { computed, ref } from 'vue'
import {
  ARTICULATION_PRESETS,
  buildSagittalContours,
  resolveArticulation,
  sagittalPath,
  TONGUE_DORSAL_POINTS,
  VIEW_REGION,
  type SagittalArticulation,
  type SagittalOrganName,
  type SagittalPoint,
} from './sagittalProfile'

const props = defineProps<{
  /** 无障碍说明（媒体条目的 altText） */
  label?: string
  /** 外部构音参数（字段可省略，缺省值见 sagittalProfile 模块）；传入后关闭内置预设切换 */
  params?: Partial<SagittalArticulation>
}>()

const PRESET_KEYS = Object.keys(ARTICULATION_PRESETS)
const selectedPreset = ref(PRESET_KEYS[0]!)

/** 外部传入 params 即视为外部驱动模式，隐藏内置预设切换 */
const externalDrive = computed(() => props.params !== undefined)

const effectiveParams = computed<SagittalArticulation>(() => {
  if (externalDrive.value) return resolveArticulation(props.params ?? {})
  return resolveArticulation(ARTICULATION_PRESETS[selectedPreset.value]?.params ?? {})
})

const profile = computed(() => buildSagittalContours(effectiveParams.value))

const caption = computed(() => {
  if (externalDrive.value) return '构型由外部构音参数驱动（参数化示意模型）'
  return ARTICULATION_PRESETS[selectedPreset.value]?.caption ?? ''
})

/** 模型坐标（x 朝前、y 向上，cm）→ SVG 用户坐标（面朝左、y 向下） */
function toSvg(point: SagittalPoint): SagittalPoint {
  return { x: -point.x, y: -point.y }
}

const viewBox = computed(() => {
  const { minX, minY, maxX, maxY } = VIEW_REGION
  return `${-maxX} ${-maxY} ${maxX - minX} ${maxY - minY}`
})

function organPath(name: SagittalOrganName): string {
  const contour = profile.value.contours[name]
  return sagittalPath(contour.points.map(toSvg), contour.closed)
}

/** 舌背表面（舌闭合轮廓的前段采样点），单独加粗描边 */
const tongueSurfacePath = computed(() =>
  sagittalPath(profile.value.contours.tongue.points.slice(0, TONGUE_DORSAL_POINTS).map(toSvg), false),
)

const uid = `sg-prof-${Math.random().toString(36).slice(2, 8)}`
const titleId = `${uid}-title`

const fmt = (value: number) => value.toFixed(2)

/** 固定与动态标注（模型坐标经 toSvg 翻转，字号随视图缩放） */
const labels = computed(() => {
  const hump = profile.value.landmarks.tongueHump
  return [
    { text: '鼻腔', at: toSvg({ x: 2.8, y: 3.35 }) },
    { text: '舌', at: toSvg({ x: hump.x - 0.1, y: hump.y - 0.75 }) },
    { text: '咽腔', at: toSvg({ x: -0.95, y: -3.15 }) },
    { text: '声带', at: toSvg({ x: -0.55, y: -8.85 }) },
  ]
})

/** 软腭标注位置（固定，位于鼻咽区）与其引线终点（软腭尖端附近） */
const velumLabelAt = computed(() => toSvg({ x: 2.75, y: 2.5 }))
const velumLeaderPath = computed(() => {
  const tip = toSvg({ x: profile.value.landmarks.velumTip.x + 0.3, y: profile.value.landmarks.velumTip.y + 0.3 })
  return `M${fmt(velumLabelAt.value.x)} ${fmt(velumLabelAt.value.y)} L${fmt(tip.x)} ${fmt(tip.y)}`
})
</script>

<template>
  <figure class="sagittal-profile" :aria-label="label ?? '矢状面声道剖面'">
    <div v-if="!externalDrive" class="preset-row" role="group" aria-label="构型基线切换">
      <button
        v-for="key in PRESET_KEYS"
        :key="key"
        type="button"
        class="preset-chip"
        :class="{ active: selectedPreset === key }"
        :aria-pressed="selectedPreset === key"
        @click="selectedPreset = key"
      >
        {{ ARTICULATION_PRESETS[key]?.label }}
      </button>
    </div>

    <svg
      class="anatomy"
      xmlns="http://www.w3.org/2000/svg"
      :viewBox="viewBox"
      role="img"
      :aria-labelledby="titleId"
    >
      <title :id="titleId">{{ label ?? '参数化矢状面声道剖面（示意模型）' }}</title>
      <desc>
        正中矢状面发音器官剖面：咽腔后壁、硬腭、软腭、鼻腔、上下齿、上下唇、下颌、
        舌、会厌与声带示意。构型由构音参数（下颌开度、舌位高低前后、唇形圆展、
        软腭开闭、声带状态）驱动生成，为教学示意模型。
      </desc>

      <!-- 咽后壁（组织带） -->
      <path class="tissue" :d="organPath('pharynxWall')" />
      <!-- 鼻腔参考线 -->
      <path class="guide" :d="organPath('nasalCavity')" />
      <!-- 硬腭 / 鼻腔底（骨带） -->
      <path class="bone" :d="organPath('hardPalate')" />
      <!-- 软腭 -->
      <path class="velum" :d="organPath('velum')" />
      <!-- 面部上部参考线（鼻梁-鼻尖-人中） -->
      <path class="edge" :d="organPath('faceUpper')" />
      <!-- 上齿 -->
      <path class="tooth" :d="organPath('upperTeeth')" />
      <!-- 下颌缘与口底 -->
      <path class="edge" :d="organPath('jawFront')" />
      <path class="guide" :d="organPath('mouthFloor')" />
      <!-- 下齿 -->
      <path class="tooth" :d="organPath('lowerTeeth')" />
      <!-- 舌：填充 + 背面加粗描边 -->
      <path class="tongue" :d="organPath('tongue')" />
      <path class="surface" :d="tongueSurfacePath" />
      <!-- 会厌 -->
      <path class="epiglottis" :d="organPath('epiglottis')" />
      <!-- 上下唇（上唇最后绘制，覆盖齿前缘） -->
      <path class="lip" :d="organPath('lowerLip')" />
      <path class="lip" :d="organPath('upperLip')" />
      <!-- 喉前壁参考线与声带示意 -->
      <path class="guide" :d="organPath('larynxFront')" />
      <path class="folds" :d="organPath('vocalFolds')" />

      <!-- 标注 -->
      <g aria-hidden="true">
        <path class="leader" :d="velumLeaderPath" />
        <text
          class="label"
          :x="fmt(velumLabelAt.x)"
          :y="fmt(velumLabelAt.y)"
          text-anchor="middle"
        >软腭</text>
        <text
          v-for="item in labels"
          :key="item.text"
          class="label"
          :x="fmt(item.at.x)"
          :y="fmt(item.at.y)"
          text-anchor="middle"
        >{{ item.text }}</text>
      </g>
    </svg>

    <figcaption class="caption">
      <span class="preset-label" v-if="!externalDrive">{{ ARTICULATION_PRESETS[selectedPreset]?.label }}：</span>{{ caption }}
    </figcaption>
  </figure>
</template>

<style scoped lang="sass">
/* 调色板与 MaSagittalAnimation 保持同一主题映射（示意剖面共用一套配色） */
.sagittal-profile
  --sp-ink: var(--vs-ink)
  --sp-tissue: var(--vs-line)
  --sp-tissue-edge: var(--vs-mute)
  --sp-bone: var(--vs-soft-2)
  --sp-bone-edge: var(--vs-mute)
  --sp-tongue: var(--vs-danger-line)
  --sp-tongue-edge: var(--vs-mute)
  --sp-lip: var(--vs-danger-line)
  --sp-velum: var(--vs-green-line)
  --sp-velum-edge: var(--vs-green-line)
  margin: 0
  width: 100%
  max-width: 480px
  margin-inline: auto
  color: var(--sp-ink)

.anatomy
  width: 100%
  height: auto
  display: block

.tissue
  fill: var(--sp-tissue)
  stroke: var(--sp-tissue-edge)
  stroke-width: 0.04

.guide
  fill: none
  stroke: var(--sp-tissue-edge)
  stroke-width: 0.04
  opacity: 0.55
  stroke-linecap: round
  stroke-linejoin: round

.bone
  fill: var(--sp-bone)
  stroke: var(--sp-bone-edge)
  stroke-width: 0.04

.tooth
  fill: var(--sp-bone)
  stroke: var(--sp-bone-edge)
  stroke-width: 0.05
  stroke-linejoin: round

.velum
  fill: var(--sp-velum)
  stroke: var(--sp-velum-edge)
  stroke-width: 0.05
  stroke-linejoin: round

.tongue
  fill: var(--sp-tongue)
  stroke: var(--sp-tongue-edge)
  stroke-width: 0.03
  stroke-linejoin: round

.surface
  fill: none
  stroke: var(--sp-tongue-edge)
  stroke-width: 0.06
  stroke-linecap: round

.epiglottis
  fill: var(--sp-tissue)
  stroke: var(--sp-tissue-edge)
  stroke-width: 0.04
  stroke-linejoin: round

.lip
  fill: var(--sp-lip)
  stroke: var(--sp-tongue-edge)
  stroke-width: 0.04
  stroke-linejoin: round

.folds
  fill: none
  stroke: var(--vs-brand)
  stroke-width: 0.09
  stroke-linecap: round
  stroke-linejoin: round

.label
  fill: var(--sp-ink)
  /* viewBox 以厘米为用户单位，字号直接用厘米值，随视图等比缩放 */
  font-size: 0.44px

.leader
  fill: none
  stroke: var(--sp-tissue-edge)
  stroke-width: 0.02
  stroke-linecap: round

.preset-row
  display: flex
  gap: 6px
  flex-wrap: wrap
  margin-bottom: 10px

.preset-chip
  min-height: 30px
  padding: 2px 14px
  border-radius: 999px
  border: 1px solid var(--vs-line2)
  background: var(--vs-card)
  cursor: pointer
  font-family: var(--font-ipa)
  font-size: 14px
  color: var(--vs-ink2)
  transition: background 0.16s ease, border-color 0.16s ease
  &.active
    background: var(--vs-soft)
    border-color: var(--vs-coffee)
    color: var(--vs-coffee)
    font-weight: 600
  &:hover
    border-color: var(--vs-line-hover)

.caption
  margin: 8px 0 0
  font-size: 13.5px
  color: var(--vs-sub)
  line-height: 1.6

.preset-label
  font-family: var(--font-ipa)
  font-weight: 600
  color: var(--vs-coffee)
</style>
