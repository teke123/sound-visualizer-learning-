<script setup lang="ts">
/**
 * VocalTractScene：VTL 声道正中矢状面 SVG 场景（VocalTractProfileView / VocalTractSequencePlayer 共用）。
 * 接收 vocalTractRenderer.buildVocalTractPaths 的路径集合并声明式绑定（路径计算在纯 TS 模块内，
 * 本组件只负责 SVG 结构、裁剪/遮罩 id 作用域与主题配色）。
 * 配色全部经项目主题 CSS 变量（--vs-*，映射约定参照 MaSagittalAnimation.vue）。
 * viewBox 与发射坐标约定：源厘米坐标 (-x, -y) 镜像，嘴唇朝左、咽后壁在右。
 */
import { computed } from 'vue'
import type { VocalTractPaths } from './vocalTractRenderer'

const props = defineProps<{
  /** 一帧的全部 SVG 路径（vocalTractRenderer 产出） */
  paths: VocalTractPaths
  /** 头部鼻腔参考轮廓静态路径（prepareHead 产出，随头部一次计算） */
  nasalPath: string
  /** 画布内叠加标题（如序列标题 · 当前阶段） */
  title: string
  /** 画布内叠加读数行 */
  sub: string
  /** 无障碍说明 */
  label?: string
}>()

/** SVG defs id 作用域：同页多实例（关卡页 / 对比页两侧）互不串扰 */
const uid = `vt-scene-${Math.random().toString(36).slice(2, 8)}`
const maskId = `${uid}-outside-airway`
const nasalCutId = `${uid}-nasal-cut`
const oralEnvId = `${uid}-oral-env`
const tongueOutTeethId = `${uid}-tongue-outside-teeth`
const tongueOutTeethPathId = `${uid}-tongue-outside-teeth-path`
const tongueTissueId = `${uid}-tongue-tissue`
const tongueTissuePathId = `${uid}-tongue-tissue-path`
const dentalId = `${uid}-dental`
const dentalPathId = `${uid}-dental-path`
const upperLipClipId = `${uid}-upper-lip-clip`
const upperLipClipPathId = `${uid}-upper-lip-clip-path`
const lowerLipClipId = `${uid}-lower-lip-clip`
const lowerLipClipPathId = `${uid}-lower-lip-clip-path`
const velumGradId = `${uid}-velum-grad`
const maskUrl = `url(#${maskId})`
const tongueOutTeethUrl = `url(#${tongueOutTeethId})`
const tongueTissueUrl = `url(#${tongueTissueId})`
const dentalUrl = `url(#${dentalId})`
const upperLipClipUrl = `url(#${upperLipClipId})`
const lowerLipClipUrl = `url(#${lowerLipClipId})`
const velumGradUrl = `url(#${velumGradId})`

const ariaLabel = computed(() => props.label ?? props.title)
</script>

