/**
 * VTL 声道渲染模块单测：
 *  - 逐帧几何解包（unpackContours 部件顺序与偏移）；
 *  - 坐标变换（源厘米坐标 → 面朝左发射镜像）与 SVG 路径生成格式；
 *  - 唇/软腭/舌几何构建器的结构与参数响应；
 *  - 全量静态构型（public/articulation/mandarin-vtl-jd2.json，任务 02 烘焙）路径生成反漂移：
 *    全部路径非空、无数值异常，嘴唇恒在负半区（发射镜像朝左）。
 * 与原演示播放器的逐帧一致性由 references/ 全量实施任务计划回报记载的移植验证脚本另行核验。
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  VTL_PARTS,
  VTL_PART_SIZES,
  buildLips,
  buildTongue,
  buildVelum,
  buildVocalTractPaths,
  prepareHead,
  svgCurve,
  svgPath,
  unpackContours,
  type RegisteredHead,
} from '../vocalTractRenderer'
import type { VtlStaticPose } from '../vocalTractData'

const PUBLIC_ARTICULATION = join(process.cwd(), 'public', 'articulation')

/** 任务 02 烘焙的静态几何数据（116 构型） */
const baked = JSON.parse(readFileSync(join(PUBLIC_ARTICULATION, 'mandarin-vtl-jd2.json'), 'utf8')) as {
  poses: Record<string, VtlStaticPose>
}

/** 注册头部剪影（渲染器人脸轮廓与鼻腔参考） */
const head = JSON.parse(readFileSync(join(PUBLIC_ARTICULATION, 'registered-head.json'), 'utf8')) as RegisteredHead

const headCtx = prepareHead(head)

/** 从 path d 字符串解析全部坐标数值 */
function pathNumbers(d: string): number[] {
  return (d.match(/-?\d+(?:\.\d+)?/g) ?? []).map(Number)
}

/** 断言一组路径字符串非空且不含异常数值记号 */
function expectPathsSane(paths: Record<string, unknown>, keys: string[]): void {
  for (const key of keys) {
    const value = paths[key]
    expect(value, `路径 ${key} 应为非空字符串`).toBeTypeOf('string')
    expect(value as string, `路径 ${key} 不应为空`).not.toBe('')
    expect(value as string, `路径 ${key} 不应含 NaN/Infinity/undefined`).not.toMatch(/NaN|Infinity|undefined/)
  }
}

describe('unpackContours（逐帧几何解包）', () => {
  const pose = baked.poses['final:a:1']!
  const contours = unpackContours(pose.pts)

  it('按 parts 顺序产出 9 个部件，顶点数与 part_sizes 一致', () => {
    VTL_PARTS.forEach((part, i) => {
      expect(contours[part], `部件 ${part} 应存在`).toBeDefined()
      expect(contours[part]).toHaveLength(VTL_PART_SIZES[i])
    })
    expect(VTL_PART_SIZES.reduce((a, b) => a + b, 0)).toBe(115)
  })

  it('顶点取值与扁平 pts 数组的偏移一致', () => {
    const tongueOffset = VTL_PART_SIZES.slice(0, 6).reduce((a, b) => a + b, 0) * 2
    expect(contours.tongue[0]).toEqual([pose.pts[tongueOffset], pose.pts[tongueOffset + 1]])
    expect(contours.upper_cover[0]).toEqual([pose.pts[0], pose.pts[1]])
    expect(contours.epiglottis[3]).toEqual([pose.pts[228], pose.pts[229]])
  })

  it('引擎坐标系朝向事实：唇部顶点 x 恒为正（朝唇）', () => {
    for (const p of contours.upper_lip) expect(p[0]).toBeGreaterThan(0)
    for (const p of contours.lower_lip) expect(p[0]).toBeGreaterThan(0)
  })
})

