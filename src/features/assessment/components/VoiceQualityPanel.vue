<script setup lang="ts">
/**
 * VoiceQualityPanel：发声质量五指标展示（FR-任务07）。
 * 按 audioId 调用后端测量接口（POST /audio/{id}/voice-quality，后端 Praat 级
 * F0 与实测共振峰口径），展示 CPP / HNR / H1*−H2* / H1*−A1* / 谱倾斜与
 * 每项指标对普通话发音教学的通俗意义（气声/紧喉倾向等）。
 */
import { ref, watch } from 'vue'
import { QCard, QCardSection } from 'quasar'
import { detectionApi } from '@/api'
import type { VoiceQualityResponse } from '@/api'

const props = defineProps<{
  audioId: string
  /** 区块标题层级：独立结果页 h2（默认）、页内结果 h3（与 ResultBody 其他区块一致） */
  headingLevel?: 'h2' | 'h3'
}>()

const data = ref<VoiceQualityResponse | null>(null)
const loading = ref(false)
const failed = ref(false)

watch(
  () => props.audioId,
  async (audioId) => {
    data.value = null
    failed.value = false
    loading.value = true
    try {
      const res = await detectionApi.voiceQuality(audioId)
      data.value = res.data
    } catch {
      failed.value = true
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)

interface MetricItem {
  key: string
  label: string
  value: string
  /** 指标含义与普通话教学口味的通俗解释 */
  meaning: string
}

function fmt(v: number | null | undefined, unit = ' dB'): string {
  return typeof v === 'number' ? `${v.toFixed(1)}${unit}` : '—'
}

const items = (): MetricItem[] => {
  const d = data.value
  return [
    {
      key: 'cpp',
      label: '倒谱峰突出度 CPP',
      value: fmt(d?.cppDb),
      meaning: '衡量嗓音的周期性强弱：越高说明声带振动越规律。偏低提示嗓音偏哑、气息声重，可先放松喉咙、让声音更「实」一些。',
    },
    {
      key: 'hnr',
      label: '谐噪比 HNR',
      value: fmt(d?.hnrDb),
      meaning: '谐波（乐音成分）相对噪声的比例：越高说明嗓音越纯净稳定。偏低常见于气息声多、漏气或环境噪声大，普通话声母/韵母都要求较干净的嗓音。',
    },
    {
      key: 'h1h2',
      label: 'H1*−H2*（校正谐波差）',
      value: fmt(d?.h1StarMinusH2StarDb),
      meaning: '第一、二谐波的能量差（已用共振峰校正）：数值偏高提示声门开放较大、有气声倾向；偏低甚至为负提示声带靠拢较紧（紧喉/挤压倾向）。普通话说 a、o 等开元音时以中等偏高为自然。',
    },
    {
      key: 'h1a1',
      label: 'H1*−A1*（校正谐波差）',
      value: fmt(d?.h1StarMinusA1StarDb),
      meaning: '第一谐波与第一共振峰区能量的差值（已校正）：偏高提示开嗓、气声成分多；偏低提示嗓音偏紧。可与 H1*−H2* 互相印证来判断发声是偏「虚」还是偏「挤」。',
    },
    {
      key: 'tilt',
      label: '谱倾斜',
      value: fmt(d?.spectralTiltDbPerKhz, ' dB/kHz'),
      meaning: '0.1–4.0 kHz 谱包络的下降速度：越负表示高频能量越少、声音偏软偏气；接近 0 表示高频丰富、声音偏亮偏硬。朗读课文时适中的负值最自然。',
    },
  ]
}

const voicedSummary = (): string => {
  const d = data.value
  if (!d || d.voicedFrames === 0) return '本次录音没有检出足够的浊音段，无法计算发声质量指标。'
  return `基于 ${d.voicedFrames} 个有声分析帧（窗长 ${d.windowMs}ms / 帧移 ${d.hopMs}ms），共振峰校正采用实测 F1–F3。`
}
</script>

<template>
  <QCard flat bordered class="result-section" aria-label="发声质量指标">
    <QCardSection>
      <component :is="headingLevel ?? 'h2'">发声质量指标</component>
      <p class="curve-note">这五项指标描述你发声的方式（偏气声还是偏紧喉、嗓音是否纯净），与「读得准不准」互补。把鼠标悬停在指标上可查看含义。</p>
      <p v-if="loading" class="vq-loading">测量中…</p>
      <template v-else-if="data">
        <ul class="vq-list">
          <li v-for="item in items()" :key="item.key" class="vq-item" :title="item.meaning">
            <span class="vq-label">{{ item.label }}</span>
            <strong class="vq-value">{{ item.value }}</strong>
            <span class="vq-meaning">{{ item.meaning }}</span>
          </li>
        </ul>
        <p class="curve-note">{{ voicedSummary() }}</p>
      </template>
      <p v-else-if="failed" class="vq-failed">发声质量指标暂时读取不到，可稍后重试；不影响其他检测结果。</p>
    </QCardSection>
  </QCard>
</template>

<style scoped lang="sass">
.vq-list
  list-style: none
  margin: 0 0 8px
  padding: 0
  display: flex
  flex-direction: column
  gap: 8px

.vq-item
  display: grid
  grid-template-columns: minmax(150px, auto) minmax(70px, auto) 1fr
  gap: 10px
  align-items: baseline

.vq-label
  font-size: 13.5px
  color: var(--vs-ink)

.vq-value
  font-size: 14px
  color: var(--vs-brand)
  font-variant-numeric: tabular-nums

.vq-meaning
  font-size: 12.5px
  color: var(--vs-sub)
  line-height: 1.6

.vq-loading, .vq-failed
  font-size: 13px
  color: var(--vs-mute)
  margin: 4px 0

.vq-failed
  color: var(--vs-brand-d)
</style>
