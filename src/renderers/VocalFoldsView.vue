<script lang="ts">
/**
 * 跨实例共享的播放器音频分析挂接登记表：
 * 同一 audio 元素只创建一次 MediaElementAudioSourceNode（Web Audio 限制单次绑定），
 * 多个视图实例各自再挂自己的 AnalyserNode。
 */
interface AudioTap {
  context: AudioContext
  source: MediaElementAudioSourceNode
}
const audioTaps = new WeakMap<HTMLAudioElement, AudioTap>()
</script>

<script setup lang="ts">
/**
 * VocalFoldsView：程序化三维声带振动视图（FR-603 构形内容媒体，component = 'vocal-folds'）。
 * 喉镜俯视视角：双侧声带、杓状软骨与甲状软骨前缘全部由代码生成
 * （几何与振动数学见 ./vocalFolds 纯计算模块），可拖拽旋转 / 滚轮缩放。
 *
 * 基频驱动：
 *  - 传入 f0Hz / voiced props 时按外部数据驱动（f0Hz = null 表示无声段）；
 *  - props 缺省时自动跟随全局播放器（stores/player）正在播放的音频：
 *    经 Web Audio AnalyserNode 取分析帧，用 pitchy（与实时基频检测同一算法）
 *    逐帧估计基频与清浊；未播放或清音/静音段回静息呼吸位。
 * 真实基频经对数映射降入慢动作频段演示振动周期（防止时间混叠），
 * 读数始终显示真实基频；遵循 prefers-reduced-motion（静止展示静息位）。
 * three.js 仅在本组件挂载时动态 import（按需代码分割）。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { PitchDetector } from 'pitchy'
import { usePreferredReducedMotion } from '@vueuse/core'
import { usePlayerStore } from '@/stores/player'
import { CLARITY_GATE, F0_MAX_HZ, F0_MIN_HZ, SILENCE_RMS_GATE } from '@/utils/realtimeAcoustics'
import type {
  BufferAttribute,
  BufferGeometry,
  Clock,
  Material,
  Mesh,
  MeshBasicMaterial,
  PerspectiveCamera,
  Scene,
  WebGLRenderer,
} from 'three'
import type { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import {
  buildArytenoidMesh,
  buildFoldMesh,
  buildThyroidArcPositions,
  relativePitchT,
  updateArytenoidPositions,
  updateFoldPositions,
  visualVibrationHz,
  FOLD_LENGTH,
  REST_HALF_GAP,
  VOICED_HALF_GAP,
  type ArytenoidMeshData,
  type FoldMeshData,
} from './vocalFolds'

const props = defineProps<{
  /** 实时基频（Hz）；null = 无声段。与 voiced 任一传入即外部驱动模式 */
  f0Hz?: number | null
  /** 是否浊音（外部驱动模式）；缺省按 f0Hz 是否为空判定 */
  voiced?: boolean
  /** 无障碍说明（媒体条目的 altText） */
  label?: string
}>()

const player = usePlayerStore()
const reducedMotion = usePreferredReducedMotion()

/** 传入任一驱动 props 即视为外部驱动，不再自动跟随播放器 */
const externalDrive = computed(() => props.f0Hz !== undefined || props.voiced !== undefined)

const status = ref<'loading' | 'ready' | 'error'>('loading')
const errorMessage = ref('')
const container = ref<HTMLDivElement | null>(null)

/** 读数（响应式，供模板展示；驱动状态本体保持非响应式） */
const readoutF0 = ref<number | null>(null)
const readoutVoiced = ref(false)
const readoutSlowFactor = ref<number | null>(null)

/* ------------------------------ 驱动状态 ------------------------------ */

/** 目标状态：由 props（外部模式）或播放器实时检测（自动模式）更新 */
let targetF0 = 0
let targetVoiced = false
/** 平滑后的驱动状态：基频读数平滑、收拢程度、幅度包络、振动相位 */
const drive = { f0: 0, closure: 0, amplitude: 0, phase: 0 }

/** 振动幅度随音高衰减（高音区黏膜波幅度变小的观感） */
function amplitudeScale(f0Hz: number): number {
  return 1 - 0.35 * relativePitchT(f0Hz)
}

/* ------------------------ 自动模式：播放器实时基频 ------------------------ */

const ANALYSIS_SAMPLES = 4096
let analyser: AnalyserNode | null = null
let detector: PitchDetector<Float32Array> | null = null
let sampleRate = 48000
let timeData = new Float32Array(ANALYSIS_SAMPLES)

