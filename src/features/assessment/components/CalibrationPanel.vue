<script setup lang="ts">
/**
 * CalibrationPanel：个人标定对话框（FR-1006 / D-20，可跳过）。
 * 录音区引导标定与 P11 主动重新标定共用；
 * 流程（个人标定流程改造方案）：创建/恢复会话 → 四个元音各 2 条第一声稳音
 * （必要时人工决断）→ 一段音域短文 → 最终计算 → 展示音域与元音空间结果。
 * 元音任务附实时对准小图（已采纳条目点 / 中位数叉丝 / 阈值参照框 / 实时读数）
 * 与 F1–F4 读数条；待决断卡展示本次录音与中位数的比对数值，三按钮决断；
 * 刷新后从服务端恢复会话进度。
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { QBtn, QCard, QCardSection, QDialog } from 'quasar'
import { ApiError } from '@/api'
import {
  CONSISTENCY_F1_REL,
  CONSISTENCY_F2_REL,
  CONSISTENCY_THRESHOLD_TEXT,
  useCalibration,
} from '@/features/calibration'
import { VOWEL_CLARITY_GATE } from '@/utils/formantEstimator'
import { errorCopy } from '@/copy/usePageCopy'
import { usePlayerStore } from '@/stores/player'

const props = defineProps<{
  open: boolean
  /** 标定成功回调（检测流程自动重提交 / P11 刷新状态） */
}>()

const emit = defineEmits<{
  (e: 'done'): void
  (e: 'cancel'): void
  /** 直接关闭（× / 去登录）：不进入后续录音流程 */
  (e: 'dismiss'): void
}>()

const router = useRouter()
const calibration = useCalibration()
const player = usePlayerStore()
const wasOpen = ref(false)

/** 未登录导致的失败：改指引导登录，而非原地重试 */
const authFailed = computed(() => {
  const err = calibration.error.value
  return err instanceof ApiError && (err.code === 'AUTH_REQUIRED' || err.status === 401)
})

function gotoLogin() {
  // 带上当前路径，登录成功后回到原关卡（否则落到 /account，标定上下文丢失）
  const redirect = router.currentRoute.value.fullPath
  emit('dismiss')
  void router.push({ path: '/account/login', query: { redirect } })
}

onMounted(() => {
  if (props.open) void calibration.openSession()
})

watch(
  () => props.open,
  (open) => {
    if (open && !wasOpen.value) void calibration.openSession()
    if (!open) calibration.reset()
    wasOpen.value = open
  },
)

// 录音结束（手动停止或上限自动停止）只能从 recorder 状态感知：
// 监听 phase 本身永远不会触发（phase 正是要靠这里推进）
watch(
  () => calibration.recorder.status,
  (status) => {
    if (status === 'recorded') calibration.onStop()
  },
)

const task = computed(() => calibration.currentTask.value)
const session = computed(() => calibration.session.value)
const pendingTake = computed(() => calibration.pendingTake.value)
const live = computed(() => calibration.live.value)

/** 当前元音任务的任务配置与进度（展示文字、拼音、已采纳条目与中位数） */
const vowelTask = computed(() => {
  if (task.value?.kind !== 'vowel') return null
  return session.value?.vowels.find((v) => v.key === task.value?.vowel) ?? null
})

const isPitch = computed(() => task.value?.kind === 'pitch')
/** 录音上限秒数展示：元音 4 秒自动截断、短文 40 秒 */
const maxSecText = computed(() => (isPitch.value ? 40 : 4))

/** 相对差（占较大值比例）：实时点是否落在阈值参照框内的判定 */
function relativeDiff(a: number, b: number): number {
  return Math.abs(a - b) / Math.max(Math.abs(a), Math.abs(b), 1e-9)
}

/* ------------------------------ 实时对准小图 ------------------------------ */

