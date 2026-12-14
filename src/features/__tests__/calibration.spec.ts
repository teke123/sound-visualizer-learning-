/**
 * useCalibration 会话流程契约（个人标定流程改造方案）：
 * 创建/恢复会话 → 单条验收推进（accepted / retry_take /
 * additional_take_required / pending_decision）→ 人工决断分发（adopt /
 * reject / discard_vowel，adopt 后任务齐备走完成流程）→ 最终计算并轮询
 * → 成功刷新 context；网络失败保留 blob 可重试。
 * 另覆盖实时读数换算（liveReadingOf 的 rms → dBFS）与阈值文案常量。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'
import { createPinia, setActivePinia } from 'pinia'

const {
  uploadAudioMock,
  createSessionMock,
  getSessionMock,
  submitTakeMock,
  decideMock,
  completeSessionMock,
  contextMock,
} = vi.hoisted(() => ({
  uploadAudioMock: vi.fn(),
  createSessionMock: vi.fn(),
  getSessionMock: vi.fn(),
  submitTakeMock: vi.fn(),
  decideMock: vi.fn(),
  completeSessionMock: vi.fn(),
  contextMock: vi.fn(),
}))

vi.mock('@/api', () => ({
  ApiError: class ApiError extends Error {},
  DEFAULT_RETRY_AFTER_MS: 2000,
  detectionApi: {
    uploadAudio: uploadAudioMock,
    createCalibrationSession: createSessionMock,
    getCalibrationSession: getSessionMock,
    submitCalibrationTake: submitTakeMock,
    decideCalibrationTake: decideMock,
    completeCalibrationSession: completeSessionMock,
  },
  identityApi: { context: contextMock },
}))

import { CONSISTENCY_THRESHOLD_TEXT, liveReadingOf, useCalibration } from '../calibration'
import { useContextStore } from '@/stores/context'
import { useRecorderStore } from '@/stores/recorder'
import type { RealtimeTrackFrame } from '@/workers/vowelTracking.worker'

/** 会话视图替身：进度与 nextTask 由调用方按场景给定 */
function sessionView(overrides: Record<string, unknown> = {}) {
  return {
    sessionId: 'cal_test',
    textVersion: 'cal-v1',
    passageText: '短文',
    status: 'active',
    calcState: 'idle',
    vowels: [
      { key: 'i', displayText: '衣', pinyin: 'yī', ipa: '[i]', targetTakes: 2, acceptedTakes: 0, done: false, takes: [] },
      { key: 'u', displayText: '乌', pinyin: 'wū', ipa: '[u]', targetTakes: 2, acceptedTakes: 0, done: false, takes: [] },
      { key: 'a', displayText: '啊', pinyin: 'ā', ipa: '[a]', targetTakes: 2, acceptedTakes: 0, done: false, takes: [] },
      { key: 'ü', displayText: '迂', pinyin: 'yū', ipa: '[y]', targetTakes: 2, acceptedTakes: 0, done: false, takes: [] },
    ],
    passageAccepted: false,
    nextTask: { kind: 'vowel', vowel: 'i', ordinal: 1 },
    takes: [],
    ...overrides,
  }
}

/** 待决断条目视图替身（与后端 CalibrationPendingTake 同形） */
function pendingTakeView() {
  return {
    vowel: 'i',
    take: {
      audioId: 'au_pending',
      kind: 'vowel',
      vowel: 'i',
      ordinal: 2,
      status: 'pending',
      measurements: { f1: 250, f2: 2900, f3: 3500, f4: 4300, stability: 0.8 },
      createdAt: null,
    },
    medianF1: 320,
    medianF2: 2300,
    f1Diff: 0.22,
    f2Diff: 0.26,
  }
}

function setup() {
  const scope = effectScope()
  const calibration = scope.run(() => useCalibration())!
  const recorder = useRecorderStore()
  const contextStore = useContextStore()
  return { scope, calibration, recorder, contextStore }
}

