import { onBeforeUnmount, ref } from 'vue'
import { readTrashDetail, readTrashPreview, type TrashDetail, type TrashEntry } from '@/api/projectTrash'

export function useTrashPreview(projectId: string, item: TrashEntry) {
  const detail = ref<TrashDetail>()
  const url = ref('')
  const error = ref('')
  const loading = ref(false)
  const controller = new AbortController()
  const { signal } = controller

  async function load() {
    if (url.value) URL.revokeObjectURL(url.value)
    url.value = ''
    loading.value = true
    error.value = ''
    try {
      detail.value = await readTrashDetail(projectId, item.id, signal)
      if (signal.aborted) return
      const reader = item.kind === 'element' && detail.value.mimeType ? readTrashPreview :
        item.kind === 'asset' && ['image', 'video', 'audio'].includes(item.mediaType ?? '') ? readTrashPreview : null
      if (!reader) return
      const blob = await reader(projectId, item.id, signal)
      if (!signal.aborted) url.value = URL.createObjectURL(blob)
    } catch (cause) {
      if (!signal.aborted) error.value = cause instanceof Error ? cause.message : '预览加载失败，请重试。'
    } finally {
      loading.value = false
    }
  }
  onBeforeUnmount(() => {
    controller.abort()
    if (url.value) URL.revokeObjectURL(url.value)
  })
  void load()
  return { detail, url, error, loading, load }
}
