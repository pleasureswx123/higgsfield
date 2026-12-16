import { onBeforeUnmount, onDeactivated, ref, shallowRef, watch } from 'vue'
import { readMedia, readAssetVersion, type Asset } from '@/api/assets'
import type { ReferenceCandidate } from '@/api/references'
import { useAuthStore } from '@/stores/auth'

/** 预览固定素材版本；离开选择器或授权变化时取消读取并释放文件。 */
export function useReferencePreview(visible: () => boolean, videoModelVersion?: () => string | undefined, withDetail = false) {
  const auth = useAuthStore()
  const detail = ref<Asset>()
  const audioBlob = shallowRef<Blob>()
  const candidate = ref<Pick<ReferenceCandidate, 'displayName' | 'assetVersionIds' | 'primaryAssetVersionId' | 'allowedMediaRoles' | 'elementRevisionId'> | null>(null)
  const url = ref(''), error = ref(''), loading = ref(false)
  let controller: AbortController | undefined
  function close() {
    controller?.abort()
    detail.value = undefined
    audioBlob.value = undefined
    if (url.value) URL.revokeObjectURL(url.value)
    url.value = ''; error.value = ''; loading.value = false; candidate.value = null
  }
  async function show(row: Pick<ReferenceCandidate, 'displayName' | 'assetVersionIds' | 'primaryAssetVersionId' | 'allowedMediaRoles' | 'elementRevisionId'>) {
    close()
    if (!visible() || !auth.token) return
    candidate.value = row
    const version = row.primaryAssetVersionId || row.assetVersionIds[0]
    if (!version) { error.value = '此候选没有可预览的素材'; return }
    const reader = new AbortController(); controller = reader; loading.value = true
    try {
      const [blob, metadata] = await Promise.all([
        readMedia(version, false, reader.signal, () => {}, videoModelVersion?.(), row.elementRevisionId),
        withDetail ? readAssetVersion(version, reader.signal, row.elementRevisionId) : undefined,
      ])
      if (!reader.signal.aborted) detail.value = metadata?.data
      if (!reader.signal.aborted) {
        if (row.allowedMediaRoles.includes('reference_audio')) audioBlob.value = blob
        url.value = URL.createObjectURL(blob)
      }
    } catch (cause) {
      if (!reader.signal.aborted) error.value = cause instanceof Error ? cause.message : '预览读取失败'
    } finally { if (!reader.signal.aborted) loading.value = false }
  }
  watch(() => [visible(), videoModelVersion?.(), auth.token, JSON.stringify(auth.user?.permissions || [])], close)
  onDeactivated(close)
  onBeforeUnmount(close)
  return { candidate, detail, url, audioBlob, error, loading, show, close }
}
