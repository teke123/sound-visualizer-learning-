/**
 * vocalTractRenderer：VTL 声道正中矢状面纯 TypeScript 渲染模块（FR-603 构形内容媒体）。
 *
 * 输入为 VTL 帧格式（schema vtl-animation-sequence-v1 / svs-vtl-mandarin-v1 共用的逐帧几何）：
 * 9 个解剖部件共 115 个顶点的厘米坐标扁平数组（pts，x 正向朝唇、y 正向朝上），
 * 附加下颌位姿（ja/jx）、8 维舌标志点（lm）、鼻咽口面积（nasal_cm2）等。
 *
 * 输出为面朝左的 SVG path `d` 字符串集合：发射时对源坐标做 (-x, -y) 镜像
 * （嘴唇在画面左缘、咽后壁在右缘），画布叠加文字保持正向。
 *
 * 几何构造移植自本项目前期产出 D:\桌面\项目实践声音\articulation-demo\vtl-animation-demo\index.html
 * （离线烘焙演示播放器，源坐标系求解 + 发射层水平镜像，与烘焙脚本口径严格一致）：
 *  - 头部皮肤随下颌联动（绕髁突旋转 + 前伸滑移，按位置权重衰减）；
 *  - 舌腹面沿贝塞尔中线平滑并与口底/门齿软钳制，卷舌曲率由 lm 标志点驱动；
 *  - 软腭/悬雍垂随 nasal_cm2 绘制鼻咽口开合间隙；唇红、门齿遮罩裁剪、气道中心虚线。
 * 配色与描边不在此模块内（纯几何无框架依赖），由 VocalTractScene.vue 接项目主题 CSS 变量。
 */

/** 9 个解剖部件名称（与烘焙数据 parts 顺序一致） */
export const VTL_PARTS = [
  'upper_cover',
  'lower_cover',
  'upper_teeth',
  'lower_teeth',
  'upper_lip',
  'lower_lip',
  'tongue',
  'uvula',
  'epiglottis',
] as const

export type VtlPartName = (typeof VTL_PARTS)[number]

/** 每部件顶点数（合计 115，pts 平铺 230 个数值） */
export const VTL_PART_SIZES = [23, 17, 5, 5, 10, 10, 37, 4, 4] as const

export type Point = [number, number]

/** 渲染所需的逐帧几何（静态构型与动画帧共有字段，结构化兼容两种数据） */
export interface VtlFrameGeometry {
  /** 9 部件 115 顶点厘米坐标扁平数组 [x0, y0, x1, y1, ...] */
  pts: number[]
  /** 下颌开合角（度） */
  ja: number
  /** 下颌前伸量（厘米） */
  jx: number
  /** 8 维舌部关键控制点 [TCX, TCY, TTX, TTY, TBX, TBY, TRX, TRY] */
  lm: number[]
  /** 鼻咽口截面积（cm²），驱动软腭开合间隙 */
  nasal_cm2: number
}

/** 逐部件解包后的顶点轮廓 */
export type VtlContours = Record<VtlPartName, Point[]>

/** 注册头部剪影（public/articulation/registered-head.json） */
export interface RegisteredHead {
  outline: Point[]
  nasal: Point[][]
}

/** 头部准备结果：一次计算、逐帧复用 */
export interface VtlHeadContext {
  /** 皮肤轮廓原始点 */
  outline: Point[]
  /** 鼻腔参考轮廓的静态 path d（闭合多边形并集） */
  nasalPath: string
  /** 面部轮廓地标：颏部/鼻尖在 outline 中的索引 */
  marks: { chin: number; nose: number }
}

