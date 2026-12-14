"""公开 API 响应模型（OpenAPI 契约真源）。

- 路由直返 JSONResponse，response_model 仅用于生成 OpenAPI 文档（零运行时行为）；
- 字段口径与实际响应对齐，可空性按真实行为声明；
- 前端经 openapi-typescript 从 /openapi.json 生成 TS 类型，CI 比对漂移。
"""
from __future__ import annotations

from typing import Annotated, Any, Dict, Generic, List, Literal, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Envelope(BaseModel, Generic[T]):
    code: str = "OK"
    message: str = "ok"
    data: T
    requestId: Optional[str] = None
    nextStep: Optional[str] = None


# ------------------------------ 通用与 context ------------------------------

class HealthData(BaseModel):
    status: str
    service: str
    env: str


class CalibrationInfo(BaseModel):
    status: Literal["none", "personal"]


class MeContext(BaseModel):
    authenticated: bool
    accountId: Optional[str] = None
    username: Optional[str] = None
    dialectBackground: Optional[str] = None
    gender: Optional[str] = None
    calibration: CalibrationInfo
    nextLevelId: Optional[str] = None


# --------------------------------- 关卡 -------------------------------------

LearningAudience = Literal["exam", "workplace"]

# 六区学习分区（第 6 区易混专项由 confusablePairs 聚合，不落在关卡上）
LevelZone = Literal["tone", "vowel", "initial", "final", "syllable"]
# 关卡形态：standard = 学习 + 录音检测一体；listening = 听辨型（只听不说，quizzes 主导）
LevelMode = Literal["standard", "listening"]


class LevelSummary(BaseModel):
    id: str
    order: int
    layer: Literal["vowel", "final", "initial", "syllable"]
    zone: LevelZone
    type: str
    targetSound: str
    pinyin: str
    representativeChar: Optional[str] = None
    title: str
    phonology: Optional["LevelPhonology"] = None
    demoMediaId: Optional[str] = None
    availability: Literal["open", "closed"]


class LevelSkeleton(BaseModel):
    id: str
    order: int
    layer: Literal["vowel", "final", "initial", "syllable"]
    zone: LevelZone
    targetSound: str
    availability: Literal["closed"]


class ConfusablePair(BaseModel):
    a: str
    b: str


class LevelsResponse(BaseModel):
    levels: List[LevelSummary]
    # 未开放但 skeleton_public 的关卡骨架；空列表时后端可能省略这两个键
    skeleton: List[LevelSkeleton] = []
    confusablePairs: List[ConfusablePair] = []


class LevelNav(BaseModel):
    prev: Optional[str] = None
    next: Optional[str] = None
    confusables: Optional[List[str]] = None


class ArticulationMedia(BaseModel):
    mediaId: str
    kind: Literal["image", "animation", "video"]
    altText: str
    # 交互动画由前端内置组件渲染（如 vtl-sequence 构音动画序列）；
    # 缺省时按静态图/视频直出。媒体资产本身仍是该动画的规范存档。
    component: Optional[str] = None


class Articulation(BaseModel):
    media: Optional[List[ArticulationMedia]] = None


class PhonemeArticulationEntry(BaseModel):
    """全音素发音媒体条目（发音库详情侧栏）：单声母/韵母的构形媒体列表。

    mediaId 为 vtl-pose:/vtl-syllable: 前缀载荷键（前端交互组件按载荷取烘焙数据），
    不指向媒体资产；soundKey 与前端音系表（mandarin.ts）键名一致。
    """
    soundType: Literal["initial", "final"]
    soundKey: str
    media: List[ArticulationMedia]


class PhonemeArticulationResponse(BaseModel):
    entries: List[PhonemeArticulationEntry]


class DemoItem(BaseModel):
    mediaId: str
    speed: Literal["normal", "slow"]
    voice: Optional[str] = None


class QuizOption(BaseModel):
    text: str
    mediaId: Optional[str] = None


class QuizQuestion(BaseModel):
    id: str
    stimulusMediaId: str
    prompt: str
    options: List[QuizOption]
    answerIndex: int
    explanation: Optional[str] = None


class Professional(BaseModel):
    description: str


