import type { DraftBody, DraftReference, ModelCapability } from '@/api/creation'
import type { PreparedReference } from '@/api/generations'
import { imageSize } from './imageSize'

export function guidedFrames(model: ModelCapability | null, refs: DraftReference[]) {
  const alias = model?.requestPreview?.model
  if (alias !== 'mm-eva-sd-2.5' && alias !== 'mm-nova-sd-2.5') return false
  const roles = new Set(refs.map(row => row.mediaRole))
  const first = roles.delete('first_frame')
  const last = roles.delete('last_frame')
  return (first || last) && (!first || roles.size > 0)
}

function previewAddress(row?: PreparedReference) {
  if (!row) return '[待核对]'
  if (row.state === 'ready') {
    if (row.validUntil && Date.parse(row.validUntil) <= Date.now()) return '[链接待刷新]'
    return row.url || '[地址未确认]'
  }
  if (row.state === 'failed') return '[审核失败' + (row.reason ? ' · ' + row.reason : '') + ']'
  return '[' + ({
    pending: '待上传', unregistered: '待注册', registering: '注册中', processing: '审核中',
    expired: '素材 ID 已失效', unknown: '审核状态未确认',
  })[row.state] + ']'
}

/** 按后端编译顺序去重，待准备的素材不使用站内链接冒充供应商地址。 */
export function generationRequestPreview(model: ModelCapability, body: DraftBody, refs: DraftReference[], sample: boolean,
  prepared: PreparedReference[] = []) {
  if (!model.requestPreview) return null
  const { model: alias, native } = model.requestPreview
  const params = { ...model.defaultParameters, ...body.parameters }
  if (['mm-eva-sd-2.5', 'mm-nova-sd-2.5'].includes(alias)) delete params.bitrate_mode
  const guided = guidedFrames(model, refs) && !['edit', 'extend'].includes(String(params.omni_reference_task_type))
  const frames = new Map<string, string>()
  const labels = new Map<string, string>()
  const mentions = new Map<string, Set<string>>()
  const media = []
  const urls: string[] = []
  const counts = { 图片: 0, 视频: 0, 音频: 0 }
  for (const ref of [...refs].sort((a, b) => a.ordinal - b.ordinal)) {
    const role = ref.mediaRole
    const row = prepared.find(item => item.ordinal === ref.ordinal && item.assetVersionId === ref.assetVersionId)
    const identity = row ? 'compiled/' + row.compiledOrdinal : ref.assetVersionId + '/' + role
    let label = labels.get(identity)
    if (!label) {
      const kind = role === 'reference_video' ? '视频' : role === 'reference_audio' ? '音频' : '图片'
      label = kind + ' ' + (++counts[kind])
      labels.set(identity, label)
      const type = { 图片: 'image_url', 视频: 'video_url', 音频: 'audio_url' }[kind]
      const frame = guided && (role === 'first_frame' || role === 'last_frame')
      if (frame) frames.set(role, label)
      const url = previewAddress(row)
      urls.push(url)
      media.push({ type, [type]: { url }, ...(model.kind === 'video' ? { role: frame || role === 'reference_person' ? 'reference_image' : role } : {}) })
    }
    const matching = mentions.get(ref.referenceKey) ?? new Set<string>()
    matching.add(label)
    mentions.set(ref.referenceKey, matching)
  }
  let prompt = body.prompt.content.map(p => p.content.map(node => node.type === 'text' ? node.text
    : [...(mentions.get(node.referenceKey) ?? [])].join('、')).join('')).join('\n')
  if (model.kind === 'image') {
    if ('aspect_ratio' in params || 'resolution' in params) {
      params.size = params.aspect_ratio === 'Custom' ? String(params.custom_size ?? '') : imageSize(String(params.aspect_ratio ?? 'Auto'), String(params.resolution ?? '2K'))
    }
    delete params.custom_size
    delete params.aspect_ratio
    delete params.resolution
    if ((params.output_format ?? 'png') === 'png') delete params.output_compression
    if (native) return { model: alias, prompt, ...params, ...(media.length ? { images: urls } : {}) }
  } else {
    if (guided) {
      const instructions = [
        frames.has('first_frame') && `以${frames.get('first_frame')}作为开始画面`,
        frames.has('last_frame') && `以${frames.get('last_frame')}作为结束画面`,
      ].filter(Boolean).join('，')
      prompt = `视频${instructions}。尽量保持对应画面的构图和主体外观一致。` + (prompt.trim() ? '\n' + prompt : '')
    }
    const operation = params.omni_reference_task_type
    const before = params.extend_direction === 'before'
    delete params.extend_direction
    delete params.omni_reference_task_type
    if ('audio' in params) { params.generate_audio = params.audio; delete params.audio }
    if (operation === 'edit' || operation === 'extend') {
      params.omni_reference_task_type = operation
      params.ratio = 'adaptive'
      if (operation === 'edit') params.duration = -1
      prompt = (operation === 'edit' ? '编辑视频 1。' : before ? '向前延长视频 1。' : '向后延长视频 1。') + prompt
    } else if (!native && alias === 'mm-eva-sd-2.5' && (guided || refs.some(r => r.mediaRole.startsWith('reference_')))) {
      params.omni_reference_task_type = 'reference'
    }
    if (!guided && refs.some(r => r.mediaRole === 'first_frame' || (alias === 'mm-h3' && r.mediaRole === 'last_frame'))) params.ratio = 'adaptive'
    if (sample) { params.resolution = '480p'; params.draft = true }
  }
  const omitText = model.kind === 'video' && alias !== 'mm-h3' && refs.some(r => r.mediaRole === 'first_frame') && !prompt.trim()
  const content = omitText ? media : [{ type: 'text', text: prompt }, ...media]
  if (native) return { model: alias, content, ...params }
  return { model: alias, messages: [{ role: 'user', content: media.length ? content : prompt }], ...params }
}