/** 一帧的完整 SVG 路径集合（发射坐标已镜像为嘴唇朝左） */
export interface VocalTractPaths {
  /** 头部剪影（含下颌联动皮肤），闭合 */
  headOutline: string
  /** 面部下缘/上缘描边线 */
  faceBelow: string
  faceAbove: string
  /** 口腔外环境遮罩路径（mask 用，闭合） */
  oralEnv: string
  /** 舌体限制在牙齿之外/组织之内的裁剪路径 */
  tongueOutsideTeethClip: string
  tongueTissueClip: string
  dentalClip: string
  /** 声道前后壁 4 段中线（每段渲染 halo + line 双描边） */
  walls: string[]
  tongueFill: string
  /** 舌背中线（阴影宽窄两条共用） */
  tongueDorsal: string
  tongueEdge: string
  upperTeeth: string
  lowerTeeth: string
  /** 上下唇：剖面裁剪路径 + 唇红描边 */
  upperLipClip: string
  upperLipRed: string
  lowerLipClip: string
  lowerLipRed: string
  /** 软腭填色（渐变端点随悬雍垂根部逐帧更新）与外缘 */
  velumFill: string
  velumEdge: string
  velumGradientX1: number
  velumGradientX2: number
  epiglottis: string
  /** 气道中心虚线段（可变段数） */
  airwaySegs: string[]
}

/* ------------------------------ 下颌联动皮肤 ------------------------------ */

/** 髁突（下颌旋转中心，位于剖面外侧的隐藏锚点）与静息下颌角 */
const HINGE: Point = [-6.5, 2.0]
const RESTING_JAW_ANGLE = -3.0

function rotatePt(pt: Point, degrees: number): Point {
  const rad = (degrees * Math.PI) / 180.0
  const c = Math.cos(rad)
  const s = Math.sin(rad)
  const dx = pt[0] - HINGE[0]
  const dy = pt[1] - HINGE[1]
  return [HINGE[0] + c * dx - s * dy, HINGE[1] + s * dx + c * dy]
}

function smoothstep01(t: number): number {
  const u = Math.max(0.0, Math.min(1.0, t))
  return u * u * (3.0 - 2.0 * u)
}

function carryTarget(pos: Point, fromAngle: number, toAngle: number, advanceDelta: number, fraction: number): Point {
  const rest = rotatePt(pos, -fromAngle * fraction)
  return rotatePt([rest[0] + advanceDelta * fraction, rest[1]], toAngle * fraction)
}

/** 皮肤点按位置获得下颌随动权重：颏部/唇部全量随动，颈前与口底逐渐衰减 */
function carrySkin(pt: Point, angle: number, advance: number): Point {
  const share = smoothstep01((-0.55 - pt[1]) / 1.2) * smoothstep01((pt[0] + 0.2) / 3.2)
  if (share === 0.0) return [pt[0], pt[1]]
  return carryTarget(pt, 0.0, angle - RESTING_JAW_ANGLE, advance, share)
}

/* ------------------------------ 曲线工具 ------------------------------ */

function bezier(a: Point, b: Point, c: Point, d: Point, count: number): Point[] {
  const pts: Point[] = []
  for (let i = 1; i < count; i++) {
    const t = i / count
    const u = 1.0 - t
    pts.push([
      u * u * u * a[0] + 3 * u * u * t * b[0] + 3 * u * t * t * c[0] + t * t * t * d[0],
      u * u * u * a[1] + 3 * u * u * t * b[1] + 3 * u * t * t * c[1] + t * t * t * d[1],
    ])
  }
  return pts
}

function unitVec(pFrom: Point, pTo: Point): Point {
  const dx = pTo[0] - pFrom[0]
  const dy = pTo[1] - pFrom[1]
  const len = Math.hypot(dx, dy) || 1.0
  return [dx / len, dy / len]
}

function joinBezier(a: Point, ta: Point, b: Point, tb: Point, count = 10): Point[] {
  const reach = Math.hypot(b[0] - a[0], b[1] - a[1]) / 3.0
  return bezier(a, [a[0] + ta[0] * reach, a[1] + ta[1] * reach], [b[0] - tb[0] * reach, b[1] - tb[1] * reach], b, count)
}

/* ------------------------------ 头部与面部 ------------------------------ */

/** 从头部皮肤轮廓定位唇部前缘：颏部与鼻尖索引 */
function profileLandmarks(contour: Point[]): { chin: number; nose: number } {
  const mouth: number[] = []
  for (let i = 0; i < contour.length; i++) {
    const p = contour[i]!
    if (p[0] > 4.0 && p[1] > -2.3 && p[1] < 0.45) mouth.push(i)
  }
  return { chin: mouth[0]! - 1, nose: mouth[mouth.length - 1]! + 1 }
}