class LevelPhonology(BaseModel):
    """关卡语音学描述段（可选，内容未填写时不下发）。"""
    ipa: Optional[str] = None                                    # 国际音标，如 "ʈʂ", "ᴀ", "ma˥"
    kind: Optional[Literal["initial", "final", "syllable", "tone"]] = None
    initial: Optional[str] = None                                # 声母键，如 "zh", "b", ""
    final: Optional[str] = None                                  # 韵母键，如 "a", "ang", "iou"
    tones: Optional[List[int]] = None                            # 覆盖声调，如 [1, 2, 3, 4]
    place: Optional[str] = None                                  # 发音部位（双唇/唇齿/舌尖前/舌尖中/舌尖后/舌面/舌根）
    manner: Optional[str] = None                                 # 发音方法（塞音/塞擦音/擦音/鼻音/边音）
    aspiration: Optional[Literal["aspirated", "unaspirated", "none"]] = None
    voicing: Optional[Literal["voiceless", "voiced"]] = None
    hu: Optional[Literal["kaikou", "qichi", "hekou", "cuokou"]] = None
    finalStructure: Optional[Literal["simple", "compound", "front_nasal", "back_nasal", "special"]] = None


class DetectionTask(BaseModel):
    promptText: str
    sampleMediaId: Optional[str] = None
    allowedMetrics: List[str]


class LevelDetail(BaseModel):
    id: str
    order: int
    layer: Literal["vowel", "final", "initial", "syllable"]
    zone: LevelZone
    # 关卡形态：listening 为听辨型关卡（只听不说），无录音检测区
    mode: LevelMode = "standard"
    type: str
    targetSound: str
    pinyin: str
    representativeChar: Optional[str] = None
    title: str
    tags: Optional[List[str]] = None
    phonology: Optional[LevelPhonology] = None
    nav: Optional[LevelNav] = None
    articulation: Optional[Articulation] = None
    demos: Optional[List[DemoItem]] = None
    quizzes: Optional[List[QuizQuestion]] = None
    practice: Optional[List[str]] = None
    professional: Optional[Professional] = None
    detection: Optional[DetectionTask] = None
    # 关卡目标音的六人五度离散带（保存时随 standardCurve 计算并入库，读时原样下发）
    referenceBand: Optional[ReferenceBand] = None


# --------------------------------- 搜索 -------------------------------------

class SearchResponse(BaseModel):
    results: List[LevelSummary]
    near: List[LevelSummary] = []
    query: Optional[str] = None


# --------------------------------- 文章 -------------------------------------

class ArticleCategory(BaseModel):
    id: int
    name: str


class ArticleCategoriesResponse(BaseModel):
    categories: List[ArticleCategory]


class ArticleSummary(BaseModel):
    slug: str
    title: str
    category: str
    summary: Optional[str] = None
    demoMediaId: Optional[str] = None
    relatedLevelIds: Optional[List[str]] = None


class ArticlesResponse(BaseModel):
    articles: List[ArticleSummary]


class ArticleReference(BaseModel):
    title: str
    source: str
    license: str


class ArticlePracticeItem(BaseModel):
    title: str
    instruction: str


class RelatedLevel(BaseModel):
    levelId: str
    available: bool


class ArticleDemo(BaseModel):
    mediaId: str
    text: Optional[str] = None


class ArticleDetail(BaseModel):
    slug: str
    title: str
    category: str
    summary: Optional[str] = None
    markdown: str
    demo: Optional[ArticleDemo] = None
    practice: Optional[List[ArticlePracticeItem]] = None
    references: Optional[List[ArticleReference]] = None
    relatedLevels: Optional[List[RelatedLevel]] = None


# ------------------------------ 音频与标定 ----------------------------------

class AudioUploadResponse(BaseModel):
    audioId: str
    duration: float
    format: str


class F0Frame(BaseModel):
    t: float
    hz: Optional[float] = None


class F0Response(BaseModel):
    algorithmVersion: str
    hopMs: int
    frames: List[F0Frame]
    voicedRanges: Optional[List[List[float]]] = None
    voicedRatio: Optional[float] = None