describe('svgPath / svgCurve（坐标镜像与路径格式）', () => {
  it('发射坐标镜像：源 (x, y) → (-x, -y)，嘴唇朝左', () => {
    expect(svgPath([[1, 2]])).toBe('M-1.000,-2.000')
    expect(svgPath([[1, 2], [3, 4]], true)).toBe('M-1.000,-2.000L-3.000,-4.000Z')
  })

  it('空输入返回空字符串', () => {
    expect(svgPath([])).toBe('')
    expect(svgCurve([])).toBe('')
  })

  it('svgCurve 少于 3 点退化为折线', () => {
    expect(svgCurve([[1, 2], [3, 4]])).toBe(svgPath([[1, 2], [3, 4]]))
  })

  it('svgCurve 闭合：起点为末点与首点的中点，逐点 Q 段，末尾 Z', () => {
    const d = svgCurve([[0, 0], [2, 0], [2, 2], [0, 2]], true)
    expect(d.startsWith('M0.000,-1.000')).toBe(true)
    expect(d.endsWith('Z')).toBe(true)
    expect((d.match(/Q/g) ?? []).length).toBe(4)
  })

  it('svgCurve 开放：首点直出，末点直连', () => {
    const d = svgCurve([[0, 0], [2, 0], [2, 2]], false)
    expect(d.startsWith('M0.000,0.000L-1.000,0.000')).toBe(true)
    expect(d.endsWith('L-2.000,-2.000')).toBe(true)
  })
})

describe('prepareHead（头部准备）', () => {
  it('地标索引有效且颏部在鼻尖之前，鼻腔参考含全部多边形', () => {
    expect(headCtx.marks.chin).toBeGreaterThan(0)
    expect(headCtx.marks.nose).toBeGreaterThan(headCtx.marks.chin)
    expect(headCtx.marks.nose).toBeLessThan(head.outline.length)
    expect(headCtx.nasalPath.split('M')).toHaveLength(head.nasal.length + 1)
  })
})

describe('buildLips / buildVelum / buildTongue（几何构建器）', () => {
  const pose = baked.poses['final:a:1']!
  const contours = unpackContours(pose.pts)

  it('buildLips：上下唇以唇缝为界，唇红起点在剖面范围内', () => {
    const lips = buildLips(contours)
    expect(lips.edge).toBeGreaterThan(0)
    expect(lips.edge).toBeLessThan(lips.upper.length)
    expect(lips.upper.length).toBeGreaterThan(0)
    expect(lips.lower.length).toBeGreaterThan(0)
  })

  it('buildVelum：鼻咽口面积越大，软腭剖面离咽壁越开（间隙只作用于填色轮廓）', () => {
    const closed = buildVelum(contours, 0)
    const open = buildVelum(contours, 0.5)
    expect(closed.tip).toEqual(contours.uvula[contours.uvula.length - 1])
    // 外缘（exposed）不随间隙变化，含咽壁侧屋顶段的整体剖面（profile）随之张开
    expect(svgCurve(open.exposed, false)).toBe(svgCurve(closed.exposed, false))
    expect(svgCurve(open.profile, true)).not.toBe(svgCurve(closed.profile, true))
    expect(svgCurve(closed.profile, true)).not.toMatch(/NaN|Infinity/)
    expect(svgCurve(open.profile, true)).not.toMatch(/NaN|Infinity/)
  })

  it('buildTongue：舌背 34 点，腹面 24 步折返，轮廓闭合区域点数固定', () => {
    const tongue = buildTongue(contours, pose.lm)
    expect(tongue.dorsal).toHaveLength(34)
    expect(tongue.contour).toHaveLength(33 + 25)
    expect(tongue.outline.length).toBeGreaterThan(tongue.contour.length)
    for (const p of tongue.dorsal) {
      expect(Number.isFinite(p[0])).toBe(true)
      expect(Number.isFinite(p[1])).toBe(true)
    }
  })
})

