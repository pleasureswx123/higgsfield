import { computed, ref, type Ref } from 'vue'
import type { ModelCapability } from '@/api/creation'

export function useImageCreationMethod(selected: Ref<ModelCapability | null>,
  selection: Ref<{ sourceVersionId: string | null } | null | undefined> = ref(null), firstImage: () => string | null = () => null) {
  const imageRole = computed(() => selected.value?.kind === 'image' ? selected.value.referenceRules.roles.reference_image : undefined)
  const imageEdit = computed(() => selected.value?.kind === 'image' && Boolean(imageRole.value?.maxCount)
    && (Boolean(selection.value) || (imageRole.value?.minCount ?? 0) > 0))
  function resetImageMethod() {
    if (selection.value) selection.value = null
  }
  function switchImageMethod(edit: boolean) {
    if (edit === imageEdit.value || !imageRole.value?.maxCount) return
    if (!edit && imageRole.value.minCount > 0) return
    selection.value = edit ? { sourceVersionId: firstImage() } : null
  }
  return { imageRole, imageEdit, switchImageMethod, resetImageMethod }
}