<template>
  <svg
    class="vt-scene"
    xmlns="http://www.w3.org/2000/svg"
    viewBox="-9.30 -3.55 15.15 12.85"
    role="img"
    :aria-label="ariaLabel"
  >
    <title>{{ ariaLabel }}</title>
    <defs>
      <mask :id="maskId" maskUnits="userSpaceOnUse" x="-64" y="-64" width="128" height="128">
        <rect x="-64" y="-64" width="128" height="128" fill="white" />
        <path :id="oralEnvId" :d="paths.oralEnv" fill="black" />
        <path :id="nasalCutId" :d="nasalPath" fill="black" fill-rule="evenodd" />
      </mask>
      <clipPath :id="tongueOutTeethId" clipPathUnits="userSpaceOnUse">
        <path :id="tongueOutTeethPathId" :d="paths.tongueOutsideTeethClip" clip-rule="evenodd" />
      </clipPath>
      <clipPath :id="tongueTissueId" clipPathUnits="userSpaceOnUse">
        <path :id="tongueTissuePathId" :d="paths.tongueTissueClip" />
      </clipPath>
      <clipPath :id="dentalId" clipPathUnits="userSpaceOnUse">
        <path :id="dentalPathId" :d="paths.dentalClip" />
      </clipPath>
      <clipPath :id="upperLipClipId" clipPathUnits="userSpaceOnUse">
        <path :id="upperLipClipPathId" :d="paths.upperLipClip" />
      </clipPath>
      <clipPath :id="lowerLipClipId" clipPathUnits="userSpaceOnUse">
        <path :id="lowerLipClipPathId" :d="paths.lowerLipClip" />
      </clipPath>
      <linearGradient :id="velumGradId" gradientUnits="userSpaceOnUse" y1="0" y2="0" :x1="paths.velumGradientX1" :x2="paths.velumGradientX2">
        <stop offset="0" class="velum-grad-start" />
        <stop offset="1" class="velum-grad-end" />
      </linearGradient>
    </defs>

    <g stroke-linejoin="round" stroke-linecap="round">
      <rect class="canvas" x="-11.30" y="-5.55" width="19.15" height="16.85" />

      <!-- 头部剪影与鼻腔参考轮廓 -->
      <path class="head-outline" :d="paths.headOutline" :mask="maskUrl" />
      <path class="nasal-ref" :d="nasalPath" />
      <path class="face-edge" :d="paths.faceBelow" />
      <path class="face-edge" :d="paths.faceAbove" />

      <!-- 声道前后壁（halo + line 双描边） -->
      <template v-for="(wall, i) in paths.walls" :key="i">
        <path class="wall-halo" :d="wall" />
        <path class="wall-line" :d="wall" />
      </template>

      <!-- 舌体 -->
      <g :clip-path="tongueOutTeethUrl">
        <path class="tongue-fill" :d="paths.tongueFill" />
        <path class="tongue-shade-wide" :d="paths.tongueDorsal" :clip-path="tongueTissueUrl" />
        <path class="tongue-shade-mid" :d="paths.tongueDorsal" :clip-path="tongueTissueUrl" />
        <path class="tongue-edge" :d="paths.tongueEdge" />
      </g>

      <!-- 门齿（遮蔽舌体与齿后组织） -->
      <g :clip-path="dentalUrl">
        <rect class="canvas" x="-9.30" y="-3.55" width="15.15" height="12.85" />
      </g>
      <path class="teeth" :d="paths.upperTeeth" />
      <path class="teeth" :d="paths.lowerTeeth" />

      <!-- 上下唇红 -->
      <path class="lip-wide" :d="paths.upperLipRed" :clip-path="upperLipClipUrl" />
      <path class="lip-core" :d="paths.upperLipRed" :clip-path="upperLipClipUrl" />
      <path class="lip-wide" :d="paths.lowerLipRed" :clip-path="lowerLipClipUrl" />
      <path class="lip-core" :d="paths.lowerLipRed" :clip-path="lowerLipClipUrl" />

      <!-- 软腭与会厌 -->
      <path class="velum-fill" :d="paths.velumFill" />
      <path class="velum-edge" :d="paths.velumEdge" />
      <path class="epiglottis" :d="paths.epiglottis" />

      <!-- 气道中心参考线 -->
      <path v-for="(seg, i) in paths.airwaySegs" :key="`airway-${i}`" class="airway-guide" :d="seg" />

      <!-- 左上角正向叠加读数框 -->
      <rect class="caption-box" x="-9.05" y="-3.41" width="10.20" height="1.18" rx="0.18" />
      <text class="caption-title" x="-8.85" y="-2.93">{{ title }}</text>
      <text class="caption-sub" x="-8.85" y="-2.47">{{ sub }}</text>
      <text class="provenance" x="5.50" y="9.05" text-anchor="end">VocalTractLab / m10-r21 / JD2 · 嘴唇朝左</text>
    </g>
  </svg>
</template>

