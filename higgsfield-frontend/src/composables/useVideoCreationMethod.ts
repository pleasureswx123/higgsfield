import { computed, ref, watch, type Ref } from 'vue'
import type { DraftReference, ModelCapability } from '@/api/creation'
import type { PromptDocument } from '@/utils/promptDocument'

export type CreationMethod = 'free' | 'frames'
export const frameRoles = ['first_frame', 'last_frame'] as const
const isFrame = (role: string) => role === 'first_frame' || role === 'last_frame'

export function useVideoCreationMethod(model: Ref<ModelCapability | null>, references: Ref<DraftReference[]>, prompt: Ref<PromptDocument>) {
  const available = computed(() => Boolean(model.value?.videoReferenceMode?.adaptiveFrameRatio && model.value.referenceRules.roles.last_frame?.maxCount))
  const method = ref<CreationMethod>('free')
  const frames = computed(() => available.value && method.value === 'frames')
  const inputModel = computed(() => {
    const current = model.value
    if (!current || !available.value) return current
    const roles = Object.fromEntries(Object.entries(current.referenceRules.roles).filter(([role]) => isFrame(role) === frames.value))
    return { ...current, referenceRules: { ...current.referenceRules, roles } }
  })
  let inactive: { references: DraftReference[]; prompt: PromptDocument } | undefined
  function reset() {
    inactive = undefined
    method.value = references.value.some(item => isFrame(item.mediaRole)) ? 'frames' : 'free'
  }
  watch([() => model.value?.versionId, available], reset, { immediate: true })
  function switchMethod(next: CreationMethod) {
    if (!available.value || next === method.value) return
    const previous = { references: references.value, prompt: prompt.value }
    // 普通描述随方式切换；带有素材引用的文档与所属素材一起恢复，避免同号引用串用。
    const hasMentions = (doc: PromptDocument) => doc.content.some(p => p.content.some(n => n.type === 'mention'))
    const nextPrompt = inactive && (hasMentions(inactive.prompt) || hasMentions(previous.prompt))
      ? inactive.prompt
      : { ...previous.prompt, content: previous.prompt.content.map(p => ({ ...p, content: p.content.filter(n => n.type !== 'mention') })) }
    references.value = inactive?.references ?? []
    prompt.value = nextPrompt
    inactive = previous
    method.value = next
  }
  return { available, method, frames, inputModel, switchMethod, reset }
}