class SwiftF0Response(BaseModel):
    """SwiftF0 基频轨迹（与 Praat 管线并行的第二提取器，口径同 VoxFigura）。"""
    algorithmVersion: str
    model: str                      # "SwiftF0"
    hopMs: int                      # 20（50 Hz 帧率）
    rangeHz: List[float]            # 模型原生频率范围 [46.875, 2093.75]
    frames: List[F0Frame]
    voicedRanges: Optional[List[List[float]]] = None
    voicedRatio: Optional[float] = None
    jumpDensity: Optional[float] = None
    reliable: Optional[bool] = None
    note: Optional[str] = None


class FormantFrame(BaseModel):
    t: float
    f1: Optional[float] = None
    f2: Optional[float] = None
    f3: Optional[float] = None
    f4: Optional[float] = None
    b1: Optional[float] = None   # 共振峰带宽（Hz）；未定义或取值不合理时为 null
    b2: Optional[float] = None
    b3: Optional[float] = None
    b4: Optional[float] = None


class FormantsResponse(BaseModel):
    algorithmVersion: str
    frames: Optional[List[FormantFrame]] = None
    vowelSegments: Optional[List[List[float]]] = None  # 每段 [start, end] 秒


class FormantTrajectoryFrame(BaseModel):
    """共振峰轨迹单帧（保留真实时间戳，时间归一化由前端做）。"""
    t: float
    f1Hz: float
    f2Hz: float
    f3Hz: Optional[float] = None   # 高于 f2Hz 才给出（抑制跟踪串线）
    f4Hz: Optional[float] = None   # 高于 max(f2Hz, f3Hz) 才给出


class FormantTrajectoryResponse(BaseModel):
    algorithmVersion: str
    frames: List[Optional[FormantTrajectoryFrame]]   # 无声/无效帧为 null 占位


class VoiceQualityMarker(BaseModel):
    """叠加平均谱上的谐波标记位置。"""
    key: str          # H1 | H2 | H4 | A1 | A2 | A3
    freqHz: float
    db: float


class VoiceQualityFormants(BaseModel):
    """谐波差校正所用的共振峰口径（Hz）。"""
    f1: Optional[float] = None
    b1: Optional[float] = None
    f2: Optional[float] = None
    b2: Optional[float] = None
    f3: Optional[float] = None
    b3: Optional[float] = None
    source: str       # measured（Burg 实测中位数）


class VoiceQualityResponse(BaseModel):
    """发声质量五指标（CPP / HNR / H1*−H2* / H1*−A1* / 谱倾斜）与所用参数。"""
    algorithmVersion: str
    windowMs: float
    hopMs: float
    nfft: int
    binHz: float
    startSec: float
    endSec: float
    durationSec: Optional[float] = None
    evaluatedFrames: int
    voicedFrames: int
    f0MedianHz: Optional[float] = None
    cppDb: Optional[float] = None
    hnrDb: Optional[float] = None
    h1StarMinusH2StarDb: Optional[float] = None
    h1StarMinusA1StarDb: Optional[float] = None
    spectralTiltDbPerKhz: Optional[float] = None
    markers: List[VoiceQualityMarker] = []
    formants: Optional[VoiceQualityFormants] = None


class PitchRange(BaseModel):
    fLo: float
    fHi: float


class VowelTaskConfig(BaseModel):
    """标定任务配置：边缘元音展示文字与目标条数（个人标定流程改造方案）。"""
    key: str
    displayText: str
    pinyin: str
    ipa: str
    targetTakes: int


class VowelSpaceGlobalStats(BaseModel):
    """个人元音空间全局统计：四锚点等权的各共振峰 μ/σ（Hz）。"""
    mean1: float
    std1: float
    mean2: float
    std2: float
    mean3: float
    std3: float
    mean4: float
    std4: float


class PitchCalibrationInfo(BaseModel):
    text: str
    textVersion: str
    status: Literal["none", "personal"]
    pitchRange: Optional[PitchRange] = None
    vowelSpaceReady: Optional[bool] = None
    vowelSpaceGlobal: Optional[VowelSpaceGlobalStats] = None
    updatedAt: Optional[str] = None
    vowelTasks: Optional[List[VowelTaskConfig]] = None