/** 把一条录音放进 recorder（模拟录完待提交状态） */
function withBlob(recorder: { blob: Blob | null }) {
  recorder.blob = new Blob(['wav'], { type: 'audio/wav' })
}

describe('useCalibration：实时读数换算与常量', () => {
  it('liveReadingOf：rms 换算为 dBFS，F1–F4 与清晰度原样透传', () => {
    const frame = {
      t: 1.2, f1Hz: 320, f2Hz: 2300, f3Hz: 3500, f4Hz: 4300, clarity: 0.9, rms: 0.01,
    } as RealtimeTrackFrame
    const reading = liveReadingOf(frame)
    expect(reading.f1).toBe(320)
    expect(reading.f3).toBe(3500)
    expect(reading.clarity).toBe(0.9)
    expect(reading.rmsDb).toBeCloseTo(-40, 5)
  })

  it('liveReadingOf：rms 为 0 时钳到 −120 dB（1e-6 下限）', () => {
    const frame = { t: 0, f1Hz: 300, f2Hz: 2200, f3Hz: null, f4Hz: null, clarity: 0.6, rms: 0 } as RealtimeTrackFrame
    expect(liveReadingOf(frame).rmsDb).toBe(-120)
    expect(liveReadingOf(frame).f4).toBeNull()
  })

  it('阈值文案：与后端决断阈值一致（F1 15% / F2 10%）', () => {
    expect(CONSISTENCY_THRESHOLD_TEXT).toContain('15%')
    expect(CONSISTENCY_THRESHOLD_TEXT).toContain('10%')
  })
})

describe('useCalibration：会话创建与恢复', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    uploadAudioMock.mockReset()
    createSessionMock.mockReset()
    getSessionMock.mockReset()
    submitTakeMock.mockReset()
    decideMock.mockReset()
    completeSessionMock.mockReset()
    contextMock.mockReset().mockResolvedValue({
      data: { authenticated: true, username: 't', calibration: { status: 'personal' } },
    })
  })

  it('新会话：创建后进入 intro，当前待办为元音 i 第 1 条', async () => {
    const { scope, calibration } = setup()
    createSessionMock.mockResolvedValue({ data: sessionView() })
    await calibration.openSession()
    expect(calibration.phase.value).toBe('intro')
    expect(calibration.currentTask.value?.kind).toBe('vowel')
    expect(calibration.currentTask.value?.vowel).toBe('i')
    scope.stop()
  })

  it('已恢复会话带待决断条目：pendingTake 可用，供决断卡渲染', async () => {
    const { scope, calibration } = setup()
    createSessionMock.mockResolvedValue({
      data: sessionView({
        nextTask: { kind: 'vowel', vowel: 'i', ordinal: 2, pendingDecision: true },
        pendingTake: pendingTakeView(),
      }),
    })
    await calibration.openSession()
    expect(calibration.phase.value).toBe('intro')
    expect(calibration.pendingTake.value?.vowel).toBe('i')
    expect(calibration.pendingTake.value?.medianF1).toBe(320)
    scope.stop()
  })

  it('已完成会话：直接进入 success 并展示结果', async () => {
    const { scope, calibration } = setup()
    createSessionMock.mockResolvedValue({
      data: sessionView({
        status: 'completed',
        calcState: 'done',
        result: { ok: true, pitchRange: { fLo: 100, fHi: 240 } },
      }),
    })
    await calibration.openSession()
    expect(calibration.phase.value).toBe('success')
    expect(calibration.result.value?.pitchRange.fLo).toBe(100)
    scope.stop()
  })

  it('创建失败：进入 failed 并保留错误', async () => {
    const { scope, calibration } = setup()
    createSessionMock.mockRejectedValue(new Error('network'))
    await calibration.openSession()
    expect(calibration.phase.value).toBe('failed')
    scope.stop()
  })
})

