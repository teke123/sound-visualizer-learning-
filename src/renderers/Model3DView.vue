<script setup lang="ts">
/**
 * Model3DView：三维构形渲染器（FR-603 / FD-07）。
 * three.js 仅在本组件挂载时动态 import（按需代码分割，不拖慢首屏），
 * 经 GLTFLoader 加载 model3dMediaId 对应的 glTF/GLB 模型；
 * 模型自带动画轨道（如 ma 发音动作的形态/变换动画）时经 AnimationMixer 循环播放，
 * 全部轨道同 mixer 并播；遵循 prefers-reduced-motion（不自动播放、不自动旋转）。
 * 支持拖拽旋转 / 滚轮缩放。
 * 展示增强：视角预设（正视 / 侧视 / 斜视）、皮肤不透明度（透视内部器官）、
 * 半剖裁剪平面（renderer.localClippingEnabled + THREE.Plane，剖视声道内部）；
 * 透明皮肤与半剖时材质改双面渲染以显露内壁。
 * 纯展示：不调 api、不读 store，模型地址由 props.src 提供。
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { QBtn, QSlider } from 'quasar'
import { usePreferredReducedMotion } from '@vueuse/core'
import type { AnimationMixer, Clock, Material, Mesh, Object3D, PerspectiveCamera, Plane, Scene, Side, WebGLRenderer } from 'three'
import type { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import type { OrbitControls } from 'three/addons/controls/OrbitControls.js'

/** 视角预设：相机机位（模型已归一化到原点附近 1.7 单位见方） */
type ViewPresetKey = 'front' | 'side' | 'quarter'

const VIEW_PRESETS: Array<{ key: ViewPresetKey; label: string; position: [number, number, number] }> = [
  { key: 'front', label: '正视', position: [0, 0.55, 3.1] },
  { key: 'side', label: '侧视', position: [3.1, 0.55, 0] },
  { key: 'quarter', label: '斜视', position: [2.3, 1.5, 2.3] },
]

const props = defineProps<{
  /** glTF/GLB 模型地址（model3dMediaId 经 mediaResolver 解析） */
  src: string
  /** 无障碍说明（缺省用默认文案） */
  label?: string
}>()

const reducedMotion = usePreferredReducedMotion()
const status = ref<'loading' | 'ready' | 'error'>('loading')
const errorMessage = ref('')
const hasAnimation = ref(false)
const animationPlaying = ref(true)
const container = ref<HTMLDivElement | null>(null)
/** 展示增强状态：皮肤不透明度（1 = 不透明）、半剖开关、当前视角预设（手动拖拽后清空高亮） */
const skinOpacity = ref(1)
const sectioned = ref(false)
const activePreset = ref<ViewPresetKey | null>('front')

// three 资源句柄：挂载并懒加载完成后填充，卸载时全部释放
let threeModule: typeof import('three') | null = null
let renderer: WebGLRenderer | null = null
let scene: Scene | null = null
let camera: PerspectiveCamera | null = null
let controls: OrbitControls | null = null
let loader: GLTFLoader | null = null
let model: Object3D | null = null
let mixer: AnimationMixer | null = null
let clock: Clock | null = null
let resizeObserver: ResizeObserver | null = null
let rafHandle = 0
let disposed = false
/** 半剖裁剪平面：世界坐标固定（剖去 +z 朝向默认相机的一半，露出内部截面） */
let sectionPlane: Plane | null = null
/** 模型材质快照：透明/半剖切换时改写，关闭时按快照还原 */
interface MaterialSnapshot {
  material: Material
  baseTransparent: boolean
  baseOpacity: number
  baseDepthWrite: boolean
  baseSide: Side
}
let materialSnapshots: MaterialSnapshot[] = []

