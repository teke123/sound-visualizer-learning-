/**
 * 个人标定会话流程（FR-1006 / 个人标定流程改造方案）：
 * 四个元音 i/u/a/ü 各 2 条（每条第一声稳音拉长 3–4 秒，一致性不足自动补录
 * 1 条并进入人工决断）+ 一段音域短文。会话持久化在服务端：打开面板时创建
 * 或恢复进行中的会话，刷新后从服务端继续。
 *
 * 每条录音独立验收：accepted / retry_take / additional_take_required /
 * pending_decision（与已采纳条目中位数比对未过阈值，由用户决断采纳 /
 * 重录 / 作废本元音全部，决断走 decision 端点）。判定全部在后端；前端
 * 实时部分只做发音对准反馈：元音任务期间 vowelTracking Worker 消费 PCM
 * 输出 F1–F4 读数（rms 换算 dBFS 电平），停止录音后 flush 定格，不参与
 * 判定。任务齐备后发起最终计算，轮询 GET 至完成，成功刷新 context。
 * 网络或服务失败保留 blob 可重试。
 */
import { computed, ref } from 'vue'
import {
  detectionApi,
  type CalibrationNextTask,
  type CalibrationSessionView,
  type CalibrationTakeOutcome,
} from '@/api'
import { RECORD_MAX_MS, useRecorderStore } from '@/stores/recorder'
import { useContextStore } from '@/stores/context'
import type { RealtimeTrackFrame, VowelTrackingReply } from '@/workers/vowelTracking.worker'

export type CalibrationPhase =
  | 'loading'
  | 'intro'
  | 'recording'
  | 'recorded'
  | 'uploading'
  | 'submitting'
  | 'computing'
  | 'success'
  | 'failed'

const COMPLETE_POLL_INTERVAL_MS = 2000
const COMPLETE_POLL_MAX = 60

/**
 * 一致性阈值（相对差，占较大值比例）：与后端 calibration_sessions.py 同值
 * （后端 Praat 口径决断；前端只用于发音指导文案与对准小图的阈值参照框）。
 */
export const CONSISTENCY_F1_REL = 0.15
export const CONSISTENCY_F2_REL = 0.1

/** 阈值展示文案（发音指导与决断卡共用） */
export const CONSISTENCY_THRESHOLD_TEXT =
  `F1 相对差 ≤${CONSISTENCY_F1_REL * 100}%、F2 相对差 ≤${CONSISTENCY_F2_REL * 100}%`

/** 实时对准读数（一帧元音追踪结果；rmsDb = 20·log10(rms) dBFS） */
export interface LiveVowelReading {
  f1: number
  f2: number
  f3: number | null
  f4: number | null
  clarity: number
  rmsDb: number
}

/** 由追踪帧换算实时读数（rms → dBFS；无效帧保持上一个读数） */
export function liveReadingOf(frame: RealtimeTrackFrame): LiveVowelReading {
  return {
    f1: frame.f1Hz,
    f2: frame.f2Hz,
    f3: frame.f3Hz,
    f4: frame.f4Hz,
    clarity: frame.clarity,
    rmsDb: 20 * Math.log10(Math.max(frame.rms, 1e-6)),
  }
}

export type CalibrationDecisionAction = 'adopt' | 'reject' | 'discard_vowel'