/** 头部剪影一次准备：地标索引 + 鼻腔参考静态路径 */
export function prepareHead(head: RegisteredHead): VtlHeadContext {
  return {
    outline: head.outline,
    nasalPath: head.nasal.map((poly) => svgPath(poly, true)).join(' '),
    marks: profileLandmarks(head.outline),
  }
}

/** 面部轮廓：皮肤随下颌联动，颏部/颈前/鼻梁经贝塞尔与上下唇衔接 */
function faceProfile(
  contour: Point[],
  marks: { chin: number; nose: number },
  c: VtlContours,
  jawAngle: number,
  jawAdvance: number,
) {
  const skin = contour.map((p) => carrySkin(p, jawAngle, jawAdvance))
  const chin = skin[marks.chin]!
  const nose = skin[marks.nose]!
  const upper = c.upper_lip
  const lower = c.lower_lip
  const wall = c.lower_cover.slice(0, 5)
  const hyoid = wall[4]!
  const depth = -40.0

  let upperEnd = upper.length - 1
  let lowerEnd = lower.length - 1
  while (upperEnd > 4 && upper[upperEnd]![1] > nose[1] - 0.3) upperEnd--
  while (lowerEnd > 4 && lower[lowerEnd]![1] < chin[1] + 0.35) lowerEnd--

  let front = -Infinity
  for (const p of wall) if (p[0] > front) front = p[0]
  front += 1.2

  let under = marks.chin
  while (under > 1 && skin[under - 1]![0] > front + 1.5) under--
  const throat: Point = [front, Math.min(hyoid[1] - 0.9, skin[under]![1] - 0.6)]
  const nape = skin[skin.length - 1]!
  const back: Point = [nape[0] + 0.3, nape[1] - 3.0]

  const below: Point[] = [
    [front, depth],
    throat,
    ...joinBezier(throat, [0.0, 1.0], skin[under]!, unitVec(skin[under - 1]!, skin[under]!)),
    ...skin.slice(under, marks.chin + 1),
    ...joinBezier(
      chin,
      unitVec(skin[marks.chin - 1]!, chin),
      lower[lowerEnd]!,
      unitVec(lower[lowerEnd]!, lower[lowerEnd - 1]!),
    ),
    ...lower.slice(0, lowerEnd + 1).slice().reverse(),
  ]

  const above: Point[] = [
    ...upper.slice(0, upperEnd + 1),
    ...joinBezier(upper[upperEnd]!, unitVec(upper[upperEnd - 1]!, upper[upperEnd]!), nose, unitVec(nose, skin[marks.nose + 1]!)),
    ...skin.slice(marks.nose),
    ...joinBezier(nape, unitVec(skin[skin.length - 2]!, nape), back, [0.0, -1.0]),
    back,
    [back[0], depth],
  ]

  return { outline: below.concat(above), below, above, upperEnd, lowerEnd }
}

/** 口腔外环境边界（遮罩用）：上覆盖 → 上唇 → 下唇 → 下覆盖 */
function oralSectionBoundary(c: VtlContours): Point[] {
  return [
    ...c.upper_cover,
    ...c.upper_lip.slice(1, 5),
    ...c.lower_lip.slice(0, 5).slice().reverse(),
    ...c.lower_cover.slice().reverse(),
  ]
}

/* ------------------------------ SVG 路径发射 ------------------------------ */

/** 发射坐标：源厘米坐标镜像为嘴唇朝左 */
function svgPt(p: Point): Point {
  return [-p[0], -p[1]]
}

/** 折线 path（可选闭合），坐标保留 3 位小数 */
export function svgPath(pts: readonly Point[], close = false): string {
  if (!pts || pts.length === 0) return ''
  const segs = new Array<string>(pts.length)
  for (let i = 0; i < pts.length; i++) {
    const [sx, sy] = svgPt(pts[i]!)
    segs[i] = `${sx.toFixed(3)},${sy.toFixed(3)}`
  }
  return 'M' + segs.join('L') + (close ? 'Z' : '')
}

