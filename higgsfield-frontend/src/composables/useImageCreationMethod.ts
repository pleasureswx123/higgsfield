import { computed, ref, watch, type Ref } from 'vue'
import type { DraftReference, ModelCapability } from '@/api/creation'
import type { PromptDocument } from '@/utils/promptDocument'

export function useImageCreationMethod(selected: Ref<ModelCapability | null>, references: Ref<DraftReference[]>, promptDocument: Ref<PromptDocument>) {
  const wantsImageEdit = ref(false)
  const imageRole = computed(() => selected.value?.kind === 'image' ? selected.value.referenceRules.roles.reference_image : undefined)
  const imageEdit = computed(() => selected.value?.kind === 'image' && Boolean(imageRole.value?.maxCount)
    && (wantsImageEdit.value || references.value.length > 0 || (imageRole.value?.minCount ?? 0) > 0))
  let editDraft: { references: DraftReference[]; prompt: typeof promptDocument.value; text: string } | undefined
  function resetImageMethod() {
    wantsImageEdit.value = false
    editDraft = undefined
  }
  watch(() => selected.value?.versionId, resetImageMethod)
  function switchImageMethod(edit: boolean) {
    if (edit === imageEdit.value || !imageRole.value?.maxCount) return
    if (!edit) {
      if (imageRole.value.minCount > 0) return
      const previous = { references: references.value, prompt: promptDocument.value }
      references.value = []
      promptDocument.value = { ...previous.prompt, content: previous.prompt.content.map(paragraph => ({
        ...paragraph, content: paragraph.content.filter(node => node.type !== 'mention'),
      })) }
      editDraft = { ...previous, text: JSON.stringify(promptDocument.value) }
    } else if (editDraft) {
      references.value = editDraft.references
      if (JSON.stringify(promptDocument.value) === editDraft.text) promptDocument.value = editDraft.prompt
      editDraft = undefined
    }
    wantsImageEdit.value = edit
  }
  return { imageRole, imageEdit, switchImageMethod, resetImageMethod }
}
