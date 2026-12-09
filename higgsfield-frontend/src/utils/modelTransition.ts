import type { DraftReference, ModelCapability, ParameterRule, Scalar } from '@/api/creation'

function accepts(rule: ParameterRule, value: Scalar): boolean {
  if (rule.enum && !rule.enum.includes(value)) return false
  if (rule.type === 'boolean') return typeof value === 'boolean'
  if (rule.type === 'string') return typeof value === 'string' &&
    (rule.minLength == null || [...value].length >= rule.minLength) &&
    (rule.maxLength == null || [...value].length <= rule.maxLength)
  return typeof value === 'number' && Number.isFinite(value) &&
    (rule.type !== 'integer' || Number.isInteger(value)) &&
    (rule.minimum == null || value >= rule.minimum) &&
    (rule.maximum == null || value <= rule.maximum)
}

export function modelReferences(model: ModelCapability | null, references: DraftReference[]): DraftReference[] {
  if (!model || model.referenceRules.roles.reference_person || !model.referenceRules.roles.reference_image ||
      !references.some(item => item.mediaRole === 'reference_person')) return references
  return references.map(item => item.mediaRole === 'reference_person' ? { ...item, mediaRole: 'reference_image' } : item)
}

/** 只比较客户端已知能力；引用授权和实际媒体规格仍由服务端预检。 */
export function modelTransition(
  model: ModelCapability | null,
  parameters: Record<string, Scalar>,
  references: DraftReference[],
  initialSelection = true,
) {
  const next = { ...(model?.defaultParameters || {}) }
  if (initialSelection && model?.kind === 'video') {
    for (const name of ['duration', 'duration_seconds']) {
      if (model.parametersSchema.properties[name]?.enum?.includes(-1)) next[name] = -1
    }
  }
  // 图片创作首次选择模型时默认正方形；下方仍优先保留已有合法参数。
  if (initialSelection && model?.kind === 'image' && model.parametersSchema.properties.aspect_ratio?.enum?.includes('1:1')) {
    next.aspect_ratio = '1:1'
  }
  for (const [name, value] of Object.entries(parameters)) {
    const rule = model?.parametersSchema.properties[name]
    if (rule && accepts(rule, value)) next[name] = value
  }
  const nextReferences = modelReferences(model, references)
  const referenceWarnings: string[] = []
  if (model) {
    if (references.length > model.referenceRules.maxTotal) referenceWarnings.push('已有引用超过目标模型总数上限。')
    const types: Record<string, string> = { reference_image: 'image', first_frame: 'image', last_frame: 'image', reference_person: 'image', reference_video: 'video', reference_audio: 'audio' }
    const counts = new Map<string, number>()
    for (const item of nextReferences) counts.set(item.mediaRole, (counts.get(item.mediaRole) || 0) + 1)
    for (const [role, count] of counts) {
      const rule = model.referenceRules.roles[role]
      if (!rule || !rule.mediaTypes.includes(types[role] || '') || count > rule.maxCount)
        referenceWarnings.push(`已有 ${role} 引用与目标模型不兼容。`)
    }
  }
  return { parameters: next, references: nextReferences, referenceWarnings }
}