onMounted(async () => {
  if (!container.value) return
  try {
    const [three, gltfModule, orbitModule] = await Promise.all([
      import('three'),
      import('three/addons/loaders/GLTFLoader.js'),
      import('three/addons/controls/OrbitControls.js'),
    ])
    if (disposed || !container.value) return
    threeModule = three

    try {
      renderer = new three.WebGLRenderer({ antialias: true, alpha: true })
    } catch {
      status.value = 'error'
      errorMessage.value = '当前浏览器不支持 WebGL，无法显示三维模型'
      return
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.localClippingEnabled = true
    sectionPlane = new three.Plane(new three.Vector3(0, 0, -1), 0)
    const { clientWidth: width, clientHeight: height } = container.value
    renderer.setSize(Math.max(width, 1), Math.max(height, 1))
    container.value.appendChild(renderer.domElement)

    scene = new three.Scene()
    const hemisphere = new three.HemisphereLight(0xffffff, 0xb0bec5, 2.4)
    const key = new three.DirectionalLight(0xffffff, 2.2)
    key.position.set(2.5, 3, 4)
    scene.add(hemisphere, key)

    camera = new three.PerspectiveCamera(40, Math.max(width / Math.max(height, 1), 1), 0.01, 100)
    camera.position.set(0, 0.55, 3.1)

    controls = new orbitModule.OrbitControls(camera, renderer.domElement)
    controls.enableDamping = true
    controls.enablePan = false
    controls.minDistance = 1.4
    controls.maxDistance = 6
    controls.autoRotate = !reducedMotion.value
    controls.autoRotateSpeed = 1.2
    // 学习者上手拖拽后停掉自动旋转、清掉视角预设高亮，避免抢镜头
    controls.addEventListener('start', () => {
      if (controls) controls.autoRotate = false
      activePreset.value = null
    })

    loader = new gltfModule.GLTFLoader()
    clock = new three.Clock()
    loadModel()

    resizeObserver = new ResizeObserver(fitCanvas)
    resizeObserver.observe(container.value)
    animate()
  } catch {
    if (!disposed) {
      status.value = 'error'
      errorMessage.value = '三维引擎加载失败，请检查网络后重试'
    }
  }
})

function fitCanvas() {
  if (!container.value || !renderer || !camera) return
  const { clientWidth: width, clientHeight: height } = container.value
  if (width === 0 || height === 0) return
  renderer.setSize(width, height, false)
  camera.aspect = width / height
  camera.updateProjectionMatrix()
}

/** 切换到视角预设机位（正视为初始机位） */
function applyViewPreset(key: ViewPresetKey) {
  const preset = VIEW_PRESETS.find((item) => item.key === key)
  if (!preset || !camera || !controls) return
  camera.position.set(...preset.position)
  controls.target.set(0, 0, 0)
  controls.update()
  activePreset.value = key
}

/** 收集模型全部去重后的材质并记录原始状态（透明皮肤/半剖还原的依据） */
function collectMaterialSnapshots(root: Object3D) {
  materialSnapshots = []
  const seen = new Set<Material>()
  root.traverse((obj) => {
    const mesh = obj as Mesh
    const materials = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : []
    for (const material of materials) {
      if (seen.has(material)) continue
      seen.add(material)
      materialSnapshots.push({
        material,
        baseTransparent: material.transparent,
        baseOpacity: material.opacity,
        baseDepthWrite: material.depthWrite,
        baseSide: material.side,
      })
    }
  })
}

/**
 * 应用展示增强状态：皮肤不透明度 < 1 时透明化（关闭深度写入避免透明排序穿帮）、
 * 半剖时挂裁剪平面；两种状态都改双面渲染以显露组织内壁；关闭时按快照还原。
 */
function applyDisplayState() {
  const THREE = threeModule
  if (!THREE) return
  const seeThrough = skinOpacity.value < 1
  for (const snapshot of materialSnapshots) {
    const { material } = snapshot
    if (seeThrough) {
      material.transparent = true
      material.opacity = skinOpacity.value
      material.depthWrite = false
    } else {
      material.transparent = snapshot.baseTransparent
      material.opacity = snapshot.baseOpacity
      material.depthWrite = snapshot.baseDepthWrite
    }
    material.side = seeThrough || sectioned.value ? THREE.DoubleSide : snapshot.baseSide
    material.clippingPlanes = sectioned.value && sectionPlane ? [sectionPlane] : null
    material.clipShadows = sectioned.value
    material.needsUpdate = true
  }
}

function animate() {
  rafHandle = requestAnimationFrame(animate)
  controls?.update()
  if (animationPlaying.value && mixer && clock) mixer.update(clock.getDelta())
  if (renderer && scene && camera) renderer.render(scene, camera)
}

function loadModel() {
  if (!threeModule || !scene || !loader) return
  const THREE = threeModule
  status.value = 'loading'
  loader.load(
    props.src,
    (gltf) => {
      if (disposed || !scene) return
      disposeModel()
      const next = gltf.scene
      // 归一化取景：模型来源多样，统一居中缩放到相机可视范围
      const box = new THREE.Box3().setFromObject(next)
      const size = box.getSize(new THREE.Vector3())
      const center = box.getCenter(new THREE.Vector3())
      const maxDim = Math.max(size.x, size.y, size.z) || 1
      const scale = 1.7 / maxDim
      next.scale.setScalar(scale)
      next.position.set(-center.x * scale, -center.y * scale, -center.z * scale)
      scene.add(next)
      model = next
      collectMaterialSnapshots(next)
      applyDisplayState()
      // Blender 多对象导出会拆成多条轨道：全部挂到同一 mixer 并播即可同步演出
      if (gltf.animations.length > 0) {
        mixer = new THREE.AnimationMixer(next)
        for (const clip of gltf.animations) mixer.clipAction(clip).play()
        hasAnimation.value = true
        animationPlaying.value = !reducedMotion.value
      } else {
        mixer = null
        hasAnimation.value = false
      }
      status.value = 'ready'
    },
    undefined,
    () => {
      if (!disposed) {
        status.value = 'error'
        errorMessage.value = '三维模型加载失败，请稍后重试'
      }
    },
  )
}

function disposeModel() {
  mixer?.stopAllAction()
  mixer = null
  hasAnimation.value = false
  materialSnapshots = []
  if (!model) return
  model.traverse((obj) => {
    const mesh = obj as Mesh
    mesh.geometry?.dispose()
    const material = mesh.material
    if (Array.isArray(material)) material.forEach((item) => item.dispose())
    else material?.dispose()
  })
  model.removeFromParent()
  model = null
}

watch(
  () => props.src,
  () => loadModel(),
)
watch(reducedMotion, (value) => {
  if (controls) controls.autoRotate = !value
})
watch([skinOpacity, sectioned], () => applyDisplayState())

onBeforeUnmount(() => {
  disposed = true
  cancelAnimationFrame(rafHandle)
  resizeObserver?.disconnect()
  resizeObserver = null
  controls?.dispose()
  controls = null
  disposeModel()
  materialSnapshots = []
  sectionPlane = null
  scene = null
  if (renderer) {
    renderer.dispose()
    renderer.domElement.remove()
    renderer = null
  }
})
</script>

<template>
  <figure class="model3d-view">
    <div ref="container" class="model3d-canvas" role="img" :aria-label="label ?? '三维构形模型'"></div>
    <!-- 展示增强工具栏：视角预设 / 半剖 / 皮肤透明度 -->
    <div v-if="status === 'ready'" class="model3d-toolbar">
      <div class="preset-group" role="group" aria-label="视角预设">
        <QBtn
          v-for="preset in VIEW_PRESETS"
          :key="preset.key"
          dense
          no-caps
          size="12px"
          class="toolbar-btn"
          :outline="activePreset !== preset.key"
          :unelevated="activePreset === preset.key"
          color="primary"
          :text-color="activePreset === preset.key ? 'white' : 'primary'"
          :aria-pressed="activePreset === preset.key"
          @click="applyViewPreset(preset.key)"
        >
          {{ preset.label }}
        </QBtn>
      </div>
      <QBtn
        dense
        no-caps
        size="12px"
        class="toolbar-btn"
        :outline="!sectioned"
        :unelevated="sectioned"
        color="primary"
        :text-color="sectioned ? 'white' : 'primary'"
        :aria-pressed="sectioned"
        :aria-label="sectioned ? '关闭半剖视图' : '开启半剖视图'"
        @click="sectioned = !sectioned"
      >
        半剖
      </QBtn>
      <label class="skin-control">
        <span class="skin-label">皮肤</span>
        <QSlider
          v-model.number="skinOpacity"
          :min="0.15"
          :max="1"
          :step="0.05"
          dense
          snap
          label
          :label-value="`${Math.round(skinOpacity * 100)}%`"
          class="skin-slider"
          aria-label="皮肤不透明度"
        />
      </label>
    </div>
    <figcaption class="model3d-caption">
      <span v-if="status === 'loading'">三维模型加载中…</span>
      <span v-else-if="status === 'error'" class="error">{{ errorMessage }}</span>
      <template v-else>
        <QBtn
          v-if="hasAnimation"
          outline
          no-caps
          dense
          color="primary"
          text-color="primary"
          size="12px"
          class="anim-toggle"
          :icon="animationPlaying ? 'pause' : 'play_arrow'"
          :aria-label="animationPlaying ? '暂停发音动画' : '播放发音动画'"
          @click="animationPlaying = !animationPlaying"
        >
          {{ animationPlaying ? '暂停动画' : '播放动画' }}
        </QBtn>
        <span>拖拽旋转 · 滚轮缩放</span>
      </template>
    </figcaption>
  </figure>
</template>

<style scoped lang="sass">
.model3d-view
  width: 100%
  max-width: 420px

.model3d-canvas
  position: relative
  width: 100%
  height: 300px
  background: var(--vs-card)
  border: 1px solid var(--vs-line2)
  border-radius: 12px
  overflow: hidden
  canvas
    display: block

.model3d-caption
  font-size: 13px
  color: var(--vs-mute)
  margin-top: 6px
  text-align: center
  display: flex
  justify-content: center
  align-items: center
  gap: 10px
  flex-wrap: wrap
  .error
    color: var(--vs-brand-d)

.model3d-toolbar
  margin-top: 8px
  display: flex
  justify-content: center
  align-items: center
  gap: 12px
  flex-wrap: wrap

.preset-group
  display: flex
  gap: 6px

.toolbar-btn
  min-height: 26px

.skin-control
  display: flex
  align-items: center
  gap: 6px
  font-size: 12px
  color: var(--vs-mute)

.skin-slider
  width: 96px

.anim-toggle
  min-height: 28px
</style>
