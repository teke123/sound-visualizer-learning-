/**
 * 对照重录的一次性交接（显式入口触发）：建议区「对照上一轮重录」按钮写入，
 * 下一次录音提交（assessment）读取并随请求携带 followUpOf；关卡不一致时不携带。
 * 普通重录入口（RecorderPanel / LevelLearnSection）清除它，避免残留误带。
 * 纯内存模块：不依赖路由与任何 store，也无持久化；刷新后自然失效。
 */
export interface RetakeContext {
  recordingId: string
  levelId: string
}

let retakeContext: RetakeContext | null = null

export function setRetakeContext(context: RetakeContext | null) {
  retakeContext = context
}

/** 提交时读取：关卡匹配则返回上一条录音 id（并立即失效），否则返回 null。 */
export function consumeRetakeContext(levelId: string): string | null {
  const context = retakeContext
  retakeContext = null
  if (context && context.levelId === levelId) return context.recordingId
  return null
}

export function clearRetakeContext() {
  retakeContext = null
}