/** 中点二次贝塞尔平滑曲线 path（开放或闭合） */
export function svgCurve(pts: readonly Point[], close = false): string {
  if (!pts || pts.length < 3) return svgPath(pts, close)
  const at = (p: Point) => {
    const [sx, sy] = svgPt(p)
    return `${sx.toFixed(3)},${sy.toFixed(3)}`
  }
  const mid = (a: Point, b: Point) => {
    const [ax, ay] = svgPt(a)
    const [bx, by] = svgPt(b)
    return `${((ax + bx) * 0.5).toFixed(3)},${((ay + by) * 0.5).toFixed(3)}`
  }
  const n = pts.length
  if (close) {
    const segs = [`M${mid(pts[n - 1]!, pts[0]!)}`]
    for (let i = 0; i < n; i++) {
      segs.push(`Q${at(pts[i]!)} ${mid(pts[i]!, pts[(i + 1) % n]!)}`)
    }
    return segs.join('') + 'Z'
  }
  const segs = [`M${at(pts[0]!)}L${mid(pts[0]!, pts[1]!)}`]
  for (let i = 1; i < n - 1; i++) {
    segs.push(`Q${at(pts[i]!)} ${mid(pts[i]!, pts[i + 1]!)}`)
  }
  segs.push(`L${at(pts[n - 1]!)}`)
  return segs.join('')
}

/** 折线圆角化：每条边两端按 0.78/0.22 比例内插 */
function roundedPoly(pts: Point[], close = true): Point[] {
  if (!pts || pts.length < 2) return pts
  const last = pts[pts.length - 1]!
  const openPts =
    close && pts.length > 1 && Math.hypot(pts[0]![0] - last[0], pts[0]![1] - last[1]) < 1e-5 ? pts.slice(0, -1) : pts
  const out: Point[] = []
  const lim = openPts.length - (close ? 0 : 1)
  for (let i = 0; i < lim; i++) {
    const a = openPts[i]!
    const b = openPts[(i + 1) % openPts.length]!
    out.push([0.78 * a[0] + 0.22 * b[0], 0.78 * a[1] + 0.22 * b[1]])
    out.push([0.22 * a[0] + 0.78 * b[0], 0.22 * a[1] + 0.78 * b[1]])
  }
  return close ? out : [openPts[0]!, ...out, openPts[openPts.length - 1]!]
}

/** 折线削角（两轮，用于唇形圆滑） */
function cutCorners(pts: Point[]): Point[] {
  if (!pts || pts.length < 2) return pts
  const out: Point[] = [pts[0]!]
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1]!
    const b = pts[i]!
    out.push([0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]])
    out.push([0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]])
  }
  out.push(pts[pts.length - 1]!)
  return out
}

/** 沿中线扫掠为叶形（基部厚、梢部薄），用于会厌 */
function buildLeaf(pts: Point[], base: number, tip: number): Point[] {
  if (!pts || pts.length < 2) return []
  const left: Point[] = []
  const right: Point[] = []
  const n = pts.length
  for (let i = 0; i < n; i++) {
    const p = pts[i]!
    const a = pts[Math.max(0, i - 1)]!
    const b = pts[Math.min(n - 1, i + 1)]!
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1.0
    const half = base + ((tip - base) * i) / (n - 1)
    const nx = (-(b[1] - a[1]) / len) * half
    const ny = ((b[0] - a[0]) / len) * half
    left.push([p[0] + nx, p[1] + ny])
    right.push([p[0] - nx, p[1] - ny])
  }
  return left.concat(right.reverse())
}

/* ------------------------------ 唇 / 软腭 / 舌 ------------------------------ */

/** 上下唇剖面：以唇缝 y 为界取外侧，两轮削角圆滑；edge 为唇红起点索引 */
export function buildLips(c: VtlContours) {
  const uRaw = c.upper_lip
  const lRaw = c.lower_lip
  const seam = 0.5 * (uRaw[4]![1] + lRaw[4]![1])
  let up = uRaw.slice(1).map((p) => [p[0], Math.max(p[1], seam)] as Point)
  let lo = lRaw.slice(1).map((p) => [p[0], Math.min(p[1], seam)] as Point)
  for (let k = 0; k < 2; k++) {
    up = cutCorners(up)
    lo = cutCorners(lo)
  }
  const edge = Math.round((3 / Math.max(1, uRaw.length - 2)) * (up.length - 1))
  return { upper: up, lower: lo, edge }
}