<style scoped lang="sass">
/* 主题映射（参照 MaSagittalAnimation.vue 的 --vs-* 映射约定） */
.vt-scene
  --vt-canvas: var(--vs-card)
  --vt-head-fill: var(--vs-line)
  --vt-nasal-ref: var(--vs-mute)
  --vt-face-edge: var(--vs-mute)
  --vt-wall: var(--vs-mute)
  --vt-tongue-fill: var(--vs-danger-line)
  --vt-tongue-shade: var(--vs-danger-ink)
  --vt-teeth-fill: var(--vs-soft-2)
  --vt-teeth-edge: var(--vs-mute-2)
  --vt-lip: var(--vs-danger-ink)
  --vt-velum: var(--vs-green-line)
  --vt-velum-edge: var(--vs-green-d)
  --vt-epiglottis-fill: var(--vs-line)
  --vt-epiglottis-edge: var(--vs-mute)
  --vt-airway: var(--vs-green)
  --vt-caption-ink: var(--vs-ink)
  --vt-caption-sub: var(--vs-sub)
  display: block
  width: 100%
  height: auto
  aspect-ratio: 15.15 / 12.85

.canvas
  fill: var(--vt-canvas)

.head-outline
  fill: var(--vt-head-fill)
  fill-opacity: 0.52

.nasal-ref
  fill: none
  stroke: var(--vt-nasal-ref)
  stroke-opacity: 0.48
  stroke-width: 0.036px

.face-edge
  fill: none
  stroke: var(--vt-face-edge)
  stroke-width: 0.042px
  opacity: 0.65

.wall-halo
  fill: none
  stroke: var(--vt-wall)
  stroke-width: 0.16px
  opacity: 0.16

.wall-line
  fill: none
  stroke: var(--vt-wall)
  stroke-width: 0.05px

.tongue-fill
  fill: var(--vt-tongue-fill)

.tongue-shade-wide
  fill: none
  stroke: var(--vt-tongue-shade)
  stroke-width: 1.35px
  opacity: 0.22

.tongue-shade-mid
  fill: none
  stroke: var(--vt-tongue-shade)
  stroke-width: 0.55px
  opacity: 0.32

.tongue-edge
  fill: none
  stroke: var(--vt-tongue-shade)
  stroke-width: 0.068px

.teeth
  fill: var(--vt-teeth-fill)
  stroke: var(--vt-teeth-edge)
  stroke-width: 0.036px

.lip-wide
  fill: none
  stroke: var(--vt-lip)
  stroke-width: 0.95px
  opacity: 0.3

.lip-core
  fill: none
  stroke: var(--vt-lip)
  stroke-width: 0.38px
  opacity: 0.45

.velum-fill
  fill: var(--vt-velum)
  stroke: none

.velum-grad-start
  stop-color: var(--vt-velum)
  stop-opacity: 0

.velum-grad-end
  stop-color: var(--vt-velum)
  stop-opacity: 0.78

.velum-edge
  fill: none
  stroke: var(--vt-velum-edge)
  stroke-width: 0.052px

.epiglottis
  fill: var(--vt-epiglottis-fill)
  stroke: var(--vt-epiglottis-edge)
  stroke-width: 0.04px

.airway-guide
  fill: none
  stroke: var(--vt-airway)
  stroke-width: 0.03px
  stroke-dasharray: 0.14px 0.12px
  opacity: 0.8

.caption-box
  fill: var(--vt-canvas)
  fill-opacity: 0.9
  stroke: var(--vs-line)
  stroke-width: 0.03px

.caption-title
  fill: var(--vt-caption-ink)
  font-family: var(--vs-font)
  font-size: 0.46px
  font-weight: 600

.caption-sub
  fill: var(--vt-caption-sub)
  font-family: Consolas, 'Microsoft YaHei', monospace
  font-size: 0.27px

.provenance
  fill: var(--vt-caption-sub)
  font-family: var(--vs-font)
  font-size: 0.24px
</style>
