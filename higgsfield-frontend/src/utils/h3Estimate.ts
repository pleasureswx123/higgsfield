import type { DraftReference, ModelCapability, Scalar } from '@/api/creation'

/** H3 的 total_seconds 合计输入视频及输出秒数，音频不计费。 */
export function h3Estimate(
  model: ModelCapability, parameters: Record<string, Scalar>, references: DraftReference[],
  secondsByVersion: Record<string, number>, readingMedia: boolean, steps: string[] = [],
): string {
  const params = { ...model.defaultParameters, ...parameters }
  const resolution = String(params.resolution).toLowerCase()
  const price = model.availableVariants?.find(row => row.dimensions.resolution?.toLowerCase() === resolution)?.mediaPrice
  if (!price) return '暂无平台报价'
  const output = Number(params.duration)
  if (!Number.isFinite(output) || output <= 0) return '暂无法估价'
  const clips: number[] = []
  let images = 0
  const sent = new Set<string>()
  for (const { assetVersionId, mediaRole } of references) {
    // 请求按固定素材版本和角色去重；同一张图分别用作首尾帧会发送两次。
    const key = assetVersionId + '/' + mediaRole
    if (sent.has(key)) continue
    sent.add(key)
    if (mediaRole === 'reference_video') {
      const seconds = secondsByVersion[assetVersionId]
      if (seconds === undefined || !Number.isFinite(seconds) || seconds <= 0)
        return readingMedia ? '正在读取视频时长…' : '参考时长未知，暂无法估价'
      clips.push(seconds)
    } else if (mediaRole !== 'reference_audio') {
      images++
    }
  }
  const ranged = clips.some(seconds => !Number.isInteger(seconds))
  const details: string[] = []
  clips.forEach((seconds, i) => {
    const bounds = Number.isInteger(seconds) ? '' : `，向下取整 ${Math.floor(seconds)} 秒，向上取整 ${Math.ceil(seconds)} 秒`
    details.push(`参考视频 ${i + 1}：${seconds} 秒${bounds}`)
  })
  const { items, currency: code } = price
  function charge(quantity: number, image: boolean, label: string) {
    let sum = 0
    for (const item of items) {
      if ((item.code === 'input_images') !== image) continue
      const end = item.end === null ? quantity : Math.min(quantity, Number(item.end))
      const used = Math.max(0, end - Number(item.start))
      const subtotal = used * Number(item.unitPrice) / Number(item.unitQuantity)
      if (image && images > 0) {
        const capped = item.end === null ? String(images) : `取较小值（${images}，${Number(item.end)}）`
        details.push(`本档图片数 = 取较大值（${capped} − ${Number(item.start)}，0）= ${used} 张`)
      }
      details.push(`${label} ${used} ${image ? '张' : '秒'} × ${Number(item.unitPrice)} ÷ ${Number(item.unitQuantity)} = ${subtotal.toFixed(4)} ${code}`)
      sum += subtotal
    }
    return sum
  }
  const imageCost = charge(images, true, `输入图共 ${images} 张，本档计入`)
  function estimate(label: string, round: (seconds: number) => number) {
    const inputs = clips.map(round)
    const seconds = inputs.reduce((sum, value) => sum + value, output)
    details.push(`${label}时长 = 输出 ${output} 秒 + 参考视频（${inputs.join(' + ') || '0'}）秒 = ${seconds} 秒`)
    const videoCost = charge(seconds, false, `${params.resolution} 视频`)
    const amount = videoCost + imageCost
    const formatted = amount.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: false })
    details.push(`${label}合计 = 视频 ${videoCost.toFixed(4)} + 图片 ${imageCost.toFixed(4)} ≈ ${formatted} ${code}`)
    return Number.isFinite(amount) ? formatted : ''
  }
  const low = estimate(ranged ? '下限' : '本次', Math.floor)
  const high = ranged ? estimate('上限', Math.ceil) : low
  if (!low || !high) return '暂无法估价'
  steps.push(...details)
  const currency = price.currency === 'USD' ? 'US$' : price.currency === 'CNY' ? '¥' : price.currency + ' '
  return '预计 ' + currency + low + (low === high ? '' : '～' + high)
}