/** 软腭/悬雍垂：随 nasal_cm2 在咽壁上张开间隙（0 = 完全贴合关闭鼻咽通道） */
export function buildVelum(c: VtlContours, nasalArea: number) {
  const uc = c.upper_cover
  const u = c.uvula
  const area = Math.max(0.0, nasalArea || 0.0)
  const free = uc[9]!
  const root = uc[13]!
  const tip = u[u.length - 1]!
  const a7 = uc[7]!
  const b8 = uc[8]!
  const dy = b8[1] - a7[1] || 1.0
  const wall = a7[0] + ((free[1] + 0.65 - a7[1]) * (b8[0] - a7[0])) / dy
  const clearance = Math.max(0.001, u[0]![0] - wall + 0.001)
  const gap = Math.min((2.0 * area) / (Math.PI * 1.6), clearance)
  const contact: Point = [wall + gap, free[1] + 0.65]

  const ant1: Point = [free[0] * 0.76 + tip[0] * 0.24 + 0.02, free[1] * 0.66 + tip[1] * 0.34]
  const ant2: Point = [free[0] * 0.4 + tip[0] * 0.6 + 0.01, free[1] * 0.28 + tip[1] * 0.72]
  const lower: Point[] = [...uc.slice(9, 14).slice().reverse(), ant1, ant2, tip]
  const back = u.slice(0, -1).slice().reverse()
  const shoulder = back[back.length - 1]!
  const joint: Point = [contact[0], Math.max(contact[1], shoulder[1] + 0.3)]
  const roof: Point[] = []
  for (let i = 1; i <= 20; i++) {
    const first = i <= 6
    const t = first ? i / 6.0 : (i - 6) / 14.0
    const v = 1.0 - t
    const pa = first ? shoulder : joint
    const pb = first ? joint : ([root[0], root[1] + 0.32] as Point)
    const rise = (joint[1] - shoulder[1]) / 3.0
    const pc = first ? ([shoulder[0], shoulder[1] + rise] as Point) : ([joint[0], joint[1] + 0.4] as Point)
    const pd = first ? ([joint[0], joint[1] - rise] as Point) : ([root[0] - 0.65, root[1] + 0.48] as Point)
    roof.push([
      v * v * v * pa[0] + 3 * v * v * t * pc[0] + 3 * v * t * t * pd[0] + t * t * t * pb[0],
      v * v * v * pa[1] + 3 * v * v * t * pc[1] + 3 * v * t * t * pd[1] + t * t * t * pb[1],
    ])
  }
  return {
    profile: lower.concat(back, roof),
    exposed: lower.concat(back),
    root,
    tip,
  }
}

/** 口底 y 内插（软钳制基准线） */
function interpFloorY(floorSeg: Point[], x: number): number {
  if (!floorSeg || floorSeg.length === 0) return -3.4
  if (x <= floorSeg[0]![0]) return floorSeg[0]![1]
  for (let i = 1; i < floorSeg.length; i++) {
    const a = floorSeg[i - 1]!
    const b = floorSeg[i]!
    if (x <= b[0] + 1e-6) {
      const span = b[0] - a[0]
      if (Math.abs(span) < 1e-6) return Math.max(a[1], b[1])
      const t = Math.max(0.0, Math.min(1.0, (x - a[0]) / span))
      return a[1] + t * (b[1] - a[1])
    }
  }
  return floorSeg[floorSeg.length - 1]![1]
}