const MAP_W = 220
const MAP_H = 170
/** 视野半径（相对已采纳中位数的比例，另有 Hz 下限防小值过度放大） */
const MAP_REL_HALF = 0.45
const MAP_MIN_HALF_F1 = 150
const MAP_MIN_HALF_F2 = 250

/**
 * 当前元音的对准小图数据（移植原型 CalibratePage 的 mapData）：已采纳各条点、
 * 跨条中位数叉丝、阈值参照框与实时读数点。Hz 空间朝向（横轴 F2 反向：
 * 左前→右后；纵轴 F1 反向：上闭→下开）；视野固定以已采纳中位数为中心（不随
 * 实时读数抖动），实时点超出视野时夹在边缘。参照框按中位数 ±阈值画（阈值
 * 分母是「较大值」，框是近似参照，不作判定依据）。第 1 条尚无中位数时不渲染。
 */
const mapData = computed(() => {
  const entry = vowelTask.value
  if (!entry || entry.f1Median == null || entry.f2Median == null) return null
  const medF1 = entry.f1Median
  const medF2 = entry.f2Median
  const halfF1 = Math.max(medF1 * MAP_REL_HALF, MAP_MIN_HALF_F1)
  const halfF2 = Math.max(medF2 * MAP_REL_HALF, MAP_MIN_HALF_F2)
  const toX = (f2: number) => ((medF2 + halfF2 - f2) / (2 * halfF2)) * MAP_W
  const toY = (f1: number) => ((medF1 + halfF1 - f1) / (2 * halfF1)) * MAP_H
  const clampX = (x: number) => Math.min(MAP_W, Math.max(0, x))
  const clampY = (y: number) => Math.min(MAP_H, Math.max(0, y))
  const current = live.value
  const liveOk = current !== null
    && relativeDiff(current.f1, medF1) <= CONSISTENCY_F1_REL
    && relativeDiff(current.f2, medF2) <= CONSISTENCY_F2_REL
  return {
    adopted: entry.takes.map((t) => ({ x: clampX(toX(t.f2)), y: clampY(toY(t.f1)) })),
    median: { x: toX(medF2), y: toY(medF1) },
    passBox: {
      x: toX(medF2 * (1 + CONSISTENCY_F2_REL)),
      y: toY(medF1 * (1 + CONSISTENCY_F1_REL)),
      w: toX(medF2 * (1 - CONSISTENCY_F2_REL)) - toX(medF2 * (1 + CONSISTENCY_F2_REL)),
      h: toY(medF1 * (1 + CONSISTENCY_F1_REL)) - toY(medF1 * (1 - CONSISTENCY_F1_REL)),
    },
    live: current ? { x: clampX(toX(current.f2)), y: clampY(toY(current.f1)), ok: liveOk } : null,
  }
})

/** 待决断条目的本次录音测量（决断卡的数值来源） */
const pendingMeasurement = computed(() => {
  const pending = pendingTake.value
  if (!pending) return null
  const m = pending.take.measurements
  return {
    f1: Number(m.f1 ?? 0),
    f2: Number(m.f2 ?? 0),
    f3: Number(m.f3 ?? 0),
    f4: Number(m.f4 ?? 0),
    stability: Number(m.stability ?? 0),
  }
})

/** 待决断元音的展示名 */
const pendingDisplay = computed(() => {
  const pending = pendingTake.value
  if (!pending) return ''
  return session.value?.vowels.find((v) => v.key === pending.vowel)?.displayText ?? pending.vowel
})

/** 计算失败（会话仍在、可重试） */
const calcFailed = computed(() =>
  calibration.phase.value === 'computing' && session.value?.calcState === 'failed')

/** 全部任务完成（计算成功）才关闭对话框；单条提交成功只更新进度 */
async function submit() {
  const ok = await calibration.submit()
  if (ok && calibration.phase.value === 'success') emit('done')
}

