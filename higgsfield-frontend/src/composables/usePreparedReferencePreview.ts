import { computed, ref, shallowRef, watch } from 'vue'
import { previewReferences, type PreparedReference, type VideoReferenceInput } from '@/api/generations'
import { useAuthStore } from '@/stores/auth'

/** 链接只保留在当前打开的预览中，切换身份、模型或素材立即清除。 */
export function usePreparedReferencePreview(input: () => VideoReferenceInput | undefined, preparing: () => boolean) {
  const auth = useAuthStore()
  const rows = shallowRef<PreparedReference[]>([])
  const status = ref('')
  const retry = ref(0)
  const signature = computed(() => JSON.stringify(input()))
  watch([signature, () => auth.token, retry], ([snapshot], _, cleanup) => {
    rows.value = []
    status.value = ''
    if (!snapshot || !auth.token) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    let attempts = 0
    status.value = '正在核对地址'
    async function load() {
      if (controller.signal.aborted) return
      try {
        const { data } = await previewReferences(JSON.parse(snapshot!), controller.signal)
        if (controller.signal.aborted) return
        rows.value = data
        status.value = data.length ? '' : '当前通道暂无可预览地址'
        const pending = data.some(row => ['pending', 'unregistered', 'registering', 'processing'].includes(row.state))
        const expires = Math.min(...data.map(row => row.validUntil ? Date.parse(row.validUntil) : Infinity))
        const delay = pending && (++attempts < 6 || preparing()) ? 3000 : Infinity
        if (Number.isFinite(Math.min(delay, expires))) {
          timer = setTimeout(load, Math.max(1000, Math.min(delay, expires - Date.now(), 2147483647)))
        }
      } catch {
        if (!controller.signal.aborted) {
          rows.value = []
          status.value = '暂时无法核对地址，请检查素材和下载权限'
        }
      }
    }
    timer = setTimeout(load, 350)
    cleanup(() => { clearTimeout(timer); controller.abort() })
  }, { immediate: true, flush: 'sync' })
  return { rows, status, refresh: () => { retry.value++ } }
}
