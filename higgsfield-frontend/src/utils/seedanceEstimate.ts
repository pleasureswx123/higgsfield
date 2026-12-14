import type { ModelCapability, Scalar } from '@/api/creation'
import { seedanceOutputSizes } from './seedanceVideoSize'

interface EstimateInput {
  model: ModelCapability | null
  parameters: Record<string, Scalar>
  sample: boolean
  videoSeconds: (number | undefined)[]
  editSourceSeconds?: number
  readingMedia: boolean
}

/** 只估算本次生成；按目录返回的平台单价计算，所有中间用量保留精度。 */
export function seedanceEstimate(input: EstimateInput, steps: string[] = []): string {
  const { model, sample, videoSeconds } = input
  if (!model?.supportsVideoSample) return ''
  const params = { ...model.defaultParameters, ...input.parameters }
  const resolution = String(sample ? '480p' : params.resolution).toLowerCase()
  const hasVideo = videoSeconds.length > 0
  const rate = model.availableVariants?.find(({ dimensions }) =>
    dimensions.resolution?.toLowerCase() === resolution && dimensions.has_video_input === hasVideo)?.platformRate
  if (!rate || !(Number(rate.unitQuantity) > 0)) return '暂无平台报价'
  let inputSeconds = 0
  for (const seconds of videoSeconds) {
    if (seconds === undefined || !Number.isFinite(seconds) || seconds <= 0)
      return input.readingMedia ? '正在读取视频时长…' : '参考时长未知，暂无法估价'
    inputSeconds += seconds
  }
  const sizes = seedanceOutputSizes(String(params.ratio), resolution)
  const smallest = sizes[0], largest = sizes.at(-1)
  if (!smallest || !largest) return '暂无法估价'
  let low = Number(params.duration), high = low
  if (params.omni_reference_task_type === 'edit') {
    if (!input.editSourceSeconds) return '请选择待编辑视频'
    high = input.editSourceSeconds
    low = Math.max(0, high - 0.4)
  } else if (low === -1) {
    const durations = model.parametersSchema.properties.duration?.enum?.filter((v): v is number => typeof v === 'number' && v > 0)
    if (!durations?.length) return '暂无法估价'
    low = Math.min(...durations)
    high = Math.max(...durations)
  }
  if (!(low > 0 && high >= low)) return '暂无法估价'
  steps.push(`${sample ? '生成样片' : '生成视频'} · ${resolution} · ${sizes.length > 1 ? '自动画幅' : smallest.size} · 24 帧/秒 · ${hasVideo ? '有' : '无'}参考视频`)
  const fmt = (value: number) => value.toLocaleString('en-US', { maximumFractionDigits: 10 })
  if (hasVideo) steps.push(`参考视频总时长 = ${videoSeconds.length > 1 ? videoSeconds.map(s => fmt(s!)).join(' + ') + ' = ' : ''}${fmt(inputSeconds)} 秒`)
  function amount(output: number, { size, pixels }: typeof sizes[number], label: string) {
    let tokens: number
    if (!hasVideo) {
      // 两个渠道的无视频输入历史回执均符合额外一帧，仅用于预估。
      const frames = output * 24 + 1
      tokens = Math.floor(frames * pixels / 1024)
      steps.push(`${label}帧数 = ${fmt(output)} × 24 + 1 = ${fmt(frames)} 帧`,
        `预计用量 = 向下取整（${fmt(frames)} × ${size} ÷ 1024）= ${fmt(tokens)} token`)
    } else {
      const minimumSeconds = Math.ceil(output * 2 / 3)
      const base = (output + inputSeconds) * pixels * 24 / 1024
      const minimum = Math.round((output + minimumSeconds) * pixels * 24 / 1024)
      tokens = Math.max(base, minimum)
      steps.push(`${label}普通用量 =（${fmt(inputSeconds)} + ${fmt(output)}）× ${size} × 24 ÷ 1024 = ${fmt(base)} token`,
        `最低参考时长 = 向上取整（${fmt(output)} × 2 ÷ 3）= ${minimumSeconds} 秒`,
        `最低用量 = 四舍五入［（${minimumSeconds} + ${fmt(output)}）× ${size} × 24 ÷ 1024］= ${fmt(minimum)} token`,
        `预计用量 = 取较大值（${fmt(base)}，${fmt(minimum)}）= ${fmt(tokens)} token，${base < minimum ? '按最低用量估算' : '按普通用量估算'}`)
    }
    const cost = (tokens * Number(rate!.unitPrice) / Number(rate!.unitQuantity)).toFixed(2)
    steps.push(`${label}费用 = ${fmt(tokens)} ÷ ${fmt(Number(rate!.unitQuantity))} × ${Number(rate!.unitPrice)} ≈ ${cost} ${rate!.currency}`)
    return cost
  }
  const ranged = low !== high || smallest.pixels !== largest.pixels
  if (ranged) steps.push(`下限按 ${fmt(low)} 秒、${smallest.size} 计算，上限按 ${fmt(high)} 秒、${largest.size} 计算。`)
  const min = amount(low, smallest, ranged ? '下限' : '本次')
  const max = ranged ? amount(high, largest, '上限') : min
  const currency = rate.currency === 'USD' ? 'US$' : rate.currency === 'CNY' ? '¥' : rate.currency + ' '
  return '预计 ' + currency + min + (min === max ? '' : '～' + max)
}