async function decide(action: 'adopt' | 'reject' | 'discard_vowel') {
  const ok = await calibration.decide(action)
  if (ok && calibration.phase.value === 'success') emit('done')
}

async function retryCompletion() {
  const ok = await calibration.requestCompletion()
  if (ok) emit('done')
}
</script>

<template>
  <QDialog
    :model-value="open"
    :persistent="true"
    @update:model-value="(value: boolean) => !value && emit('cancel')"
  >
    <QCard
      flat
      bordered
      class="calibration-panel"
      style="width: min(560px, 94vw)"
      role="dialog"
      aria-label="个人标定"
    >
      <QCardSection class="cal-content">
        <header class="cal-head">
          <div class="cal-head-text">
            <h2>个人标定</h2>
            <p>四个元音各录两条第一声稳音，再读一段短文：用于按本人音域与元音空间归一化</p>
          </div>
          <QBtn flat round dense class="cal-close" icon="close" aria-label="关闭" @click="emit('dismiss')" />
        </header>

        <!-- 进度：四个元音 + 短文 -->
        <div v-if="session" class="cal-progress" aria-label="标定进度">
          <span
            v-for="v in session.vowels"
            :key="v.key"
            class="cal-chip"
            :class="{ done: v.done, current: task?.kind === 'vowel' && task?.vowel === v.key }"
          >{{ v.displayText }} {{ v.done ? '✓' : `${v.acceptedTakes}/${v.targetTakes}` }}</span>
          <span
            class="cal-chip"
            :class="{ done: session.passageAccepted, current: task?.kind === 'pitch' }"
          >短文{{ session.passageAccepted ? ' ✓' : '' }}</span>
        </div>

        <!-- 提交成功的可见反馈 -->
        <p v-if="calibration.notice.value" class="cal-notice">{{ calibration.notice.value }}</p>

        <!-- 读取会话 -->
        <p v-if="calibration.phase.value === 'loading'" class="cal-loading">正在准备标定…</p>

        <!-- 蓝牙耳机警告：HFP 窄带会丢失高频，标定与正式录音同样受影响 -->
        <p v-if="calibration.recorder.inputBluetooth" class="cal-bluetooth-warn">
          当前检测到蓝牙耳机麦克风（{{ calibration.recorder.inputLabel }}）：录音会切换到窄带通话模式、丢失高频信息，请改用手机自带麦克风或外接麦克风。
        </p>

        <!-- retry_take：当前这条录音未通过质检，重录本条 -->
        <div v-if="calibration.failAdvice.value" class="cal-fail">
          <p class="cal-fail-title">这条录音没有通过检查</p>
          <p>{{ calibration.failAdvice.value }}</p>
          <QBtn outline no-caps color="blue-grey-4" text-color="blue-grey-9" class="cal-btn" label="再试一次" @click="calibration.startRecording()" />
        </div>

        <!-- 当前任务 -->
        <template v-if="calibration.phase.value !== 'success' && task">
          <div class="cal-text">
            <template v-if="isPitch">
              <h3>请朗读下面这段短文</h3>
              <p class="cal-passage">{{ session?.passageText }}</p>
              <p class="cal-note">按页面文字用平常的音高连续朗读，不用刻意高或低。</p>
            </template>
            <template v-else>
              <h3>当前任务：发「{{ vowelTask?.displayText }}」（{{ vowelTask?.pinyin }} {{ vowelTask?.ipa }}）</h3>
              <p class="cal-note">
                发音指导：读第一声（高而平），拉长到约 3–4 秒，最长录 4 秒自动停止；条与条之间停顿约 1 秒。
                <template v-if="(task?.ordinal ?? 1) === 1">本条为基准条：直接采纳，后续条目与它比对。</template>
                <template v-else>本条与已采纳条目的中位数比对（阈值 {{ CONSISTENCY_THRESHOLD_TEXT }}），未过阈值时可人工决断。</template>
              </p>

              <!-- 实时对准小图（已有已采纳条目时显示） -->
              <div v-if="mapData" class="cal-map">
                <svg
                  width="220"
                  height="170"
                  viewBox="0 0 220 170"
                  class="cal-map-svg"
                  role="img"
                  aria-label="实时对准小图"
                >
                  <rect class="pass-box" :x="mapData.passBox.x" :y="mapData.passBox.y" :width="mapData.passBox.w" :height="mapData.passBox.h" />
                  <circle v-for="(p, idx) in mapData.adopted" :key="idx" class="adopted-dot" :cx="p.x" :cy="p.y" r="3" />
                  <g class="median-mark">
                    <line :x1="mapData.median.x - 6" :x2="mapData.median.x + 6" :y1="mapData.median.y" :y2="mapData.median.y" />
                    <line :x1="mapData.median.x" :x2="mapData.median.x" :y1="mapData.median.y - 6" :y2="mapData.median.y + 6" />
                  </g>
                  <circle
                    v-if="mapData.live"
                    class="live-dot"
                    :class="{ 'is-off': !mapData.live.ok }"
                    :cx="mapData.live.x"
                    :cy="mapData.live.y"
                    r="5"
                  />
                  <text class="axis-label" :x="4" :y="12">← 前</text>
                  <text class="axis-label" :x="216" :y="12" text-anchor="end">后 →</text>
                  <text class="axis-label" :x="4" :y="18">闭 ↑</text>
                  <text class="axis-label" :x="4" :y="166">↓ 开</text>
                </svg>
                <p class="cal-map-caption">
                  叉丝 = 已采纳中位数，小圆点 = 已采纳各条，大圆点 = 当前读数（进入虚线框 ≈ 与中位数差异在阈值内）。
                  横轴 F2（左前→右后）· 纵轴 F1（上闭→下开）。
                </p>
              </div>

              <!-- F1–F4 读数条 + 清晰度 + 电平 -->
              <div v-if="live" class="cal-live">
                <span>F1 {{ Math.round(live.f1) }} Hz</span>
                <span>F2 {{ Math.round(live.f2) }} Hz</span>
                <span>F3 {{ live.f3 === null ? '—' : Math.round(live.f3) }} Hz</span>
                <span>F4 {{ live.f4 === null ? '—' : Math.round(live.f4) }} Hz</span>
                <span>清晰度 {{ Math.round(live.clarity * 100) }}%</span>
                <span :class="{ 'is-quiet': live.rmsDb < -45 }">
                  电平 {{ live.rmsDb.toFixed(0) }} dBFS{{ live.rmsDb < -45 ? '（偏弱，靠近麦克风或加大音量）' : '' }}
                </span>
              </div>
            </template>
          </div>

          <p v-if="pendingTake && !isPitch" class="cal-pending-hint">
            有一条录音等待决断（见下方卡片）：决断后才能继续录音。
          </p>

          <div v-if="calibration.phase.value === 'intro'" class="cal-actions">
            <QBtn
              unelevated
              no-caps
              color="primary"
              class="cal-btn primary"
              :label="isPitch ? '● 开始朗读录音' : `● 开始第 ${task?.ordinal ?? 1} 条`"
              :disable="Boolean(pendingTake)"
              @click="calibration.startRecording()"
            />
          </div>

          <div v-else-if="calibration.phase.value === 'recording'" class="cal-recording">
            <p class="cal-recording-hint">
              录音中…{{ isPitch ? '读完后' : '保持音高平稳、音量一致，发完音后' }}点「停止」（最长 {{ maxSecText }} 秒自动停止）
            </p>
            <span class="cal-timer">{{ (calibration.recorder.elapsedMs / 1000).toFixed(1) }}s</span>
            <QBtn unelevated no-caps color="primary" class="cal-btn stop" label="■ 停止" @click="calibration.recorder.stop()" />
          </div>

          <div
            v-else-if="calibration.phase.value === 'recorded' || calibration.phase.value === 'uploading' || calibration.phase.value === 'submitting'"
            class="cal-recorded"
          >
            <QBtn
              v-if="calibration.recorder.blobUrl"
              outline
              no-caps
              color="primary"
              text-color="primary"
              class="cal-btn"
              :label="player.isCurrent('cal-preview') ? '⏸ 暂停试听' : '▶ 试听'"
              @click="player.play({ key: 'cal-preview', url: calibration.recorder.blobUrl! })"
            />
            <QBtn
              outline
              no-caps
              color="primary"
              text-color="primary"
              class="cal-btn"
              label="重录"
              :disable="calibration.busy.value"
              @click="calibration.discard()"
            />
            <QBtn
              unelevated
              no-caps
              color="primary"
              class="cal-btn primary"
              :label="calibration.busy.value ? '处理中…' : '提交本条录音'"
              :disable="calibration.busy.value"
              @click="submit"
            />
          </div>
        </template>

        <!-- 待决断卡：本次录音 vs 已采纳中位数，三按钮决断 -->
        <div v-if="pendingTake && pendingMeasurement" class="cal-decision">
          <p class="cal-fail-title">一条「{{ pendingDisplay }}」未过一致性阈值，请决断</p>
          <p class="cal-note">
            这条录音与已采纳条目的中位数差异超出阈值（{{ CONSISTENCY_THRESHOLD_TEXT }}）。
            如果你确认这条发音正确且与前面一致，可以采纳它；否则重录这条；
            如果几次发音都不理想，作废本元音已录全部，从基准条重新开始。
          </p>
          <table class="cal-decision-table">
            <tbody>
              <tr>
                <th>本次录音</th>
                <td class="mono">F1 {{ Math.round(pendingMeasurement.f1) }} Hz</td>
                <td class="mono">F2 {{ Math.round(pendingMeasurement.f2) }} Hz</td>
                <td class="mono">F3 {{ Math.round(pendingMeasurement.f3) }} Hz</td>
                <td class="mono">F4 {{ Math.round(pendingMeasurement.f4) }} Hz</td>
                <td class="mono">稳定度 {{ Math.round(pendingMeasurement.stability * 100) }}%</td>
              </tr>
              <tr>
                <th>已采纳中位数</th>
                <td class="mono">F1 {{ Math.round(pendingTake.medianF1) }} Hz</td>
                <td class="mono">F2 {{ Math.round(pendingTake.medianF2) }} Hz</td>
                <td class="mono over" colspan="3">
                  偏差 F1 +{{ (pendingTake.f1Diff * 100).toFixed(1) }}% · F2 +{{ (pendingTake.f2Diff * 100).toFixed(1) }}%
                  （阈值 F1 ≤{{ CONSISTENCY_F1_REL * 100 }}% · F2 ≤{{ CONSISTENCY_F2_REL * 100 }}%）
                </td>
              </tr>
            </tbody>
          </table>
          <div class="cal-decision-actions">
            <QBtn unelevated no-caps color="primary" class="cal-btn primary" label="采纳这条" :disable="calibration.busy.value" @click="decide('adopt')" />
            <QBtn outline no-caps color="primary" text-color="primary" class="cal-btn" label="重录这条" :disable="calibration.busy.value" @click="decide('reject')" />
            <QBtn outline no-caps color="blue-grey-4" text-color="blue-grey-9" class="cal-btn" label="作废重录本元音全部" :disable="calibration.busy.value" @click="decide('discard_vowel')" />
          </div>
        </div>

        <!-- 最终计算中 -->
        <div v-if="calibration.phase.value === 'computing'" class="cal-computing">
          <p>正在计算个人标定结果…</p>
          <p v-if="calcFailed" class="cal-fail-inline">计算没有成功：{{ session?.lastError ?? '请重试' }}</p>
          <QBtn
            v-if="calcFailed"
            outline
            no-caps
            color="blue-grey-4"
            text-color="blue-grey-9"
            class="cal-btn"
            label="重试计算"
            @click="retryCompletion"
          />
        </div>

        <!-- 成功 -->
        <div v-if="calibration.phase.value === 'success'" class="cal-success">
          <p>
            元音空间标定完成{{ calibration.result.value ? `，你的音域约 ${Math.round(calibration.result.value.pitchRange.fLo)}–${Math.round(calibration.result.value.pitchRange.fHi)} Hz` : '' }}。
          </p>
          <p v-if="session" class="cal-success-detail">
            {{ session.vowels.filter((v) => v.done).length }}/4 个元音已完成标定；元音空间图使用 i/u/a/ü 的锚点统计，音域用于声调五度值换算。
          </p>
          <QBtn unelevated no-caps color="primary" class="cal-btn primary" label="继续" @click="emit('done')" />
        </div>

        <!-- 失败：未登录 → 去登录；其他 → 重试 -->
        <div v-if="calibration.phase.value === 'failed' && calibration.error.value" class="cal-fail">
          <p class="cal-fail-title">{{ errorCopy(calibration.error.value).title }}</p>
          <p>{{ errorCopy(calibration.error.value).hint }}</p>
          <QBtn v-if="authFailed" outline no-caps color="primary" text-color="primary" class="cal-btn" label="去登录" @click="gotoLogin" />
          <QBtn v-else outline no-caps color="primary" text-color="primary" class="cal-btn" label="重试" @click="calibration.openSession()" />
        </div>

        <footer class="cal-foot">
          <!-- 未登录时不再提供「跳过标定，直接录音」：跳过去录完也提交不了（上传要求登录） -->
          <QBtn
            v-if="!authFailed"
            flat
            no-caps
            color="grey-5"
            :label="calibration.phase.value === 'success' ? '关闭' : '跳过标定，直接录音'"
            @click="emit('cancel')"
          />
        </footer>
      </QCardSection>
    </QCard>
  </QDialog>
