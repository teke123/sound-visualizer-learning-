/**
 * API DTO 类型 · 生成类型转发层
 * ---------------------------------------------------------------------------
 * 后端 OpenAPI 为契约真源（backend/app/api/schemas.py → /openapi.json），
 * openapi-typescript 生成 ./schema.d.ts，本文件仅做同名转发，保持全部消费方
 * import 路径不变（唯一接缝）。后端契约变更后执行：
 *   npm run api:dump && npm run api:types
 * 并提交 openapi.json 与 schema.d.ts（漂移比对锚点，npm run api:check 校验）。
 * 少数请求侧类型与 Envelope 保留手写（生成产物为宽松 object，收窄以保类型安全）。
 */

import type { components } from './schema'

type Schemas = components['schemas']

/* ---------------------------------- 通用 ---------------------------------- */

/** 统一响应体（client.ts 自行解析，不依赖生成的 Envelope_X_） */
export interface Envelope<T> {
  code: string
  message: string
  data: T
  requestId: string
  nextStep?: string
}

// 字面量联合从生成组件派生，避免手写漂移
export type CalibrationStatus = Schemas['PitchCalibrationInfo']['status']

/* ------------------------------- me/context ------------------------------- */

export type MeContext = Schemas['MeContext']

/* --------------------------------- 关卡 ----------------------------------- */

export type LevelSummary = Schemas['LevelSummary']
export type LevelSkeleton = Schemas['LevelSkeleton']
export type ConfusablePair = Schemas['ConfusablePair']
export type LevelsResponse = Schemas['LevelsResponse']
export type LevelNav = Schemas['LevelNav']
export type Articulation = Schemas['Articulation']
export type ArticulationMedia = Schemas['ArticulationMedia']
export type DemoItem = Schemas['DemoItem']
export type QuizQuestion = Schemas['QuizQuestion']
export type Professional = Schemas['Professional']
export type LevelPhonology = Schemas['LevelPhonology']
export type LevelDetail = Schemas['LevelDetail']

/** 全音素发音媒体库（发音库详情侧栏）：单声母/韵母的构形媒体条目 */
export type PhonemeArticulationEntry = Schemas['PhonemeArticulationEntry']
export type PhonemeArticulationResponse = Schemas['PhonemeArticulationResponse']

/* --------------------------------- 搜索 ----------------------------------- */

export type SearchResponse = Schemas['SearchResponse']

/* --------------------------------- 文章 ----------------------------------- */

export type ArticleCategory = Schemas['ArticleCategory']
export type ArticleCategoriesResponse = Schemas['ArticleCategoriesResponse']
export type ArticleSummary = Schemas['ArticleSummary']
export type ArticlesResponse = Schemas['ArticlesResponse']
export type ArticleDetail = Schemas['ArticleDetail']

/* --------------------------------- 音频 ----------------------------------- */

export type AudioPurpose = 'recording' | 'calibration'
export type AudioUploadResponse = Schemas['AudioUploadResponse']
export type F0Response = Schemas['F0Response']
export type FormantsResponse = Schemas['FormantsResponse']
export type VoiceQualityResponse = Schemas['VoiceQualityResponse']

/* --------------------------------- 标定 ----------------------------------- */

export type PitchCalibrationInfo = Schemas['PitchCalibrationInfo']
export type VowelTaskConfig = Schemas['VowelTaskConfig']
export type CalibrationOkResult = Schemas['CalibrationOkResult']
export type CalibrationNextTask = Schemas['CalibrationNextTask']
export type CalibrationTakeView = Schemas['CalibrationTakeView']
export type CalibrationVowelProgress = Schemas['CalibrationVowelProgress']
export type CalibrationSessionView = Schemas['CalibrationSessionView']
export type CalibrationTakeOutcome = Schemas['CalibrationTakeOutcome']
export type CalibrationTakeMeasurement = Schemas['CalibrationTakeMeasurement']
export type CalibrationAnchorDispersion = Schemas['CalibrationAnchorDispersion']
export type CalibrationPendingTake = Schemas['CalibrationPendingTake']
export type CalibrationDecisionBody = Schemas['CalibrationDecisionBody']
export type VowelSpaceGlobalStats = Schemas['VowelSpaceGlobalStats']