/** 挂接全局播放器的 audio 元素：MediaElementSource 共享，本实例只追加 AnalyserNode */
async function attachToPlayerAudio(): Promise<void> {
  const element = player.getAudioElement()
  if (!element || analyser) return
  try {
    let tap = audioTaps.get(element)
    if (!tap) {
      const context = new AudioContext()
      // 先激活上下文再接管媒体元素：接管后音频完全经由该上下文输出
      await context.resume()
      const source = context.createMediaElementSource(element)
      source.connect(context.destination)
      tap = { context, source }
      audioTaps.set(element, tap)
    }
    if (tap.context.state === 'suspended') await tap.context.resume()
    analyser = tap.context.createAnalyser()
    analyser.fftSize = ANALYSIS_SAMPLES
    analyser.smoothingTimeConstant = 0
    tap.source.connect(analyser)
    sampleRate = tap.context.sampleRate
    timeData = new Float32Array(analyser.fftSize)
    detector = PitchDetector.forFloat32Array(ANALYSIS_SAMPLES)
  } catch {
    // 浏览器策略限制（如缺少用户激活）时无法挂接分析：保持静息位展示
    analyser = null
    detector = null
  }
}

/** 逐帧从分析节点估计基频与清浊，更新目标状态（与实时基频检测同一算法） */
function detectFromPlayer(): void {
  if (!analyser || !detector) return
  analyser.getFloatTimeDomainData(timeData)
  let sumSquares = 0
  for (let i = 0; i < timeData.length; i += 1) sumSquares += timeData[i]! * timeData[i]!
  const rms = Math.sqrt(sumSquares / timeData.length)
  const [hz, clarity] = detector.findPitch(timeData, sampleRate)
  targetVoiced = rms >= SILENCE_RMS_GATE && clarity >= CLARITY_GATE && hz >= F0_MIN_HZ && hz <= F0_MAX_HZ
  if (targetVoiced) targetF0 = hz
}

watch(
  () => player.playing,
  (playing) => {
    if (playing && !externalDrive.value) void attachToPlayerAudio()
  },
)

/* ------------------------------ three 场景 ------------------------------ */

// three 资源句柄：挂载并懒加载完成后填充，卸载时全部释放
let renderer: WebGLRenderer | null = null
let scene: Scene | null = null
let camera: PerspectiveCamera | null = null
let controls: OrbitControls | null = null
let clock: Clock | null = null
let resizeObserver: ResizeObserver | null = null
let rafHandle = 0
let disposed = false

let foldMeshData: FoldMeshData | null = null
let arytenoidData: ArytenoidMeshData | null = null
/** 每帧改写的网格（两侧声带 + 两侧杓状软骨）：几何体、位置属性、位置数组按 side 顺序成对 */
interface DynamicMeshRecord {
  geometry: BufferGeometry
  positionAttr: BufferAttribute
  positions: Float32Array
}
const foldMeshes: DynamicMeshRecord[] = []
const arytenoidMeshes: DynamicMeshRecord[] = []
let jetMesh: Mesh | null = null
let jetMaterial: MeshBasicMaterial | null = null
const disposables: Array<{ dispose(): void }> = []

function fitCanvas() {
  if (!container.value || !renderer || !camera) return
  const { clientWidth: width, clientHeight: height } = container.value
  if (width === 0 || height === 0) return
  renderer.setSize(width, height, false)
  camera.aspect = width / height
  camera.updateProjectionMatrix()
}

/** 建立顶点每帧改写的网格：包围体不随帧更新，需关闭视锥剔除 */
function createDynamicMesh(
  THREE: typeof import('three'),
  data: FoldMeshData | ArytenoidMeshData,
  material: Material,
  fillRest: (positions: Float32Array) => void,
): DynamicMeshRecord {
  const geometry = new THREE.BufferGeometry()
  geometry.setIndex(new THREE.BufferAttribute(data.indices, 1))
  const positions = new Float32Array(data.vertexCount * 3)
  fillRest(positions)
  const positionAttr = new THREE.BufferAttribute(positions, 3)
  positionAttr.setUsage(THREE.DynamicDrawUsage)
  geometry.setAttribute('position', positionAttr)
  geometry.computeVertexNormals()
  const mesh = new THREE.Mesh(geometry, material)
  mesh.frustumCulled = false
  scene!.add(mesh)
  disposables.push(geometry)
  return { geometry, positionAttr, positions }
}