</template>

<style scoped lang="sass">
.calibration-panel
  max-height: 88vh
  overflow: auto

.cal-content
  display: flex
  flex-direction: column
  gap: 14px

.cal-head
  display: flex
  align-items: flex-start
  justify-content: space-between
  gap: 10px

  h2
    margin: 0 0 4px
    font-size: 18px
  p
    margin: 0
    font-size: 13px
    color: var(--vs-mute)

.cal-close
  flex-shrink: 0

.cal-progress
  display: flex
  gap: 8px
  flex-wrap: wrap

.cal-chip
  border: 1px solid #cfd8dc
  border-radius: 14px
  padding: 3px 12px
  font-size: 13px
  color: #607d8b

  &.done
    background: #e8f5e9
    border-color: #a5d6a7
    color: #1b5e20

  &.current
    background: #e0f2f1
    border-color: #4db6ac
    color: #00695c
    font-weight: 700

.cal-loading
  color: var(--vs-mute)
  text-align: center

.cal-text
  background: var(--vs-soft)
  border-radius: 10px
  padding: 14px
  h3
    margin: 0 0 8px
    font-size: 15px
    color: var(--vs-coffee)

.cal-passage
  font-size: 18px
  line-height: 2
  margin: 0 0 8px
  color: var(--vs-ink)

