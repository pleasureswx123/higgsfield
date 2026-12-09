import type { DraftBody, DraftReference, ModelCapability } from '@/api/creation'
import { imageSize } from './imageSize'

/** 仅投影创作栏当前参数。引用地址在执行阶段才可用，按媒体序号使用占位符。 */
export function generationRequestPreview(model: ModelCapability, body: DraftBody, refs: DraftReference[], sample: boolean) {
  if (!model.requestPreview) return null
  const { model: alias, native } = model.requestPreview
  const params = { ...model.defaultParameters, ...body.parameters }
  if (['mm-eva-sd-2.5', 'mm-nova-sd-2.5'].includes(alias)) delete params.bitrate_mode
  const labels = new Map<string, string>()
  const mentions = new Map<string, Set<string>>()
  const media = []
  const counts = { 图片: 0, 视频: 0, 音频: 0 }
  for (const ref of [...refs].sort((a, b) => a.ordinal - b.ordinal)) {
    const role = ref.mediaRole
    const identity = ref.assetVersionId + '/' + role
    let label = labels.get(identity)
    if (!label) {
      const kind = role === 'reference_video' ? '视频' : role === 'reference_audio' ? '音频' : '图片'
      label = kind + ' ' + (++counts[kind])
      labels.set(identity, label)
      const type = { 图片: 'image_url', 视频: 'video_url', 音频: 'audio_url' }[kind]
      media.push({ type, [type]: { url: '[' + label + '地址已脱敏]' }, ...(model.kind === 'video' ? { role: role === 'reference_person' ? 'reference_image' : role } : {}) })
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
    if (native) return { model: alias, prompt, ...params, ...(media.length ? { images: [...labels.values()].map(name => '[' + name + '地址已脱敏]') } : {}) }
  } else {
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
    } else if (!native && alias === 'mm-eva-sd-2.5' && refs.some(r => r.mediaRole.startsWith('reference_'))) {
      params.omni_reference_task_type = 'reference'
    }
    if (refs.some(r => r.mediaRole === 'first_frame' || (alias === 'mm-h3' && r.mediaRole === 'last_frame'))) params.ratio = 'adaptive'
    if (sample) { params.resolution = '480p'; params.draft = true }
  }
  const omitText = model.kind === 'video' && alias !== 'mm-h3' && refs.some(r => r.mediaRole === 'first_frame') && !prompt.trim()
  const content = omitText ? media : [{ type: 'text', text: prompt }, ...media]
  if (native) return { model: alias, content, ...params }
  return { model: alias, messages: [{ role: 'user', content: media.length ? content : prompt }], ...params }
}