describe('useCalibration：单条验收推进', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    uploadAudioMock.mockReset().mockResolvedValue({ data: { audioId: 'au_1' } })
    createSessionMock.mockReset().mockResolvedValue({ data: sessionView() })
    getSessionMock.mockReset()
    submitTakeMock.mockReset()
    decideMock.mockReset()
    completeSessionMock.mockReset()
    contextMock.mockReset().mockResolvedValue({
      data: { authenticated: true, username: 't', calibration: { status: 'personal' } },
    })
  })

  it('accepted：以响应中的会话视图推进到下一任务（常规进度无单独提示）', async () => {
    const { scope, calibration, recorder } = setup()
    await calibration.openSession()
    withBlob(recorder)
    submitTakeMock.mockResolvedValue({
      data: {
        outcome: 'accepted',
        session: sessionView({
          vowels: sessionView().vowels.map((v, i) =>
            i === 0
              ? { ...v, acceptedTakes: 1, takes: [{ f1: 320, f2: 2300, f3: 3500, f4: 4300, stability: 0.9, ordinal: 1 }] }
              : { ...v }),
          nextTask: { kind: 'vowel', vowel: 'i', ordinal: 2 },
        }),
      },
    })
    const ok = await calibration.submit()
    expect(ok).toBe(true)
    expect(submitTakeMock).toHaveBeenCalledWith({
      sessionId: 'cal_test', audioId: 'au_1', kind: 'vowel', vowel: 'i',
    })
    expect(calibration.currentTask.value?.vowel).toBe('i')
    expect(calibration.currentTask.value?.ordinal).toBe(2)
    expect(calibration.phase.value).toBe('intro')
    expect(calibration.notice.value).toBeNull()
    scope.stop()
  })

  it('accepted 且该元音完成：无单独提示（进度 chips 呈现）', async () => {
    const { scope, calibration, recorder } = setup()
    await calibration.openSession()
    withBlob(recorder)
    const vowels = sessionView().vowels.map((v) =>
      v.key === 'i' ? { ...v, acceptedTakes: 2, done: true } : v)
    submitTakeMock.mockResolvedValue({
      data: {
        outcome: 'accepted',
        session: sessionView({ vowels, nextTask: { kind: 'vowel', vowel: 'u', ordinal: 1 } }),
      },
    })
    await calibration.submit()
    expect(calibration.notice.value).toBeNull()
    scope.stop()
  })

  it('retry_take：显示重录指引并停留在当前任务', async () => {
    const { scope, calibration, recorder } = setup()
    await calibration.openSession()
    withBlob(recorder)
    submitTakeMock.mockResolvedValue({
      data: {
        outcome: 'retry_take',
        reason: '环境噪声较大',
        signal: { noise: { advice: '环境噪声较大，请找安静的地方重录' } },
        session: sessionView(),
      },
    })
    const ok = await calibration.submit()
    expect(ok).toBe(false)
    expect(calibration.failAdvice.value).toContain('安静的地方')
    expect(calibration.currentTask.value?.vowel).toBe('i')
    expect(calibration.phase.value).toBe('intro')
    scope.stop()
  })

  it('pending_decision：进入待决断态（pendingTake 来自会话视图），不推进任务', async () => {
    const { scope, calibration, recorder } = setup()
    await calibration.openSession()
    withBlob(recorder)
    submitTakeMock.mockResolvedValue({
      data: {
        outcome: 'pending_decision',
        session: sessionView({
          nextTask: { kind: 'vowel', vowel: 'i', ordinal: 2, pendingDecision: true },
          pendingTake: pendingTakeView(),
        }),
      },
    })
    const ok = await calibration.submit()
    expect(ok).toBe(false)
    expect(calibration.phase.value).toBe('intro')
    expect(calibration.pendingTake.value?.f1Diff).toBeCloseTo(0.22)
    expect(calibration.notice.value).toContain('决断')
    scope.stop()
  })

  it('additional_take_required：自动补录反馈明确，不阻塞推进', async () => {
    const { scope, calibration, recorder } = setup()
    await calibration.openSession()
    withBlob(recorder)
    submitTakeMock.mockResolvedValue({
      data: {
        outcome: 'additional_take_required',
        session: sessionView({ nextTask: { kind: 'vowel', vowel: 'i', ordinal: 3, pendingDecision: false } }),
      },
    })
    const ok = await calibration.submit()
    expect(ok).toBe(true)
    expect(calibration.currentTask.value?.ordinal).toBe(3)
    expect(calibration.notice.value).toBe('「衣」与已采纳条目差异较大，自动补录一条')
    scope.stop()
  })
})

