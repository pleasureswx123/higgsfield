import { computed, ref, watch, type Ref } from 'vue'
import type { ModelCapability } from '@/api/creation'

export function useImageCreationMethod(selected: Ref<ModelCapability | null>) {
  const wantsImageEdit = ref(false)
  const imageRole = computed(() => selected.value?.kind === 'image' ? selected.value.referenceRules.roles.reference_image : undefined)
  const imageEdit = computed(() => selected.value?.kind === 'image' && Boolean(imageRole.value?.maxCount)
    && (wantsImageEdit.value || (imageRole.value?.minCount ?? 0) > 0))
  function resetImageMethod() {
    wantsImageEdit.value = false
  }
  watch(() => selected.value?.versionId, resetImageMethod)
  function switchImageMethod(edit: boolean) {
    if (edit === imageEdit.value || !imageRole.value?.maxCount) return
    if (!edit && imageRole.value.minCount > 0) return
    wantsImageEdit.value = edit
  }
  return { imageRole, imageEdit, switchImageMethod, resetImageMethod }
}