/** 舌体：舌背 34 点为上缘，腹面由舌尖经控制曲线折返口底（受口底/门齿软钳制与平滑），卷舌曲率由 lm 驱动 */
export function buildTongue(c: VtlContours, lm: number[]) {
  const tg = c.tongue
  const lc = c.lower_cover
  const lt = c.lower_teeth
  const dLen = Math.min(34, tg.length)
  const dorsal = tg.slice(0, dLen)
  const anchor = 10
  const b = lc[anchor]!
  const a = dorsal[dorsal.length - 1]!
  const prev = dorsal[dorsal.length - 2]!
  const [ttx, tty, tbx, tby] = [lm[2]!, lm[3]!, lm[4]!, lm[5]!]
  const clamp01 = (v: number) => Math.max(0.0, Math.min(1.0, v))
  const curl = clamp01((tbx - ttx) / 0.75) * clamp01((tty - tby) / 0.5)

  let front = -Infinity
  for (const p of dorsal) if (p[0] > front) front = p[0]
  const len = Math.hypot(a[0] - prev[0], a[1] - prev[1]) || 1.0
  const cx0 = a[0] + 0.14
  const dx0 = Math.max(b[0] + 0.12, front + 0.2)
  const ctrlC: Point = [
    cx0 + curl * (a[0] + (0.38 * (a[0] - prev[0])) / len - cx0),
    a[1] - 0.36 + curl * (0.36 + (0.38 * (a[1] - prev[1])) / len),
  ]
  const ctrlD: Point = [dx0 + curl * (Math.max(dx0, front + 0.45) - dx0), b[1] + 0.08]

  const floorSeg = lc.slice(8)
  let crownX = Infinity
  let crownY = -Infinity
  for (const p of lt) {
    if (p[0] < crownX) crownX = p[0]
    if (p[1] > crownY) crownY = p[1]
  }

  const smoothstep = (e0: number, e1: number, x: number) => {
    const s = Math.max(0.0, Math.min(1.0, (x - e0) / Math.max(1e-6, e1 - e0)))
    return s * s * (3.0 - 2.0 * s)
  }
  const softMax = (v1: number, v2: number, k = 0.18) => 0.5 * (v1 + v2 + Math.hypot(v1 - v2, k))

  const ventral: Point[] = [a]
  const qSteps = 24
  for (let r = 1; r <= qSteps; r++) {
    const t = r / qSteps
    const u = 1.0 - t
    const px = u * u * u * a[0] + 3 * u * u * t * ctrlC[0] + 3 * u * t * t * ctrlD[0] + t * t * t * b[0]
    let py = u * u * u * a[1] + 3 * u * u * t * ctrlC[1] + 3 * u * t * t * ctrlD[1] + t * t * t * b[1]
    const floorY = interpFloorY(floorSeg, px)
    const sTooth = smoothstep(crownX - 0.42, crownX + 0.22, px)
    const minY = floorY + sTooth * Math.max(0.0, crownY - floorY)
    const kSmooth = 0.2 * Math.sin(Math.PI * t) + 0.02
    py = r === qSteps ? Math.max(b[1], floorY) : softMax(py, minY, kSmooth)
    ventral.push([px, py])
  }

  const orig = ventral.map((pt) => [pt[0], pt[1]] as Point)
  for (let r = 1; r < ventral.length - 1; r++) {
    const px = 0.25 * orig[r - 1]![0] + 0.5 * orig[r]![0] + 0.25 * orig[r + 1]![0]
    const py = 0.25 * orig[r - 1]![1] + 0.5 * orig[r]![1] + 0.25 * orig[r + 1]![1]
    const floorY = interpFloorY(floorSeg, px)
    ventral[r] = [px, Math.max(py, floorY)]
  }

  const contour = dorsal.slice(0, -1).concat(ventral)
  const outline = contour.concat(lc.slice(4, anchor).slice().reverse())
  return { dorsal, contour, outline }
}

/* ------------------------------ 气道中心线 ------------------------------ */

/** 多边形上取给定 y 的 x 交点 */
function sampleXAtY(poly: Point[], y: number): number[] {
  const hits: number[] = []
  for (let i = 1; i < poly.length; i++) {
    const a = poly[i - 1]!
    const b = poly[i]!
    if ((a[1] - 1e-6 <= y && y <= b[1] + 1e-6) || (b[1] - 1e-6 <= y && y <= a[1] + 1e-6)) {
      const dy = b[1] - a[1]
      const t = Math.abs(dy) < 1e-6 ? 0.5 : (y - a[1]) / dy
      if (t >= -0.01 && t <= 1.01) {
        hits.push(a[0] + Math.max(0.0, Math.min(1.0, t)) * (b[0] - a[0]))
      }
    }
  }
  return hits
}