.cal-note
  margin: 0
  font-size: 13px
  color: var(--vs-coffee-d)

/* 实时对准小图 */
.cal-map
  margin-top: 10px
  display: flex
  flex-direction: column
  align-items: center
  gap: 4px

.cal-map-svg
  background: var(--vs-card)
  border: 1px solid var(--vs-line2)
  border-radius: 8px

  .pass-box
    fill: rgba(18, 166, 123, 0.06)
    stroke: rgba(18, 166, 123, 0.55)
    stroke-dasharray: 4 3

  .adopted-dot
    fill: rgba(20, 38, 57, 0.55)

  .median-mark
    stroke: #12a67b
    stroke-width: 1.6

  .live-dot
    fill: #12a67b
    &.is-off
      fill: #e08a2e

  .axis-label
    font-size: 10px
    fill: var(--vs-mute)

.cal-map-caption
  margin: 0
  font-size: 12px
  color: var(--vs-mute)
  text-align: center

/* F1–F4 读数条 */
.cal-live
  margin-top: 10px
  display: flex
  gap: 10px
  flex-wrap: wrap
  font-size: 12.5px
  font-variant-numeric: tabular-nums
  color: var(--vs-ink2)

  .is-quiet
    color: var(--vs-amber-ink)
    font-weight: 700

