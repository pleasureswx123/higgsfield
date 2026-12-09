import type { DraftReference, ModelCapability } from '@/api/creation'

/** 将各校验入口的素材限制转换为创作栏共用的提示；其他错误保留原有操作。 */
type ReferenceContext = { model: ModelCapability | null | undefined; references: DraftReference[] }

export function referenceLimitNotice(raw?: string | null, context?: ReferenceContext) {
  const message = raw?.trim()
  if (!message) return ''
  if (message.includes('引用媒体总数超过模型上限') || message.includes('所选素材超过当前模型引用总数限制')) {
    const limit = context?.model?.referenceRules.maxTotal
    if (context && limit != null) {
      const count = new Set(context.references.map(item => item.mediaRole + ':' + item.assetVersionId)).size
      if (count > limit) return `参考素材最多可选 ${limit} 项，请从创作栏移除 ${count - limit} 项。`
    }
    return '参考素材数量已超限，请移除部分素材。'
  }
  const roleCount = message.match(/媒体角色数量不符合模型要求\s*[:：]\s*([a-z_]+)/)
  if (roleCount) {
    const role = roleCount[1] || ''
    const names: Record<string, string> = { reference_image: '参考图', reference_person: '人物参考图',
      reference_video: '参考视频', reference_audio: '参考音频', first_frame: '首帧', last_frame: '尾帧' }
    const label = names[role] || '参考素材'
    const unit = ['reference_video', 'reference_audio'].includes(role) ? '段' : names[role] ? '张' : '项'
    const rule = context?.model?.referenceRules.roles[role]
    if (rule && context) {
      const count = new Set(context.references.filter(item => item.mediaRole === role).map(item => item.assetVersionId)).size
      if (count > rule.maxCount)
        return `当前模型最多可选 ${rule.maxCount} ${unit}${label}，请从创作栏移除 ${count - rule.maxCount} ${unit}。`
      if (count < rule.minCount)
        return `当前模型至少需要 ${rule.minCount} ${unit}${label}，请再添加 ${rule.minCount - count} ${unit}。`
    }
    return label + '数量不符合当前模式要求，请调整素材。'
  }
  if (!/素材|引用|媒体|图片|参考图|原图|音频|视频|片段|首帧|尾帧/.test(message)) return ''
  if (!/上限|超限|超过|超出|最多|至少|须为|须在|小于|最大为|～|数量限制|总像素/.test(message)) return ''
  return message
}

/** 累计数量、时长可能由多个入口用不同文案上报，优先展示先取得的具体说明。 */
export function collectReferenceLimits(messages: (string | null | undefined)[], context?: ReferenceContext) {
  const result = new Map<string, string>()
  for (const raw of messages) {
    const notice = referenceLimitNotice(raw, context)
    if (!notice) continue
    let key = notice.replace(/[。.]$/, '')
    if (notice.startsWith('参考素材数量已超限') || notice.startsWith('参考素材最多可选') || /^已选素材 .*项，加入后/.test(notice)) key = '素材总数'
    const duration = notice.match(/^(?:已选(视频|音频).*加入后将超过|参考(视频|音频)合计 .*超过)/)
    if (duration) key = (duration[1] || duration[2]) + '总时长'
    if (!result.has(key)) result.set(key, notice)
  }
  return [...result.values()]
}