describe('buildVocalTractPaths（全量静态构型反漂移）', () => {
  const PATH_KEYS = [
    'headOutline',
    'faceBelow',
    'faceAbove',
    'oralEnv',
    'tongueOutsideTeethClip',
    'tongueTissueClip',
    'dentalClip',
    'tongueFill',
    'tongueDorsal',
    'tongueEdge',
    'upperTeeth',
    'lowerTeeth',
    'upperLipClip',
    'upperLipRed',
    'lowerLipClip',
    'lowerLipRed',
    'velumFill',
    'velumEdge',
    'epiglottis',
  ]

  it('全部 116 个静态构型：路径齐全、有限、四段声道壁、气道中心线至少一段', () => {
    const poseKeys = Object.keys(baked.poses)
    expect(poseKeys).toHaveLength(116)
    for (const key of poseKeys) {
      const paths = buildVocalTractPaths(baked.poses[key]!, headCtx) as unknown as Record<string, unknown>
      expectPathsSane(paths, PATH_KEYS)
      expect(paths.airwaySegs, `${key} 气道中心线段数`).toBeTypeOf('object')
      expect((paths.airwaySegs as string[]).length).toBeGreaterThanOrEqual(1)
      expect(paths.walls).toHaveLength(4)
    }
  })

  it('发射朝向：唇红与门齿路径坐标恒在负半区（嘴唇朝左）', () => {
    const paths = buildVocalTractPaths(baked.poses['final:a:1']!, headCtx)
    const lipXs = pathNumbers(paths.upperLipRed).filter((_, i) => i % 2 === 0)
    expect(lipXs.length).toBeGreaterThan(0)
    for (const x of lipXs) expect(x).toBeLessThan(0)
    const teethXs = pathNumbers(paths.upperTeeth).filter((_, i) => i % 2 === 0)
    for (const x of teethXs) expect(x).toBeLessThan(0)
    // 头部剪影覆盖咽后壁（正半区）与唇缘（负半区）
    const headXs = pathNumbers(paths.headOutline).filter((_, i) => i % 2 === 0)
    expect(Math.max(...headXs)).toBeGreaterThan(0)
    expect(Math.min(...headXs)).toBeLessThan(0)
  })

  it('鼻咽口面积只影响软腭填色轮廓（外缘与其余几何不受影响）', () => {
    const base = baked.poses['final:a:1']!
    const nasalFrame = { ...base, nasal_cm2: 0.5 }
    const closed = buildVocalTractPaths(base, headCtx)
    const open = buildVocalTractPaths(nasalFrame, headCtx)
    expect(open.velumFill).not.toBe(closed.velumFill)
    expect(open.velumEdge).toBe(closed.velumEdge)
    expect(open.tongueFill).toBe(closed.tongueFill)
    expect(open.headOutline).toBe(closed.headOutline)
    expect(open.upperLipRed).toBe(closed.upperLipRed)
  })

  it('软腭渐变端点随悬雍垂根部更新（发射坐标负向）', () => {
    const paths = buildVocalTractPaths(baked.poses['initial:m']!, headCtx)
    expect(Number.isFinite(paths.velumGradientX1)).toBe(true)
    expect(Number.isFinite(paths.velumGradientX2)).toBe(true)
    expect(paths.velumGradientX2 - paths.velumGradientX1).toBeCloseTo(1.5, 6)
  })

  it('动画帧格式同样可渲染（ma 序列首帧，任务 03 数据）', () => {
    const seq = JSON.parse(readFileSync(join(PUBLIC_ARTICULATION, 'animations', 'ma.json'), 'utf8')) as {
      frames: Array<{ pts: number[]; ja: number; jx: number; lm: number[]; nasal_cm2: number; amin_cm2: number; formants_hz: number[] }>
    }
    const paths = buildVocalTractPaths(seq.frames[0]!, headCtx)
    expectPathsSane(paths as unknown as Record<string, unknown>, ['headOutline', 'tongueFill', 'velumFill', 'upperLipRed'])
  })
})