/* -------------------------------- 录音与结果 ------------------------------- */

export type RecordingError = Schemas['RecordingError']
export type RecordingDTO = Schemas['RecordingDTO']
export type QualitySignal = Schemas['QualitySignal']
export type QualityReading = Schemas['QualityReading']
export type Quality = Schemas['Quality']
export type Phenomenon = Schemas['Phenomenon']
export type FourStep = Schemas['FourStep']
export type CurveFrame = Schemas['CurveFrame']
export type ComparisonPoint = Schemas['ComparisonPoint']
export type CurveQuality = Schemas['CurveQuality']
export type SyllableCurveSide = Schemas['SyllableCurveSide']
export type CurveRange = Schemas['CurveRange']
export type CurveSegment = Schemas['CurveSegment']
export type ReferenceBandSegment = Schemas['ReferenceBandSegment']
export type ReferenceBand = Schemas['ReferenceBand']
export type ResultCurve = Schemas['ResultCurve']
export type FormantRaw = Schemas['FormantRaw']
export type FormantUser = Schemas['FormantUser']
export type FormantRegion = Schemas['FormantRegion']
export type FormantTrajectoryPoint = Schemas['FormantTrajectoryPoint']
export type FormantTrajectory = Schemas['FormantTrajectory']
export type ResultFormants = Schemas['ResultFormants']
export type FormantTrajectoryFrame = Schemas['FormantTrajectoryFrame']
export type FormantTrajectoryResponse = Schemas['FormantTrajectoryResponse']
export type VotSpan = Schemas['VotSpan']
export type ResultVot = Schemas['ResultVot']
export type ScoreBreakdown = Schemas['ScoreBreakdown']
export type AssessmentResult = Schemas['AssessmentResult']
export type PronunciationAdviceResult = Schemas['PronunciationAdviceResult']
export type RecordingWithResult = Schemas['RecordingWithResult']
export type RecordingSubmitResponse = Schemas['RecordingWithResult']
export type RecordingDeleted = Schemas['RecordingDeleted']

/* ------------------------------ 档案与进度 -------------------------------- */

export type ArchiveRecordingSummary = Schemas['ArchiveRecordingSummary']
export type ArchiveListResponse = Schemas['ArchiveListResponse']
export type ClearArchiveResponse = Schemas['ClearArchiveResponse']

export type ProgressLevel = Schemas['ProgressLevel']
export type QuizAnswerBody = Schemas['QuizAnswerBody']
export type QuizAnswerResult = Schemas['QuizAnswerResult']
export type QuizProgress = Schemas['QuizProgress']
export type MeProgress = Schemas['MeProgress']

/* -------------------------------- 账号 ------------------------------------ */

export type RegisterResponse = Schemas['RegisterResponse']
export type ProfileResponse = Schemas['ProfileResponse']
export type AuthLoginResponse = Schemas['AuthLoginResponse']
export type LoggedOutResponse = Schemas['LoggedOutResponse']
export type DeletedResponse = Schemas['DeletedResponse']

/** 请求负载：生成的 FeedbackBody.type 为宽松 string，此处收窄以约束构造侧 */
export interface FeedbackPayload {
  sourcePage?: string
  type: 'clarity' | 'result_match' | 'content_error' | 'wish_more'
  content?: string
  articleSlug?: string
  levelId?: string
  recordingId?: string
  /** 纠错子类型（text / audio / image / subtitle） */
  subtype?: 'text' | 'audio' | 'image' | 'subtitle'
  /** 结果感受评分：符合 = 1，不符合 = 0 */
  rating?: number
}

export type FeedbackResponse = Schemas['FeedbackResponse']
/** 愿望与反馈共用一张表（kind='wish'），提交 /feedback/wishes 返回 FeedbackResponse */
export type WishResponse = FeedbackResponse
