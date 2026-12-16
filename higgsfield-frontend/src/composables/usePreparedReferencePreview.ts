import { computed, ref, shallowRef, watch } from 'vue'
import { referenceStatus, type PreparedReference, type VideoReferenceInput } from '@/api/generations'
import { useAuthStore } from '@/stores/auth'

/** 核验按当前素材和下载权限取一次结果。地址只保留在本轮内存中，面板开关只控制展示。 */
export function usePreparedReferencePreview(
  input: () => VideoReferenceInput | undefined,
  preparing: () => boolean,
  canDownload: () => boolean,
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
  watch([signature, () => auth.token, retry, canDownload], ([snapshot, token, , includeUrls], _, cleanup) => {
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
    // 部分链接有效期超过浏览器单次定时上限，分段等待，避免提前触发续期。
    function atExpiry(until: number, action: () => void) {
      if (!Number.isFinite(until) || controller.signal.aborted) return
      const remaining = until - Date.now()
      if (remaining <= 0) action()
      else timer = setTimeout(() => atExpiry(until, action), Math.min(remaining, 2147483647))
    }
    function refreshExpired() {
      if (controller.signal.aborted) return
      rows.value = []
      block('更新地址中…')
      renew()
      timer = setTimeout(load, 1000)
    }
    // 有素材被拒时保留拒绝原因，只撤下各自过期的临时地址，不重新送审。
    function discardExpiredUrls() {
      if (controller.signal.aborted) return
      const now = Date.now()
      let next = Infinity
      rows.value = rows.value.map(row => {
        if (!row.url || !row.validUntil) return row
        const until = Date.parse(row.validUntil)
        if (!(until > now)) return { ...row, url: undefined }
        next = Math.min(next, until)
        return row
      })
      atExpiry(next, discardExpiredUrls)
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
          discardExpiredUrls()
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
          atExpiry(expires, refreshExpired)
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
  const visibleRows = computed(() => {
    if (showUrls() && canDownload()) return rows.value
    return rows.value.map(row => {
      const copy = { ...row }
      delete copy.url
      return copy
    })
  })
  return { rows: visibleRows, status, label, retryable, refresh }
}