onMounted(async () => {
  if (!container.value) return
  try {
    const [three, orbitModule] = await Promise.all([
      import('three'),
      import('three/addons/controls/OrbitControls.js'),
    ])
    if (disposed || !container.value) return

    try {
      renderer = new three.WebGLRenderer({ antialias: true, alpha: true })
    } catch {
      status.value = 'error'
      errorMessage.value = '当前浏览器不支持 WebGL，无法显示声带三维视图'
      return
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    const { clientWidth: width, clientHeight: height } = container.value
    renderer.setSize(Math.max(width, 1), Math.max(height, 1))
    container.value.appendChild(renderer.domElement)

    scene = new three.Scene()
    const hemisphere = new three.HemisphereLight(0xffffff, 0x8d8074, 2.2)
    const key = new three.DirectionalLight(0xffffff, 1.8)
    key.position.set(1.5, 3, 2)
    scene.add(hemisphere, key)

    // 喉镜俯视机位：自前上方俯视声门
    camera = new three.PerspectiveCamera(40, Math.max(width / Math.max(height, 1), 1), 0.01, 100)
    camera.position.set(0, 2.5, 1.15)

    controls = new orbitModule.OrbitControls(camera, renderer.domElement)
    controls.enableDamping = true
    controls.enablePan = false
    controls.minDistance = 1.4
    controls.maxDistance = 6

    // 双侧声带（先右后左）与双侧杓状软骨
    foldMeshData = buildFoldMesh()
    arytenoidData = buildArytenoidMesh()
    const foldMaterial = new three.MeshStandardMaterial({
      color: 0xc96a72,
      roughness: 0.55,
      metalness: 0,
      side: three.DoubleSide,
    })
    const arytenoidMaterial = new three.MeshStandardMaterial({
      color: 0xd8d2c4,
      roughness: 0.65,
      metalness: 0,
      side: three.DoubleSide,
    })
    disposables.push(foldMaterial, arytenoidMaterial)
    for (const side of [1, -1] as const) {
      foldMeshes.push(
        createDynamicMesh(three, foldMeshData, foldMaterial, (positions) =>
          updateFoldPositions(positions, foldMeshData!, side, { closure: 0, amplitude: 0, phase: 0 }),
        ),
      )
      arytenoidMeshes.push(
        createDynamicMesh(three, arytenoidData, arytenoidMaterial, (positions) =>
          updateArytenoidPositions(positions, arytenoidData!, side, 0),
        ),
      )
    }

    // 甲状软骨前缘参考线（静态）
    const arcGeometry = new three.BufferGeometry()
    arcGeometry.setAttribute('position', new three.BufferAttribute(buildThyroidArcPositions(), 3))
    const arcMaterial = new three.LineBasicMaterial({ color: 0x8a6f5f, transparent: true, opacity: 0.55 })
    scene.add(new three.LineSegments(arcGeometry, arcMaterial))
    disposables.push(arcGeometry, arcMaterial)

    // 声门气流：半透明圆柱，随声门开度缩放、随振动相位脉动
    const jetGeometry = new three.CylinderGeometry(0.5, 0.5, FOLD_LENGTH * 0.75, 16, 1, true)
    jetMaterial = new three.MeshBasicMaterial({
      color: 0x8fd0cb,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      side: three.DoubleSide,
    })
    jetMesh = new three.Mesh(jetGeometry, jetMaterial)
    jetMesh.rotation.x = Math.PI / 2
    jetMesh.frustumCulled = false
    scene.add(jetMesh)
    disposables.push(jetGeometry, jetMaterial)

    clock = new three.Clock()
    resizeObserver = new ResizeObserver(fitCanvas)
    resizeObserver.observe(container.value)
    status.value = 'ready'
    animate()

    // 自动模式且播放已在进行（视图晚于播放挂载）时立即挂接分析
    if (player.playing && !externalDrive.value) void attachToPlayerAudio()
  } catch {
    if (!disposed) {
      status.value = 'error'
      errorMessage.value = '三维引擎加载失败，请检查网络后重试'
    }
  }
})

/** 推进驱动状态并重写顶点缓冲、气流形态与读数 */
function updateDrive(dt: number): void {
  if (externalDrive.value) {
    const f0 = props.f0Hz ?? null
    if (f0 !== null) {
      targetVoiced = props.voiced ?? true
      if (targetVoiced) targetF0 = f0
    } else {
      targetVoiced = false
    }
  } else {
    detectFromPlayer()
  }

  const moving = reducedMotion.value !== 'reduce'
  const voicedTarget = moving && targetVoiced
  const amplitudeTarget = voicedTarget ? amplitudeScale(targetF0 || (F0_MIN_HZ + F0_MAX_HZ) / 2) : 0
  drive.closure += ((voicedTarget ? 1 : 0) - drive.closure) * Math.min(1, dt * 6)
  drive.amplitude += (amplitudeTarget - drive.amplitude) * Math.min(1, dt * 10)
  if (targetVoiced && targetF0 > 0) {
    drive.f0 = drive.f0 === 0 ? targetF0 : drive.f0 + (targetF0 - drive.f0) * Math.min(1, dt * 12)
  }
  const vibrationHz = visualVibrationHz(drive.f0 > 0 ? drive.f0 : (F0_MIN_HZ + F0_MAX_HZ) / 2)
  drive.phase = (drive.phase + dt * Math.PI * 2 * vibrationHz) % (Math.PI * 2)

  for (let i = 0; i < 2; i += 1) {
    const side = i === 0 ? 1 : -1
    const fold = foldMeshes[i]
    if (fold && foldMeshData) {
      updateFoldPositions(fold.positions, foldMeshData, side, drive)
      fold.positionAttr.needsUpdate = true
      fold.geometry.computeVertexNormals()
    }
    const arytenoid = arytenoidMeshes[i]
    if (arytenoid && arytenoidData) {
      updateArytenoidPositions(arytenoid.positions, arytenoidData, side, drive.closure)
      arytenoid.positionAttr.needsUpdate = true
      arytenoid.geometry.computeVertexNormals()
    }
  }

  // 声门气流：半径 0.5 的圆柱按声门开度缩放，透明度随振动相位脉动
  if (jetMesh && jetMaterial) {
    const gapHalf = REST_HALF_GAP + (VOICED_HALF_GAP - REST_HALF_GAP) * drive.closure
    const scale = Math.min(Math.max(gapHalf / 0.5, 0.06), 1.2)
    jetMesh.scale.set(scale, scale, 1)
    jetMaterial.opacity = 0.28 * drive.amplitude * (0.55 + 0.45 * Math.sin(drive.phase))
  }

  // 读数：只在展示值变化时写响应式引用，避免逐帧触发重渲染
  const roundedF0 = targetVoiced && drive.f0 > 0 ? Math.round(drive.f0) : null
  if (roundedF0 !== readoutF0.value) readoutF0.value = roundedF0
  if (voicedTarget !== readoutVoiced.value) readoutVoiced.value = voicedTarget
  const slowFactor = voicedTarget && drive.f0 > 0 ? Math.round(drive.f0 / vibrationHz) : null
  if (slowFactor !== readoutSlowFactor.value) readoutSlowFactor.value = slowFactor
}

function animate() {
  rafHandle = requestAnimationFrame(animate)
  const dt = clock ? Math.min(clock.getDelta(), 0.08) : 0
  updateDrive(dt)
  controls?.update()
  if (renderer && scene && camera) renderer.render(scene, camera)
}

onBeforeUnmount(() => {
  disposed = true
  cancelAnimationFrame(rafHandle)
  resizeObserver?.disconnect()
  resizeObserver = null
  controls?.dispose()
  controls = null
  analyser?.disconnect()
  analyser = null
  detector = null
  disposables.forEach((item) => item.dispose())
  disposables.length = 0
  foldMeshes.length = 0
  arytenoidMeshes.length = 0
  jetMesh = null
  jetMaterial = null
  foldMeshData = null
  arytenoidData = null
  scene = null
  if (renderer) {
    renderer.dispose()
    renderer.domElement.remove()
    renderer = null
  }
})
</script>

<template>
  <figure class="vocal-folds-view" :aria-label="label ?? '声带振动三维示意'">
    <div ref="container" class="folds-canvas" role="img" :aria-label="label ?? '声带振动三维示意（喉镜俯视）'"></div>
    <figcaption class="folds-caption">
      <span v-if="status === 'loading'">声带视图加载中…</span>
      <span v-else-if="status === 'error'" class="error">{{ errorMessage }}</span>
      <template v-else>
        <span class="state" :class="{ active: readoutVoiced }">{{ readoutVoiced ? '发声中' : '静息 · 呼吸位' }}</span>
        <span>基频 <strong>{{ readoutF0 === null ? '—' : `${readoutF0} Hz` }}</strong></span>
        <span v-if="readoutVoiced && readoutSlowFactor !== null">慢动作 ×{{ readoutSlowFactor }}</span>
        <span v-if="reducedMotion === 'reduce'">已按系统偏好暂停振动动画</span>
        <span class="hint">拖拽旋转 · 滚轮缩放</span>
      </template>
    </figcaption>
  </figure>
</template>

<style scoped lang="sass">
.vocal-folds-view
  width: 100%
  max-width: 420px
  margin: 0 auto

.folds-canvas
  position: relative
  width: 100%
  height: 280px
  background: var(--vs-card)
  border: 1px solid var(--vs-line2)
  border-radius: 12px
  overflow: hidden
  canvas
    display: block

.folds-caption
  font-size: 13px
  color: var(--vs-mute)
  margin-top: 6px
  text-align: center
  display: flex
  justify-content: center
  align-items: center
  gap: 10px
  flex-wrap: wrap
  strong
    color: var(--vs-ink2)
    font-weight: 600
  .state
    color: var(--vs-mute)
    &.active
      color: var(--vs-coffee)
      font-weight: 600
  .error
    color: var(--vs-brand-d)
</style>
