import type { ModelCapability, Scalar } from '@/api/creation'
import { imageSize, imageSizeIssue } from './imageSize'

type Size = { width: number; height: number }
type Quality = 'low' | 'medium' | 'high'
const gridLengths = { low: 16, medium: 48, high: 96 }

// OpenAI 图片生成计算器的 GPT-Image-2 档位。短边恰好为半整数时取最近的偶数。
function outputTokens(width: number, height: number, quality: Quality) {
  const long = gridLengths[quality]
  const short = long * Math.min(width, height) / Math.max(width, height)
  const floor = Math.floor(short)
  const rounded = short - floor === 0.5 ? floor + floor % 2 : Math.round(short)
  const raw = long * rounded * (2_000_000 + width * height) / 4_000_000
  return { width, height, quality, long, short, rounded, raw, count: Math.ceil(raw) }
}

type Output = ReturnType<typeof outputTokens>
const autoRanges = new Map<Quality, Output[]>()
function autoSizeRange(quality: Quality): Output[] {
  const cached = autoRanges.get(quality)
  if (cached) return cached
  const candidates: Output[] = []
  // 自动尺寸按项目允许的全部尺寸取边界；横竖交换不改变 token 数。
  for (let width = 16; width <= 3840; width += 16) {
    const minHeight = Math.ceil(Math.max(width / 3, 655360 / width) / 16) * 16
    const maxHeight = Math.floor(Math.min(width, 8294400 / width) / 16) * 16
    if (minHeight > maxHeight) continue
    candidates.push(outputTokens(width, minHeight, quality), outputTokens(width, maxHeight, quality))
  }
  candidates.sort((a, b) => a.count - b.count)
  const range = [candidates[0]!, candidates.at(-1)!]
  autoRanges.set(quality, range)
  return range
}

/** 参考图采用社区按编辑回执测量的尺寸估算法，供应商最终按实际 image_tokens 计费。 */
export function estimatedReferenceTokens({ width, height }: Size, steps?: string[], index = 1) {
  const scale = Math.min(2, Math.max(1, 1024 / Math.max(width, height)))
  let cols = Math.ceil(Math.floor(width * scale) / 32)
  let rows = Math.ceil(Math.floor(height * scale) / 32)
  cols = Math.max(cols, Math.ceil(rows / 3))
  rows = Math.max(rows, Math.ceil(cols / 3))
  const grid = `${cols} × ${rows}`
  if (cols * rows > 1536) {
    const shrink = Math.sqrt(1536 / (cols * rows))
    const fit = Math.min(Math.floor(cols * shrink) / cols, Math.floor(rows * shrink) / rows)
    cols = Math.ceil(cols * fit - 1e-10)
    rows = Math.ceil(rows * fit - 1e-10)
  }
  const finalGrid = `${cols} × ${rows}`
  steps?.push(`输入图 ${index} · ${width} × ${height}，缩放 ${Number(scale.toFixed(6))} 倍，网格 ${grid}${grid === finalGrid ? '' : '，按预算缩至 ' + finalGrid} ≈ ${cols * rows} token`)
  return cols * rows
}

export function image2Estimate(model: ModelCapability, prompt: string, params: Record<string, Scalar>,
  images: (Size | undefined)[], reading: boolean) {
  const unavailable = (label: string) => ({ label, detail: '', steps: [] as string[] })
  const price = model.availableVariants?.find(v => Object.keys(v.dimensions).length === 0)?.imageTokenPrice
  if (!price) return unavailable('暂无平台报价')
  const size = params.aspect_ratio === 'Custom' ? String(params.custom_size ?? '') :
    imageSize(String(params.aspect_ratio ?? 'Auto'), String(params.resolution ?? '2K'))
  const n = Number(params.n ?? 1)
  if (!size || imageSizeIssue(size) || !Number.isInteger(n) || n <= 0) return unavailable('请检查输出规格')
  const quality = params.quality ?? 'auto'
  if (quality !== 'auto' && quality !== 'low' && quality !== 'medium' && quality !== 'high')
    return unavailable('暂无法估价')
  const qualities: Quality[] = quality === 'auto' ? ['low', 'high'] : [quality]
  const [width, height] = size.split('x').map(Number)
  const outputs = qualities.flatMap(q => size === 'auto' ? autoSizeRange(q) : [outputTokens(width!, height!, q)])
    .sort((a, b) => a.count - b.count)
  const tokens = outputs.map(o => o.count)
  const inputSteps: string[] = []
  let referenceTokens = 0
  for (const image of images) {
    if (!image?.width || !image.height) return unavailable(reading ? '正在读取参考图尺寸…' : '参考图尺寸未知，暂无法估价')
    referenceTokens += estimatedReferenceTokens(image, inputSteps, inputSteps.length + 1)
  }
  // 文本采用轻量字数近似，非拉丁文本单独计数；不把字符数当成实扣用量。
  const latin = prompt.match(/[\x00-\x7f]/g)?.length ?? 0
  const other = Array.from(prompt).length - latin
  const textTokens = Math.ceil(latin / 4 + other)
  const input = textTokens * Number(price.perToken.text_input) + referenceTokens * Number(price.perToken.image_input)
  const format = (count: number) => (input + n * count * Number(price.perToken.output)).toFixed(4)
  const low = format(Math.min(...tokens)), high = format(Math.max(...tokens))
  const prefix = price.currency === 'USD' ? 'US$' : price.currency + ' '
  const detail = [`共 ${n} 张，文本约 ${textTokens} token`,
    images.length ? `${images.length} 张输入图按尺寸估算约 ${referenceTokens} token` : '',
    `每张输出约 ${Math.min(...tokens)}${tokens.length > 1 ? '～' + Math.max(...tokens) : ''} token`,
    '实际费用按供应商回执结算'].filter(Boolean).join('；')
  const rates = price.perToken
  const steps = [`${size === 'auto' ? '自动尺寸' : size} · ${({low:'低', medium:'中', high:'高', auto:'自动'})[quality]}画质 · ${n} 张`,
    `文本估算 = 向上取整（${latin} ÷ 4 + ${other}）= ${textTokens} token`, ...inputSteps,
    `${images.length} 张输入图合计约 ${referenceTokens} token。`]
  for (const o of outputs.length === 1 ? outputs : [outputs[0]!, outputs.at(-1)!]) {
    const { count, width: w, height: h, long, short, rounded, raw } = o
    const label = outputs.length === 1 ? '本次' : o === outputs[0] ? '下限' : '上限'
    const level = { low: '低', medium: '中', high: '高' }[o.quality]
    steps.push(`${label} · ${level}画质 · ${w} × ${h}，网格短边 = ${long} × ${Math.min(w,h)} ÷ ${Math.max(w,h)} ≈ ${Number(short.toFixed(6))}，取整为 ${rounded}`,
      `单张输出 = 向上取整［${long} × ${rounded} ×（2,000,000 + ${w} × ${h}）÷ 4,000,000］= 向上取整（${raw}）= ${count} token`)
    steps.push(`${label} =（文本 ${textTokens} × ${Number(rates.text_input) * 1e6} + 输入图 ${referenceTokens} × ${Number(rates.image_input) * 1e6} + 每张输出 ${count} × ${n} 张 × ${Number(rates.output) * 1e6}）÷ 1,000,000 ≈ ${format(count)} ${price.currency}`)
  }
  return { steps, label: '预计 ' + prefix + low + (low === high ? '' : '～' + high), detail }
}