/* 单条提交成功反馈 */
.cal-notice
  margin: 0
  background: #e8f5e9
  border: 1px solid #a5d6a7
  border-radius: 10px
  padding: 8px 14px
  font-size: 13px
  color: #1b5e20

.cal-bluetooth-warn
  margin: 0
  font-size: 13px
  color: #bf360c
  font-weight: 600

.cal-pending-hint
  margin: 0
  font-size: 13px
  color: var(--vs-amber-ink)

.cal-actions, .cal-recorded, .cal-recording
  display: flex
  gap: 10px
  align-items: center
  justify-content: center
  flex-wrap: wrap

/* 原 .cal-btn 胶囊基础尺寸（48px 触达 / 110px 最小宽 / 15px 字号）；
   .primary 实底品牌蓝字重 700 */
.cal-btn
  min-height: 48px
  min-width: 110px
  font-size: 15px
  &.primary
    font-weight: 700

.cal-recording
  flex-direction: column

.cal-recording-hint
  margin: 0
  color: var(--vs-brand)
  font-size: 14px

.cal-timer
  font-variant-numeric: tabular-nums
  font-size: 24px
  font-weight: 700
  color: var(--vs-brand)

/* 待决断卡 */
.cal-decision
  background: var(--vs-amber-soft)
  border: 1px solid var(--vs-sand)
  border-radius: 10px
  padding: 12px 16px
  display: flex
  flex-direction: column
  gap: 8px