class CalibrationOkResult(BaseModel):
    ok: bool
    status: Literal["personal"]
    pitchRange: PitchRange
    vowelSpaceReady: bool
    rangeSnapshotId: Optional[str] = None
    updatedAt: Optional[str] = None


class CalibrationSignalCheckAdvice(BaseModel):
    advice: Optional[str] = None


class CalibrationFailSignal(BaseModel):
    verdict: Optional[Literal["fail"]] = None
    volume: Optional[CalibrationSignalCheckAdvice] = None
    noise: Optional[CalibrationSignalCheckAdvice] = None
    clipping: Optional[CalibrationSignalCheckAdvice] = None
    duration: Optional[CalibrationSignalCheckAdvice] = None


class CalibrationNextTask(BaseModel):
    kind: Literal["vowel", "pitch"]
    vowel: Optional[str] = None
    ordinal: Optional[int] = None
    pendingDecision: Optional[bool] = None   # 该元音有待决断条目，先决断再录音


class CalibrationTakeView(BaseModel):
    audioId: str
    kind: Literal["vowel", "pitch"]
    vowel: Optional[str] = None
    ordinal: int
    status: Literal["accepted", "replaced", "pending"]
    measurements: Dict[str, Any]
    createdAt: Optional[str] = None


class CalibrationTakeMeasurement(BaseModel):
    """已采纳条目的测量摘要（会话进度视图）。"""
    f1: float
    f2: float
    f3: float
    f4: float
    stability: float
    ordinal: int


class CalibrationAnchorDispersion(BaseModel):
    """锚点条间离散度：有效条目两两 F1/F2 相对差的分布（把自然波动量化为可见量）。"""
    nEffective: int
    f1P50: float
    f1Max: float
    f2P50: float
    f2Max: float


class CalibrationVowelProgress(VowelTaskConfig):
    acceptedTakes: int
    done: bool
    takes: List[CalibrationTakeMeasurement]
    f1Median: Optional[float] = None    # 有效条目跨条中位数（≥1 条时）
    f2Median: Optional[float] = None
    dispersion: Optional[CalibrationAnchorDispersion] = None   # ≥2 条时


class CalibrationPendingTake(BaseModel):
    """待人工决断的条目：附与已采纳条目中位数的比对数值。"""
    vowel: str
    take: CalibrationTakeView
    medianF1: float
    medianF2: float
    f1Diff: float
    f2Diff: float


class CalibrationSessionView(BaseModel):
    sessionId: str
    textVersion: str
    passageText: str
    status: Literal["active", "completed"]
    calcState: Literal["idle", "processing", "done", "failed"]
    lastError: Optional[str] = None
    vowels: List[CalibrationVowelProgress]
    passageAccepted: bool
    nextTask: Optional[CalibrationNextTask] = None
    takes: List[CalibrationTakeView]
    pendingTake: Optional[CalibrationPendingTake] = None
    result: Optional[CalibrationOkResult] = None


class CalibrationTakeOutcome(BaseModel):
    outcome: Literal["accepted", "retry_take", "additional_take_required", "pending_decision"]
    reason: Optional[str] = None
    signal: Optional[CalibrationFailSignal] = None
    take: Optional[CalibrationTakeView] = None
    medianF1: Optional[float] = None    # pending_decision：与已采纳中位数的比对数值
    medianF2: Optional[float] = None
    f1Diff: Optional[float] = None
    f2Diff: Optional[float] = None
    session: CalibrationSessionView


class CalibrationDecisionBody(BaseModel):
    """pending 条目的人工决断：adopt 采纳 / reject 重录 / discard_vowel 作废本元音全部。"""
    action: Literal["adopt", "reject", "discard_vowel"]


# ------------------------------- 录音与结果 ---------------------------------

class RecordingError(BaseModel):
    code: str
    retryable: bool


class RecordingDTO(BaseModel):
    recordingId: str
    audioId: str
    levelId: str
    status: Literal["processing", "completed", "failed"]
    stage: Optional[Literal["queued", "analyzing", "scoring", "finalizing"]] = None
    error: Optional[RecordingError] = None
    createdAt: Optional[str] = None


class VolumeCheck(BaseModel):
    dbfs: Optional[float] = None
    pass_: Optional[bool] = Field(None, alias="pass")
    advice: Optional[str] = None