describe('useCalibration：人工决断', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    uploadAudioMock.mockReset().mockResolvedValue({ data: { audioId: 'au_1' } })
    createSessionMock.mockReset().mockResolvedValue({
      data: sessionView({
        nextTask: { kind: 'vowel', vowel: 'i', ordinal: 2, pendingDecision: true },
        pendingTake: pendingTakeView(),
      }),
    })
    getSessionMock.mockReset()
    submitTakeMock.mockReset()
    decideMock.mockReset()
    completeSessionMock.mockReset()
    contextMock.mockReset().mockResolvedValue({
      data: { authenticated: true, username: 't', calibration: { status: 'personal' } },
    })
  })

  async function openWithPending() {
    const { scope, calibration, recorder, contextStore } = setup()
    await calibration.openSession()
    return { scope, calibration, recorder, contextStore }
  }

  it('adopt：调用 decision 端点，清除待决断并继续下一任务（采纳无单独提示）', async () => {
    const { scope, calibration } = await openWithPending()
    decideMock.mockResolvedValue({
      data: sessionView({ nextTask: { kind: 'vowel', vowel: 'i', ordinal: 2 } }),
    })
    const ok = await calibration.decide('adopt')
    expect(ok).toBe(true)
    expect(decideMock).toHaveBeenCalledWith('cal_test', 'adopt')
    expect(calibration.pendingTake.value).toBeNull()
    expect(calibration.notice.value).toBeNull()
    expect(calibration.phase.value).toBe('intro')
    scope.stop()
  })

  it('adopt 且任务齐备：自动走完成流程至 success', async () => {
    const { scope, calibration, contextStore } = await openWithPending()
    const doneSession = sessionView({
      status: 'completed',
      calcState: 'done',
      nextTask: null,
      passageAccepted: true,
      result: { ok: true, pitchRange: { fLo: 110, fHi: 250 } },
    })
    decideMock.mockResolvedValue({ data: sessionView({ nextTask: null, passageAccepted: true }) })
    completeSessionMock.mockResolvedValue({ data: doneSession })
    const ok = await calibration.decide('adopt')
    expect(ok).toBe(true)
    expect(completeSessionMock).toHaveBeenCalledWith('cal_test')
    expect(calibration.phase.value).toBe('success')
    expect(contextStore.context.calibration.status).toBe('personal')
    scope.stop()
  })

  it('reject：作废本条并引导重录，决断态解除', async () => {
    const { scope, calibration } = await openWithPending()
    decideMock.mockResolvedValue({ data: sessionView({ nextTask: { kind: 'vowel', vowel: 'i', ordinal: 2 } }) })
    const ok = await calibration.decide('reject')
    expect(ok).toBe(true)
    expect(decideMock).toHaveBeenCalledWith('cal_test', 'reject')
    expect(calibration.pendingTake.value).toBeNull()
    expect(calibration.notice.value).toContain('丢弃')
    expect(calibration.phase.value).toBe('intro')
    scope.stop()
  })

  it('discard_vowel：作废本元音全部条目，从基准条重新开始', async () => {
    const { scope, calibration } = await openWithPending()
    decideMock.mockResolvedValue({ data: sessionView({ nextTask: { kind: 'vowel', vowel: 'i', ordinal: 1 } }) })
    const ok = await calibration.decide('discard_vowel')
    expect(ok).toBe(true)
    expect(decideMock).toHaveBeenCalledWith('cal_test', 'discard_vowel')
    expect(calibration.currentTask.value?.ordinal).toBe(1)
    expect(calibration.notice.value).toContain('作废')
    scope.stop()
  })

  it('decide 网络失败：进入 failed', async () => {
    const { scope, calibration } = await openWithPending()
    decideMock.mockRejectedValue(new Error('network'))
    const ok = await calibration.decide('adopt')
    expect(ok).toBe(false)
    expect(calibration.phase.value).toBe('failed')
    scope.stop()
  })
})