/** 多边形上取给定 x 的 y 交点 */
function sampleYAtX(poly: Point[], x: number): number[] {
  const hits: number[] = []
  for (let i = 1; i < poly.length; i++) {
    const a = poly[i - 1]!
    const b = poly[i]!
    if ((a[0] - 1e-6 <= x && x <= b[0] + 1e-6) || (b[0] - 1e-6 <= x && x <= a[0] + 1e-6)) {
      const dx = b[0] - a[0]
      const t = Math.abs(dx) < 1e-6 ? 0.5 : (x - a[0]) / dx
      if (t >= -0.01 && t <= 1.01) {
        hits.push(a[1] + Math.max(0.0, Math.min(1.0, t)) * (b[1] - a[1]))
      }
    }
  }
  return hits
}

/** 气道中心参考线：咽腔段（竖向采样）+ 口腔段（横向采样），闭塞处断开 */
function buildAirwaySegments(c: VtlContours, tongue: ReturnType<typeof buildTongue>, velum: ReturnType<typeof buildVelum>, lips: ReturnType<typeof buildLips>): Point[][] {
  const uc = c.upper_cover
  const lc = c.lower_cover
  const epi = c.epiglottis
  const segs: Point[][] = []
  let cur: Point[] = []
  const flush = () => {
    if (cur.length > 1) segs.push(cur)
    cur = []
  }

  const postWall = uc.slice(0, 9)
  const lowLarynx = lc.slice(0, 5)
  const pharTongue = tongue.dorsal.slice(0, 14)
  const yTop = Math.min(-0.85, velum.tip[1] - 0.12)
  for (let i = 0; i <= 20; i++) {
    const y = -8.65 + (i / 20.0) * (yTop - -8.65)
    const lefts = sampleXAtY(postWall, y)
    if (lefts.length === 0) continue
    const xL = Math.min(...lefts)
    const rights = [...sampleXAtY(lowLarynx, y), ...sampleXAtY(epi, y), ...sampleXAtY(pharTongue, y)].filter(
      (x) => x > xL - 0.1,
    )
    if (rights.length === 0) continue
    const xR = Math.min(...rights)
    if (xR - xL > 0.04) cur.push([0.5 * (xL + xR), y])
    else flush()
  }

  const roofChain: Point[] = [
    ...velum.exposed.slice(0, 8).slice().reverse(),
    ...uc.slice(13),
    ...c.upper_teeth.slice(0, 3),
    ...lips.upper.slice(0, Math.min(lips.upper.length, lips.edge + 3)),
  ]
  const floorChain: Point[] = [
    ...tongue.dorsal,
    ...c.lower_teeth.slice(1, 3),
    ...lips.lower.slice(0, Math.min(lips.lower.length, lips.edge + 3)),
  ]
  const xStart = Math.max(-1.65, velum.tip[0] + 0.32)
  for (let i = 0; i <= 32; i++) {
    const x = xStart + (i / 32.0) * (6.75 - xStart)
    const tops = sampleYAtX(roofChain, x)
    const bots = sampleYAtX(floorChain, x)
    if (tops.length === 0 || bots.length === 0) continue
    const yT = Math.min(...tops)
    const yB = Math.max(...bots)
    if (yT - yB > 0.03) cur.push([x, 0.5 * (yT + yB)])
    else flush()
  }
  flush()
  return segs
}

/* ------------------------------ 帧解包与总装 ------------------------------ */

/** 将扁平 pts 数组按 parts/part_sizes 解包为逐部件顶点轮廓 */
export function unpackContours(pts: number[]): VtlContours {
  const out = {} as VtlContours
  let offset = 0
  for (let p = 0; p < VTL_PARTS.length; p++) {
    const count = VTL_PART_SIZES[p]!
    const arr = new Array<Point>(count)
    for (let k = 0; k < count; k++) {
      arr[k] = [pts[offset]!, pts[offset + 1]!]
      offset += 2
    }
    out[VTL_PARTS[p]!] = arr
  }
  return out
}