class NoiseCheck(BaseModel):
    snrDb: Optional[float] = None
    pass_: Optional[bool] = Field(None, alias="pass")
    advice: Optional[str] = None


class ClippingCheck(BaseModel):
    ratio: Optional[float] = None
    pass_: Optional[bool] = Field(None, alias="pass")
    advice: Optional[str] = None


class DurationCheck(BaseModel):
    valueSec: Optional[float] = None
    expectedSec: Optional[float] = None
    pass_: Optional[bool] = Field(None, alias="pass")
    advice: Optional[str] = None


class BandwidthCheck(BaseModel):
    """频带截断（蓝牙 HFP 窄带识别）：cutoffHz 为语音谱的有效上边界。"""
    cutoffHz: Optional[float] = None
    pass_: Optional[bool] = Field(None, alias="pass")
    advice: Optional[str] = None


class QualitySignal(BaseModel):
    verdict: Optional[Literal["pass", "fail"]] = None
    volume: Optional[VolumeCheck] = None
    noise: Optional[NoiseCheck] = None
    clipping: Optional[ClippingCheck] = None
    duration: Optional[DurationCheck] = None
    bandwidth: Optional[BandwidthCheck] = None


class QualityReading(BaseModel):
    missing: Optional[List[str]] = None
    extra: Optional[List[str]] = None
    repeated: Optional[List[str]] = None
    replaced: Optional[List[str]] = None
    disordered: Optional[bool] = None
    advice: Optional[str] = None


class Quality(BaseModel):
    """录音质量提示（FR-1301）：仅作辅助提示，不拦截评分与可视化。"""
    signal: Optional[QualitySignal] = None
    reading: Optional[QualityReading] = None
    advice: Optional[str] = None


class PhenomenonPosition(BaseModel):
    syllableIndex: Optional[int] = None
    part: str


class Phenomenon(BaseModel):
    tag: str
    syllable: Optional[str] = None
    position: Optional[PhenomenonPosition] = None
    description: str


class FourStep(BaseModel):
    phenomenon: str
    possibleCause: str
    cue: str
    practice: str
    wordingSource: str


class CurveFrame(BaseModel):
    """原生 10ms 网格绘图帧。"""
    t: float
    hz: Optional[float] = None
    degree: Optional[float] = None
    confidence: float = 0.0
    source: Optional[str] = None
    intensityDb: Optional[float] = None


class ComparisonPoint(BaseModel):
    u: float
    hz: Optional[float] = None
    degree: Optional[float] = None
    confidence: float = 0.0
    source: Optional[str] = None


class CurveFeaturePoint(BaseModel):
    u: Optional[float] = None
    degree: Optional[float] = None
    kind: Optional[str] = None


class CurveQuality(BaseModel):
    validFrames: int
    coverage: float
    jumpDensity: float
    canDiagnose: bool


class SyllableCurveSide(BaseModel):
    """单音节单侧曲线：绘图帧 + 分析区间 + 21 点比较序列 + 调值 + 质量。"""
    frames: Optional[List[CurveFrame]] = None
    t0: Optional[float] = None
    t1: Optional[float] = None
    analysisStart: Optional[float] = None
    analysisEnd: Optional[float] = None
    duration: Optional[float] = None
    analysisDuration: Optional[float] = None
    comparisonPoints: Optional[List[ComparisonPoint]] = None
    chao: Optional[str] = None
    shape: Optional[str] = None
    featurePoints: Optional[dict] = None
    quality: Optional[CurveQuality] = None


class CurveRange(BaseModel):
    fLo: Optional[float] = None
    fHi: Optional[float] = None


class ReferenceBandSegment(BaseModel):
    """单音节的六人五度离散带：逐比较点（u = 序号/(points-1)）的统计。
    count < 2 的点 mean/sd 为 null（断口保持断开）。"""
    mean: Optional[List[Optional[float]]] = None
    sd: Optional[List[Optional[float]]] = None
    count: Optional[List[int]] = None


class ReferenceBand(BaseModel):
    """六位参考发音人同文朗读的五度离散带（各自音域锚定、均值 ±1 总体标准差）。"""
    kind: Optional[str] = None
    points: Optional[int] = None
    segments: Optional[List[ReferenceBandSegment]] = None