export function useCalibration() {
  const recorder = useRecorderStore()
  const contextStore = useContextStore()

  const phase = ref<CalibrationPhase>('loading')
  const session = ref<CalibrationSessionView | null>(null)
  const error = ref<unknown>(null)
  /** retry_take 的原因与重录指引（当前任务内重录，不影响其它任务进度） */
  const failAdvice = ref<string | null>(null)
  /** 提交成功的可见反馈（该条已记录 / 该元音已完成 / 短文已提交等） */
  const notice = ref<string | null>(null)
  /** 成功结果（音域区间 + 元音空间完成状态展示） */
  const result = ref<CalibrationSessionView['result'] | null>(null)
  /** 人工决断请求进行中（与上传/提交共用 busy，防重复点击） */
  const deciding = ref(false)
  const busy = computed(() => phase.value === 'uploading' || phase.value === 'submitting' || deciding.value)

  /** 当前待办任务（会话视图的 nextTask） */
  const currentTask = computed<CalibrationNextTask | null>(() => session.value?.nextTask ?? null)

  /** 待人工决断的条目（决断卡数据源；决断前录音按钮禁用） */
  const pendingTake = computed(() => session.value?.pendingTake ?? null)

  /* ------------------------------ 实时对准（元音任务） ------------------------------ */

  /** 最新一帧元音追踪读数（停止录音后定格；不参与判定） */
  const live = ref<LiveVowelReading | null>(null)

  let vowelWorker: Worker | null = null
  let unsubscribeVowelPcm: (() => void) | null = null

  function ensureVowelWorker(): Worker {
    if (vowelWorker) return vowelWorker
    const worker = new Worker(new URL('../workers/vowelTracking.worker.ts', import.meta.url), { type: 'module' })
    vowelWorker = worker
    worker.onmessage = ({ data }: MessageEvent<VowelTrackingReply>) => {
      if (vowelWorker !== worker) return
      if (data.type === 'frames') {
        for (const frame of data.frames) {
          if (frame) live.value = liveReadingOf(frame)
        }
        return
      }
      // 录音尾段已消费完：定格读数并收尾（与 RealtimeAcousticCanvas 同口径）
      unsubscribeVowelPcm?.()
      unsubscribeVowelPcm = null
      worker.terminate()
      vowelWorker = null
    }
    return worker
  }

  function stopVowelWorker(): void {
    unsubscribeVowelPcm?.()
    unsubscribeVowelPcm = null
    vowelWorker?.terminate()
    vowelWorker = null
  }

  /* ------------------------------ 会话流程 ------------------------------ */

  function signalAdvice(data: CalibrationTakeOutcome): string {
    const s = data.signal
    return [
      s?.volume?.advice,
      s?.noise?.advice,
      s?.clipping?.advice,
      s?.duration?.advice,
    ]
      .filter(Boolean)
      .join('；')
  }

  /** 创建或恢复进行中的会话；已完成会话直接展示结果 */
  async function openSession(): Promise<void> {
    phase.value = 'loading'
    error.value = null
    failAdvice.value = null
    notice.value = null
    result.value = null
    try {
      const res = await detectionApi.createCalibrationSession()
      session.value = res.data
      if (res.data.status === 'completed' && res.data.result) {
        result.value = res.data.result
        phase.value = 'success'
      } else if (res.data.calcState === 'failed') {
        phase.value = 'computing'
      } else if (res.data.calcState === 'processing' || !res.data.nextTask) {
        await requestCompletion()
      } else {
        phase.value = 'intro'
      }
    } catch (err) {
      error.value = err
      phase.value = 'failed'
    }
  }

  async function startRecording(): Promise<void> {
    if (pendingTake.value) return // 决断未处理前不接受新录音
    failAdvice.value = null
    notice.value = null
    const task = currentTask.value
    const maxMs = task?.kind === 'pitch' ? RECORD_MAX_MS.calibration : RECORD_MAX_MS.calibrationVowel
    const ok = await recorder.start({ maxMs })
    if (!ok) return
    if (task?.kind === 'vowel') {
      // 元音任务启动实时追踪（判定在后端；读数只供对准小图与电平提示）
      const sampleRate = recorder.getAnalyser()?.context.sampleRate
      if (sampleRate) {
        const worker = ensureVowelWorker()
        worker.postMessage({ type: 'init', sampleRate, recordingStartSample: recorder.getRecordingStartSample() })
        unsubscribeVowelPcm ??= recorder.subscribePcm((samples, startSample) => {
          vowelWorker?.postMessage({ type: 'pcm', samples, startSample })
        })
      }
    }
    phase.value = 'recording'
  }

  function onStop() {
    if (phase.value !== 'recording' || !recorder.blob) return
    // 消费已发送 PCM 后定格读数（Worker 返回 flushed 后自行终止）
    vowelWorker?.postMessage({ type: 'flush' })
    phase.value = 'recorded'
  }

  function discard() {
    recorder.reRecord()
    phase.value = 'intro'
  }

  /** 发起最终计算并轮询至完成；失败时停留在 computing，可重试 */
  async function requestCompletion(): Promise<boolean> {
    if (!session.value) return false
    phase.value = 'computing'
    try {
      const res = await detectionApi.completeCalibrationSession(session.value.sessionId)
      session.value = res.data
    } catch (err) {
      error.value = err
      phase.value = 'failed'
      return false
    }
    // 轮询 GET 查询完成结果（方案 §接口与会话：complete 返回会话状态，由 GET 查询）
    for (let i = 0; i < COMPLETE_POLL_MAX; i += 1) {
      if (session.value.calcState === 'done') break
      if (session.value.calcState === 'failed') return false
      await new Promise((resolve) => setTimeout(resolve, COMPLETE_POLL_INTERVAL_MS))
      try {
        const poll = await detectionApi.getCalibrationSession(session.value!.sessionId)
        session.value = poll.data
      } catch (err) {
        error.value = err
        phase.value = 'failed'
        return false
      }
    }
    if (session.value.calcState === 'done' && session.value.result) {
      result.value = session.value.result
      phase.value = 'success'
      await contextStore.refresh()
      recorder.release()
      stopVowelWorker()
      live.value = null
      return true
    }
    error.value = new Error('标定计算仍在进行，请稍后重新查看')
    phase.value = 'failed'
    return false
  }

  /** 提交当前任务的单条录音；网络/服务失败保留 blob，可再次调用重试 */
  async function submit(): Promise<boolean> {
    const task = currentTask.value
    if (!recorder.blob || !session.value || !task) return false
    error.value = null
    failAdvice.value = null
    try {
      phase.value = 'uploading'
      // 录音链路输出为前端封装的无损 WAV（见 stores/recorder.ts）
      const filename = task.kind === 'pitch' ? 'calibration-pitch.wav' : `calibration-${task.vowel}.wav`
      const uploaded = await detectionApi.uploadAudio(recorder.blob, 'calibration', filename)
      phase.value = 'submitting'
      const res = await detectionApi.submitCalibrationTake({
        sessionId: session.value.sessionId,
        audioId: uploaded.data.audioId,
        kind: task.kind,
        vowel: task.vowel ?? undefined,
      })
      const data = res.data
      session.value = data.session
      if (data.outcome === 'retry_take') {
        failAdvice.value = signalAdvice(data) || data.reason || '这条录音没有通过质量检查，请重录。'
        recorder.reRecord()
        phase.value = 'intro'
        return false
      }
      recorder.reRecord()
      if (data.outcome === 'pending_decision') {
        // 与已采纳条目中位数比对未过阈值：进入待决断态（决断卡在面板渲染）
        notice.value = '这条录音与已采纳条目的差异超出阈值，请在下方做出决断'
        phase.value = 'intro'
        return false
      }
      // accepted / additional_take_required：生成可见反馈
      const taskVowel = task.kind === 'vowel'
        ? session.value?.vowels.find((v) => v.key === task.vowel)
        : null
      if (data.outcome === 'additional_take_required') {
        notice.value = `「${taskVowel?.displayText ?? task.vowel}」与已采纳条目差异较大，自动补录一条`
      } else if (task.kind === 'pitch') {
        notice.value = '短文录音已提交'
      } else if (taskVowel?.done) {
        notice.value = `「${taskVowel.displayText}」已完成`
      } else {
        notice.value = `「${taskVowel?.displayText ?? task.vowel}」已提交`
      }
      // 任务齐备则发起最终计算
      if (!session.value.nextTask) return await requestCompletion()
      phase.value = 'intro'
      return true
    } catch (err) {
      error.value = err
      // 上传或提交失败：保留 blob 可重试（§6.3）
      phase.value = recorder.blob ? 'recorded' : 'failed'
      return false
    }
  }

  /** 待决断条目的人工决断；adopt 后任务齐备则走完成流程 */
  async function decide(action: CalibrationDecisionAction): Promise<boolean> {
    if (!session.value || !pendingTake.value || deciding.value) return false
    error.value = null
    const display = session.value.vowels.find((v) => v.key === pendingTake.value?.vowel)?.displayText
      ?? pendingTake.value.vowel
    deciding.value = true
    try {
      const res = await detectionApi.decideCalibrationTake(session.value.sessionId, action)
      session.value = res.data
      if (action === 'adopt') {
        notice.value = `已采纳「${display}」的这条录音（按你的判断视为一致）`
        if (!session.value.nextTask) return await requestCompletion()
      } else if (action === 'reject') {
        notice.value = `已丢弃「${display}」的这条录音：请对照发音指导再录一条`
      } else {
        notice.value = `「${display}」已录条目已全部作废：从第 1 条（基准）重新开始`
      }
      phase.value = 'intro'
      return true
    } catch (err) {
      error.value = err
      phase.value = 'failed'
      return false
    } finally {
      deciding.value = false
    }
  }

  function reset() {
    recorder.release()
    stopVowelWorker()
    live.value = null
    phase.value = 'loading'
    error.value = null
    failAdvice.value = null
    notice.value = null
    result.value = null
    session.value = null
  }

  return {
    phase,
    session,
    currentTask,
    pendingTake,
    live,
    result,
    error,
    failAdvice,
    notice,
    busy,
    recorder,
    openSession,
    startRecording,
    onStop,
    discard,
    submit,
    decide,
    requestCompletion,
    reset,
  }
}
