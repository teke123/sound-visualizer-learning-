/**
 * 发声质量指标 node 驱动（测试夹具，非运行时代码）：
 * 供后端一致性测试（backend/test_voice_quality.py）以
 * `node --experimental-strip-types voiceQuality.node.driver.ts <pcm.f32> <input.json> <output.json>`
 * 调用前端 src/audio/voiceQuality.ts，对同一段 float32 PCM 计算指标并写 JSON。
 * input.json：{ sampleRate, f0Times: number[], f0Hz: (number|null)[],
 *              formants: { f1,b1,f2,b2,f3,b3 }（成员可为 null），startSec, endSec }
 */
import { readFileSync, writeFileSync } from 'node:fs'
import { computeVoiceQuality, type VqFormants } from '../voiceQuality.ts'

const [pcmPath, inputPath, outputPath] = process.argv.slice(2)
if (!pcmPath || !inputPath || !outputPath) {
  console.error('用法: node --experimental-strip-types voiceQuality.node.driver.ts <pcm.f32> <input.json> <output.json>')
  process.exit(2)
}

const input = JSON.parse(readFileSync(inputPath, 'utf8')) as {
  sampleRate: number
  f0Times: number[]
  f0Hz: Array<number | null>
  formants: { f1: number | null; b1: number | null; f2: number | null; b2: number | null; f3: number | null; b3: number | null }
  startSec: number | null
  endSec: number | null
}

const buffer = readFileSync(pcmPath)
const pcm = new Float32Array(buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength))
const f0Frames = input.f0Times.map((t, i) => ({ t, f0Hz: input.f0Hz[i] ?? null }))
const raw = input.formants
const formants: VqFormants = {}
for (const key of ['f1', 'b1', 'f2', 'b2', 'f3', 'b3'] as const) {
  const v = raw?.[key]
  if (typeof v === 'number' && Number.isFinite(v)) formants[key] = v
}

const result = computeVoiceQuality(pcm, input.sampleRate, f0Frames, {
  formants,
  startSec: input.startSec ?? undefined,
  endSec: input.endSec ?? undefined,
})
writeFileSync(outputPath, JSON.stringify(result))