class CurveSegment(BaseModel):
    syllable: Optional[str] = None
    toneValue: Optional[float] = None
    user: Optional[SyllableCurveSide] = None
    reference: Optional[SyllableCurveSide] = None


class ResultCurve(BaseModel):
    status: Literal["ok", "not_available"]
    scale: Optional[str] = None
    algorithmVersion: Optional[str] = None
    segments: Optional[List[CurveSegment]] = None
    rangeSnapshotId: Optional[str] = None
    userRange: Optional[CurveRange] = None
    referenceRange: Optional[CurveRange] = None
    referenceBand: Optional[ReferenceBand] = None
    sampleMediaId: Optional[str] = None
    note: Optional[str] = None


class FormantRaw(BaseModel):
    f1Mean: Optional[float] = None
    f2Mean: Optional[float] = None


class FormantUser(BaseModel):
    f1: Optional[float] = None
    f2: Optional[float] = None
    raw: Optional[FormantRaw] = None


class FormantRegion(BaseModel):
    vowel: Optional[str] = None
    center: Optional[List[float]] = None
    points: Optional[List[List[float]]] = None   # 参考区置信椭圆顶点（67% 覆盖率，z 空间）


class FormantTrajectoryPoint(BaseModel):
    """韵母区间内等时进度采样点：z 为锚点口径 Lobanov 分数（横轴 F2 z、纵轴 F1 z）。

    测量缺失的帧为 null（前端断线，不插值）；f1Hz/f2Hz 为同点原始共振峰（Hz 附注）。"""
    t: float                                     # 韵母区间内等时进度 0–1（时间升序）
    f1: Optional[float] = None
    f2: Optional[float] = None
    f1Hz: Optional[float] = None
    f2Hz: Optional[float] = None


class FormantTrajectory(BaseModel):
    """滑动轨迹点列（复合韵母）：用户侧为本次录音韵母区间的等时采样（个人 z 空间），
    参考侧为示范发音人基线均值轨迹（参考 z 空间）。轨迹语义，不是稳态参考区椭圆。"""
    vowel: Optional[str] = None
    points: List[FormantTrajectoryPoint] = Field(default_factory=list)


class ResultFormants(BaseModel):
    status: Literal["ok", "not_available"]
    space: Optional[str] = None
    user: Optional[FormantUser] = None
    userTrajectory: Optional[FormantTrajectory] = None
    referenceRegion: Optional[FormantRegion] = None
    referenceTrajectory: Optional[FormantTrajectory] = None
    deviation: Optional[float] = None
    note: Optional[str] = None


class VotSpan(BaseModel):
    """单侧送气段时段：清辅音起始 → 嗓音起始（FR-1005）。"""
    onsetSec: float                    # 爆破/摩擦噪声起点（秒）
    voicingOnsetSec: float             # 嗓音起始（秒）
    votMs: float                       # VOT = 嗓音起始 − 清辅音起始（毫秒）


class ResultVot(BaseModel):
    status: Literal["ok", "not_available"]
    targetSound: Optional[str] = None
    aspiration: Optional[Literal["aspirated", "unaspirated", "fricative", "voiced"]] = None
    user: Optional[VotSpan] = None
    reference: Optional[VotSpan] = None
    referenceMediaId: Optional[str] = None   # 参考示范音频（前端拉取波形用）
    note: Optional[str] = None


class ScoreBreakdown(BaseModel):
    """分数拆分：分项为讯飞卷面分——phone 为声韵分（讯飞不区分声母/韵母）、
    tone 为声调分，overall 为整卷总分（次要展示维度）。卷面缺分项时为空。"""
    overall: float
    phone: Optional[float] = None
    tone: Optional[float] = None


class PronunciationImage(BaseModel):
    name: str
    mime_type: Literal["image/png"] = "image/png"
    data_url: str


class PronunciationEvidence(BaseModel):
    status: Literal["ready", "unavailable"]
    reason: Optional[str] = None
    measurements: Optional[dict] = None
    images: List[PronunciationImage] = Field(default_factory=list)
    llm_input: Optional[dict] = None


