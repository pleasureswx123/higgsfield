import { computed, ref, watch, type Ref } from 'vue'
import type { DraftReference, ModelCapability } from '@/api/creation'
import type { PromptDocument } from '@/utils/promptDocument'
import { fromEditorDocument, toEditorDocument } from '@/utils/promptEditorDocument'

export type CreationMethod = 'free' | 'frames' | 'edit' | 'extend'
export function isH3(model: ModelCapability | null | undefined) {
  return model?.menuMeta?.family === 'H3' || Boolean(model?.menuMeta?.aliases?.includes('mm-h3'))
}
export const frameRoles = ['first_frame', 'last_frame'] as const
const isFrame = (role: string) => role === 'first_frame' || role === 'last_frame'

export function useVideoCreationMethod(model: Ref<ModelCapability | null>, references: Ref<DraftReference[]>, prompt: Ref<PromptDocument>, storedMethod: () => unknown = () => undefined, sourceVideo?: Ref<string | null>) {
  const available = computed(() => isH3(model.value) || Boolean(model.value?.videoReferenceMode?.adaptiveFrameRatio && model.value.referenceRules.roles.last_frame?.maxCount))
  const method = ref<CreationMethod>('free')
  const frames = computed(() => available.value && method.value === 'frames')
  const inputModel = computed(() => {
    const current = model.value
    if (!current || !available.value) return current
    const roles = Object.fromEntries(Object.entries(current.referenceRules.roles).filter(([role]) => isFrame(role) === frames.value))
    return { ...current, inputMethod: method.value, referenceRules: { ...current.referenceRules, roles } }
  })
  const saved = new Map<CreationMethod, { references: DraftReference[]; prompt: PromptDocument; sourceVideo?: string | null }>()
  function reset() {
    saved.clear()
    const stored = storedMethod()
    method.value = references.value.some(item => isFrame(item.mediaRole)) ? 'frames' : isH3(model.value) ? 'free' : stored === 'edit' || stored === 'extend' ? stored : 'free'
  }
  watch([() => model.value?.versionId, available], reset, { immediate: true })
  function switchMethod(next: CreationMethod) {
    if (!available.value || next === method.value) return
    const inactive = saved.get(next)
    const previous = { references: references.value, prompt: prompt.value, sourceVideo: sourceVideo?.value }
    // 普通描述随方式切换；带有素材引用的文档与所属素材一起恢复，避免同号引用串用。
    const hasMentions = (doc: PromptDocument) => doc.content.some(p => p.content.some(n => n.type === 'mention'))
    const independent = [method.value, next].some(value => value === 'edit' || value === 'extend')
    references.value = inactive?.references ?? []
    if (sourceVideo) sourceVideo.value = inactive?.sourceVideo ?? null
    if (independent) {
      prompt.value = inactive?.prompt ?? { ...previous.prompt, content: [{ type: 'paragraph', content: [] }] }
    } else {
      prompt.value = inactive && (hasMentions(inactive.prompt) || hasMentions(previous.prompt))
        ? inactive.prompt : withoutMentions(previous.prompt)
    }
    saved.set(method.value, previous)
    method.value = next
  }
  return { available, method, frames, inputModel, switchMethod, reset }
}

function withoutMentions(prompt: PromptDocument) {
  const document = toEditorDocument(prompt)
  for (const paragraph of document.content ?? [])
    paragraph.content = paragraph.content?.filter(node => node.type !== 'mention')
  return fromEditorDocument(document, [])
}