.cal-decision-table
  width: 100%
  border-collapse: collapse
  font-size: 12.5px
  font-variant-numeric: tabular-nums
  color: var(--vs-ink2)

  th
    text-align: left
    font-weight: 600
    padding: 4px 8px 4px 0
    white-space: nowrap
  td
    padding: 4px 8px
  .mono
    font-family: ui-monospace, Consolas, monospace
  .over
    color: var(--vs-amber-ink)
    font-weight: 700

.cal-decision-actions
  display: flex
  gap: 10px
  flex-wrap: wrap

.cal-fail
  background: var(--vs-amber-soft)
  border: 1px solid var(--vs-sand)
  border-radius: 10px
  padding: 12px 16px
  display: flex
  flex-direction: column
  gap: 8px
  align-items: flex-start
  p
    margin: 0
    font-size: 14px
    color: var(--vs-ink2)

.cal-fail-title
  font-weight: 700
  color: var(--vs-brand-d)

.cal-computing
  background: #e3f2fd
  border: 1px solid #90caf9
  border-radius: 10px
  padding: 14px
  display: flex
  flex-direction: column
  gap: 8px
  align-items: flex-start
  p
    margin: 0
    color: #0d47a1
    font-size: 14px

.cal-fail-inline
  color: #bf360c

.cal-success
  background: var(--vs-green-soft)
  border: 1px solid var(--vs-green-line)
  border-radius: 10px
  padding: 16px
  display: flex
  flex-direction: column
  gap: 10px
  align-items: flex-start
  p
    margin: 0
    color: var(--vs-green-d)

.cal-success-detail
  font-size: 13px
  color: #2e7d32

.cal-foot
  text-align: center
</style>
