import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { readElement, type ElementDetail, type ElementRecord } from '@/api/elements'
import { useReferencePreview } from './useReferencePreview'
import { useElementPreviewDownload } from './useElementPreviewDownload'
import { studioMessage } from '@/utils/studioMessage'
import { useAuthStore } from '@/stores/auth'

export function useElementDetail(row: Pick<ElementRecord, 'id' | 'projectId'>, initial?: string) {
  const auth = useAuthStore()
  const data = ref<ElementDetail>()
  const error = ref('')
  const version = ref('')
  const element = computed(() => data.value?.element)
  const revision = computed(() => data.value?.currentRevision)
  const preview = useReferencePreview(() => true)
  const download = useElementPreviewDownload(() => Boolean(element.value?.allowedActions?.includes('asset:download')))
  watch(download.message, message => { if (message) studioMessage.error(message) })
  let controller: AbortController | undefined

  function select(id: string) {
    if (!revision.value?.media.some(item => item.assetVersionId === id)) return
    version.value = id
    void preview.show({ displayName: data.value!.element.name, assetVersionIds: [id], allowedMediaRoles: [],
      elementRevisionId: revision.value.id })
  }
  async function load() {
    controller?.abort()
    preview.close()
    data.value = undefined
    error.value = ''
    const request = new AbortController()
    controller = request
    try {
      const result = await readElement(row.id, request.signal)
      if (request.signal.aborted) return
      if (result.data.element.projectId !== row.projectId) throw new Error('此元素不属于当前项目')
      data.value = result.data
      const media = result.data.currentRevision.media
      const first = media.find(item => item.assetVersionId === initial) ?? media.find(item => item.isPrimary) ?? media[0]
      if (first) select(first.assetVersionId)
    } catch (cause) {
      if (!request.signal.aborted) error.value = cause instanceof Error ? cause.message : '无法读取元素'
    }
  }
  watch(() => [auth.token, JSON.stringify(auth.user?.permissions)], load, { immediate: true })
  onBeforeUnmount(() => controller?.abort())
  return { element, revision, error, load, preview, select, version, download }
}