class PronunciationAdviceTarget(BaseModel):
    index: int
    text: str
    pinyin: str
    part: Literal["initial", "final", "tone"]


class ExplainedPronunciationAdvice(PronunciationAdviceTarget):
    status: Literal["explained"]
    analysis: str
    nextAction: str


class UnassessablePronunciationAdvice(PronunciationAdviceTarget):
    status: Literal["unable_to_assess"]
    reasonCode: Literal["poor_audio", "insufficient_evidence", "conflicting_evidence"]


class PronunciationAdviceResult(BaseModel):
    status: Literal["pending", "ready", "unavailable"]
    items: List[Annotated[ExplainedPronunciationAdvice | UnassessablePronunciationAdvice,
                          Field(discriminator="status")]] = Field(default_factory=list)
    # 四步话术：与建议同一次大模型调用产出，状态独立
    scriptStatus: Literal["pending", "ready", "unavailable"]
    script: Optional[List[FourStep]] = None
    # 对照重录：本条录音提交时指向的上一条录音（对照反馈），普通录音为 null
    followUpOf: Optional[str] = None


class AssessmentResult(BaseModel):
    levelId: str
    providerVersion: str
    algorithmVersion: str
    quality: Quality
    score: Optional[ScoreBreakdown] = None
    phenomena: Optional[List[Phenomenon]] = None
    fourSteps: Optional[List[FourStep]] = None
    curve: Optional[ResultCurve] = None
    formants: Optional[ResultFormants] = None
    vot: Optional[ResultVot] = None
    pronunciationEvidence: Optional[PronunciationEvidence] = None
    # 大模型反馈任务状态：skipped=高分跳过 / pending=生成中 / ready=完成 / unavailable=不可用
    llmStatus: Optional[Literal["pending", "ready", "unavailable", "skipped"]] = None


class RecordingWithResult(BaseModel):
    recording: RecordingDTO
    result: Optional[AssessmentResult] = None


class RecordingDeleted(BaseModel):
    deleted: bool
    alreadyDeleted: Optional[bool] = None


class RecordingOnly(BaseModel):
    """202 PROCESSING 响应负载。"""
    recording: RecordingDTO


class ClearArchiveResponse(BaseModel):
    deleted: int


# ------------------------------ 档案与学习 ----------------------------------

class ArchiveRecordingSummary(BaseModel):
    recordingId: str
    audioId: str
    levelId: str
    createdAt: Optional[str] = None
    verdict: Optional[str] = None
    qualityAdvice: Optional[str] = None
    score: Optional[ScoreBreakdown] = None


class ArchiveListResponse(BaseModel):
    recordings: Optional[List[ArchiveRecordingSummary]] = None
    nextCursor: Optional[str] = None


class QuizProgress(BaseModel):
    answered: int
    correct: int
    total: int
    completionPercent: int


class QuizAnswerBody(BaseModel):
    choiceIndex: int = Field(ge=0, strict=True)


class QuizAnswerResult(BaseModel):
    correct: bool
    progress: QuizProgress


class ProgressLevel(BaseModel):
    levelId: str
    completed: bool
    quizProgress: Optional[QuizProgress] = None


class MeProgress(BaseModel):
    levels: List[ProgressLevel]
    nextLevelId: Optional[str] = None


# -------------------------------- 账号 --------------------------------------

class RegisterResponse(BaseModel):
    accountId: str
    username: str
    dialectBackground: Optional[str] = None
    gender: Optional[str] = None


class ProfileResponse(BaseModel):
    """PATCH /api/me/profile 响应：方言区/母语背景与性别设置结果"""
    accountId: str
    username: str
    dialectBackground: Optional[str] = None
    gender: Optional[str] = None


class LoginContextPartial(BaseModel):
    """login 响应只带部分身份字段；全量以 GET /api/me/context 为准。"""
    authenticated: bool
    accountId: Optional[str] = None
    username: Optional[str] = None


class AuthLoginResponse(BaseModel):
    context: LoginContextPartial


class LoggedOutResponse(BaseModel):
    loggedOut: bool


class DeletedResponse(BaseModel):
    deleted: bool


# -------------------------------- 反馈 --------------------------------------

class FeedbackResponse(BaseModel):
    feedbackId: str