describe('useCalibration：最终计算', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    uploadAudioMock.mockReset().mockResolvedValue({ data: { audioId: 'au_1' } })
    createSessionMock.mockReset().mockResolvedValue({ data: sessionView() })
    getSessionMock.mockReset()
    submitTakeMock.mockReset()
    decideMock.mockReset()
    completeSessionMock.mockReset()
    contextMock.mockReset().mockResolvedValue({
      data: { authenticated: true, username: 't', calibration: { status: 'personal' } },
    })
  })

  it('任务齐备：自动 complete → 轮询至 done → 刷新 context', async () => {
    const { scope, calibration, recorder, contextStore } = setup()
    const doneSession = sessionView({
      status: 'completed',
      calcState: 'done',
      nextTask: null,
      passageAccepted: true,
      result: { ok: true, pitchRange: { fLo: 110, fHi: 250 }, rangeSnapshotId: 'prs_1' },
    })
    await calibration.openSession()
    withBlob(recorder)
    // 最后一条（短文）验收通过 → nextTask 为空 → 自动发起最终计算
    submitTakeMock.mockResolvedValue({
      data: { outcome: 'accepted', session: sessionView({ nextTask: null, passageAccepted: true }) },
    })
    completeSessionMock.mockResolvedValue({ data: doneSession })
    const ok = await calibration.submit()
    expect(ok).toBe(true)
    expect(completeSessionMock).toHaveBeenCalledWith('cal_test')
    expect(calibration.phase.value).toBe('success')
    expect(calibration.result.value?.pitchRange.fHi).toBe(250)
    expect(contextStore.context.calibration.status).toBe('personal')
    scope.stop()
  })

  it('计算失败：停留 computing 可重试（requestCompletion）', async () => {
    const { scope, calibration, recorder } = setup()
    await calibration.openSession()
    withBlob(recorder)
    submitTakeMock.mockResolvedValue({
      data: { outcome: 'accepted', session: sessionView({ nextTask: null, passageAccepted: true }) },
    })
    completeSessionMock.mockResolvedValue({
      data: sessionView({ calcState: 'processing', nextTask: null, passageAccepted: true }),
    })
    getSessionMock.mockResolvedValue({
      data: sessionView({ calcState: 'failed', nextTask: null, passageAccepted: true, lastError: 'boom' }),
    })
    const ok = await calibration.submit()
    expect(ok).toBe(false)
    expect(calibration.phase.value).toBe('computing')

    // 手动重试：完成
    completeSessionMock.mockResolvedValue({
      data: sessionView({
        status: 'completed', calcState: 'done', nextTask: null, passageAccepted: true,
        result: { ok: true, pitchRange: { fLo: 110, fHi: 250 } },
      }),
    })
    const retried = await calibration.requestCompletion()
    expect(retried).toBe(true)
    expect(calibration.phase.value).toBe('success')
    scope.stop()
  })

  it('上传网络失败：保留 blob 回到 recorded 可重试', async () => {
    const { scope, calibration, recorder } = setup()
    await calibration.openSession()
    withBlob(recorder)
    uploadAudioMock.mockRejectedValue(new Error('network'))
    const ok = await calibration.submit()
    expect(ok).toBe(false)
    expect(calibration.phase.value).toBe('recorded')
    expect(recorder.blob).not.toBeNull()
    scope.stop()
  })
})
