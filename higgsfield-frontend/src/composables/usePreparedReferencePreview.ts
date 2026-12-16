import { computed, ref, shallowRef, watch } from 'vue'
import { referenceStatus, type PreparedReference, type VideoReferenceInput } from '@/api/generations'
import { useAuthStore } from '@/stores/auth'

/** 核验独立于预览。关闭预览时立即释放签名链接，任何旧通道的响应都不能解锁生成。 */
export function usePreparedReferencePreview(
  input: () => VideoReferenceInput | undefined,
  preparing: () => boolean,
  showUrls: () => boolean,
  renew: () => void,
) {
  const auth = useAuthStore()
  const rows = shallowRef<PreparedReference[]>([])
  const status = ref('')
  const label = ref('')
  const retryable = ref(false)
  const retry = ref(0)
  const signature = computed(() => JSON.stringify(input()))
  let renewed = false
  watch([signature, () => auth.token], () => { renewed = false }, { flush: 'sync' })
  watch([signature, () => auth.token, retry, showUrls], ([snapshot, token, , includeUrls], _, cleanup) => {
    rows.value = []
    status.value = label.value = ''
    retryable.value = false
    if (!snapshot) return
    const payload: VideoReferenceInput = JSON.parse(snapshot)
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    let attempts = 0
    function block(button: string, detail = button, retry = false) {
      label.value = button
      status.value = detail
      retryable.value = retry
    }
    function refreshExpired() {
      if (controller.signal.aborted) return
      rows.value = []
      block('更新地址中…')
      renew()
      timer = setTimeout(load, 1000)
    }
    async function load() {
      if (controller.signal.aborted) return
      try {
        const { data } = await referenceStatus(payload, controller.signal, includeUrls)
        if (controller.signal.aborted) return
        if (data.required === false) {
          block('')
          return
        }
        const matched = payload.references.map(item => data.rows.find(row =>
          row.ordinal === item.ordinal && row.assetVersionId === item.assetVersionId))
        rows.value = matched.filter((row): row is PreparedReference => Boolean(row))
        const failed = rows.value.find(row => row.state === 'failed')
        if (failed) {
          block('请更换参考素材', '第 ' + (failed.ordinal + 1) + ' 项审核失败，' + (failed.reason || '请更换参考素材'), true)
          return
        }
        const expires = Math.min(...rows.value.map(row => row.validUntil ? Date.parse(row.validUntil) : Infinity))
        if (!data.required || !matched.length || matched.some(row => !row || row.state === 'unknown') ||
          Number.isNaN(expires) || (includeUrls && rows.value.some(row => row.state === 'ready' && !row.url))) {
          block('素材待核实', '未能确认所有参考素材，请重新检查', true)
          return
        }
        const states = new Set(rows.value.map(row => row.state))
        if (states.size === 1 && states.has('ready') && expires > Date.now()) {
          block('')
          renewed = false
          if (Number.isFinite(expires)) timer = setTimeout(refreshExpired, Math.min(expires - Date.now(), 2147483647))
          return
        }
        if (states.has('expired') || expires <= Date.now()) {
          if (!renewed && !preparing()) {
            renewed = true
            refreshExpired()
            return
          }
          block('更新地址中…')
        } else if (states.has('pending')) block('上传素材中…')
        else if (states.has('registering') || states.has('unregistered')) block('注册素材中…')
        else block('审核素材中…')
        if (!preparing() && ++attempts >= 20) {
          block('素材待核实', '素材尚未就绪，请重新检查', true)
          return
        }
        timer = setTimeout(load, 3000)
      } catch {
        if (!controller.signal.aborted) {
          rows.value = []
          block('检查未完成', '无法核对素材状态，请重新检查', true)
        }
      }
    }
    block('检查素材…')
    if (token) timer = setTimeout(load, 400)
    cleanup(() => { clearTimeout(timer); controller.abort() })
  }, { immediate: true, flush: 'sync' })
  function refresh() {
    renewed = false
    if (!rows.value.some(row => row.state === 'failed')) renew()
    retry.value++
  }
  return { rows, status, label, retryable, refresh }
}