/**
 * 两帧几何的线性插值：pts 逐顶点、ja/jx/lm/nasal_cm2 标量混合。
 * w ∈ [0, 1]（越界钳制）：w=0 取 a、w=1 取 b。用于循环回绕边界把尾帧平滑
 * 拉回首帧，避免硬切造成喉部等部位跳变。
 */
export function blendFrames(a: VtlFrameGeometry, b: VtlFrameGeometry, w: number): VtlFrameGeometry {
  const t = Math.max(0.0, Math.min(1.0, w))
  const mix = (x: number, y: number) => x + (y - x) * t
  return {
    pts: a.pts.map((v, i) => mix(v, b.pts[i]!)),
    ja: mix(a.ja, b.ja),
    jx: mix(a.jx, b.jx),
    lm: a.lm.map((v, i) => mix(v, b.lm[i]!)),
    nasal_cm2: mix(a.nasal_cm2, b.nasal_cm2),
  }
}

/**
 * 一帧几何 → 全部 SVG 路径。
 * 发射坐标已镜像（嘴唇朝左）；主题配色由 VocalTractScene.vue 经 CSS 变量附加。
 */
export function buildVocalTractPaths(frame: VtlFrameGeometry, headCtx: VtlHeadContext): VocalTractPaths {
  const contours = unpackContours(frame.pts)
  const lips = buildLips(contours)
  const velum = buildVelum(contours, frame.nasal_cm2)
  const tongue = buildTongue(contours, frame.lm)
  const face = faceProfile(headCtx.outline, headCtx.marks, contours, frame.ja, frame.jx)

  const oralEnvD = svgPath(oralSectionBoundary(contours), true)
  const teethD = [svgPath(contours.upper_teeth, true), svgPath(contours.lower_teeth, true)].join(' ')

  const walls = [contours.upper_cover.slice(0, 9), contours.upper_cover.slice(13), contours.lower_cover.slice(0, 5), contours.lower_cover.slice(10)].map(
    (seg) => svgCurve(seg, false),
  )

  // 上下唇红：剖面按面部轮廓衔接点截断，唇红取唇缘附近窗口
  const lipSpecs = [
    { rawProf: lips.upper, endIdx: face.upperEnd, rawLen: contours.upper_lip.length },
    { rawProf: lips.lower, endIdx: face.lowerEnd, rawLen: contours.lower_lip.length },
  ]
  const lipResults = lipSpecs.map((spec) => {
    const keep = Math.max(4, Math.min(spec.rawProf.length, Math.round(((spec.endIdx + 1) / spec.rawLen) * spec.rawProf.length)))
    const prof = spec.rawProf.slice(0, keep)
    const red = prof.slice(Math.max(0, lips.edge - 7), Math.min(prof.length, lips.edge + 11))
    return { clip: svgPath(prof, true), red: svgCurve(red, false) }
  })

  const airwaySegs = buildAirwaySegments(contours, tongue, velum, lips).map((seg) => svgCurve(seg, false))

  return {
    headOutline: svgCurve(face.outline, true),
    faceBelow: svgCurve(face.below, false),
    faceAbove: svgCurve(face.above, false),
    oralEnv: oralEnvD,
    tongueOutsideTeethClip: `M-100,-100H100V100H-100Z ${teethD}`,
    tongueTissueClip: svgPath(tongue.outline, true),
    dentalClip: teethD,
    walls,
    tongueFill: svgPath(tongue.outline, true),
    tongueDorsal: svgCurve(tongue.dorsal, false),
    tongueEdge: svgCurve(tongue.contour, false),
    upperTeeth: svgCurve(roundedPoly(contours.upper_teeth, true), true),
    lowerTeeth: svgCurve(roundedPoly(contours.lower_teeth, true), true),
    upperLipClip: lipResults[0]!.clip,
    upperLipRed: lipResults[0]!.red,
    lowerLipClip: lipResults[1]!.clip,
    lowerLipRed: lipResults[1]!.red,
    velumFill: svgCurve(velum.profile, true),
    velumEdge: svgCurve(velum.exposed, false),
    velumGradientX1: -velum.root[0],
    velumGradientX2: -(velum.root[0] - 1.5),
    epiglottis: svgCurve(buildLeaf(contours.epiglottis, 0.13, 0.035), true),
    airwaySegs,
  }
}
