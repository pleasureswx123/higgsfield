import { computed, ref, shallowRef, watch } from 'vue'
import { referenceStatus, type PreparedReference, type VideoReferenceInput } from '@/api/generations'
import { useAuthStore } from '@/stores/auth'

export function identifyReference(message: string, references: VideoReferenceInput['references'],
  labels: Map<string, string>, names: Record<string, string | undefined>) {
  return message.replace(/^第 (\d+) 项参考素材/u, (prefix, number) => {
    const item = references.find(row => row.ordinal === Number(number) - 1)
    if (!item) return prefix
    const alias = item.elementRevisionId && labels.get(item.referenceKey)
    const name = alias ? '@' + alias : names[item.assetVersionId]
    return name ? prefix + '（' + name + '）' : prefix
  })
}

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
  const confirmed = ref(false)
  let statusOnly = false
  let manualCheck = false
  const signature = computed(() => JSON.stringify(input()))
  let renewed = false
  watch([signature, () => auth.token], () => { renewed = false; statusOnly = false }, { flush: 'sync' })
  watch([signature, () => auth.token, retry, canDownload], ([snapshot, token, , includeUrls], _, cleanup) => {
    confirmed.value = false
    rows.value = []
    status.value = label.value = ''
    retryable.value = false
    if (!snapshot) return
    const payload: VideoReferenceInput = JSON.parse(snapshot)
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    let attempts = 0
    const manual = manualCheck
    manualCheck = false
    let retries = 0
    // 网络或回执短暂异常时只读复核，绝不重发生成或注册请求。
    function retryStatus(detail: string, transient = true) {
      if (transient && retries < 2) {
        block('正在复核…', detail + '，正在重新检查…')
        timer = setTimeout(load, 1500 * ++retries)
      } else {
        block('素材待核实', detail + '，请重新检查', true)
      }
    }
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
      confirmed.value = false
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
        const startedDuringPreparation = manual && preparing()
        const { data } = await referenceStatus(payload, controller.signal, includeUrls)
        if (controller.signal.aborted) return
        if (startedDuringPreparation || (manual && preparing())) {
          const rows = data.rows || []
          const pending = rows.find(row => row.state !== 'ready')
          const stage = pending?.state === 'registering' ? '正在核查原注册…' :
            pending?.state === 'unregistered' ? '正在准备注册…' :
            pending?.state === 'pending' ? '正在准备上传…' :
            pending?.state === 'processing' ? '正在审核素材…' :
            pending?.state === 'expired' ? '正在更新素材…' : '正在核验素材…'
          block(stage)
          timer = setTimeout(load, 3000)
          return
        }
        if (data.required === false) {
          confirmed.value = true
          block('')
          return
        }
        const matched = payload.references.map(item => data.rows.find(row =>
          row.ordinal === item.ordinal && row.assetVersionId === item.assetVersionId))
        rows.value = matched.filter((row): row is PreparedReference => Boolean(row))
        const failed = rows.value.find(row => row.state === 'failed')
        if (failed) {
          block('请更换参考素材', '第 ' + (failed.ordinal + 1) + ' 项参考素材，审核失败，' + (failed.reason || '请更换参考素材'), true)
          discardExpiredUrls()
          return
        }
        const expires = Math.min(...rows.value.map(row => row.validUntil ? Date.parse(row.validUntil) : Infinity))
        const invalid = matched.findIndex(row => !row || row.state === 'unknown' ||
          (row.validUntil && Number.isNaN(Date.parse(row.validUntil))) ||
          (includeUrls && row.state === 'ready' && !row.url))
        if (!data.required || !matched.length || invalid >= 0) {
          const item = payload.references[invalid]
          retryStatus(item ? '第 ' + (item.ordinal + 1) + ' 项参考素材，' +
            (matched[invalid]?.reason || '未能确认素材状态') : '未能确认所有参考素材')
          return
        }
        const states = new Set(rows.value.map(row => row.state))
        if (states.size === 1 && states.has('ready') && expires > Date.now()) {
          confirmed.value = true
          statusOnly = false
          retries = 0
          block('')
          renewed = false
          atExpiry(expires, refreshExpired)
          return
        }
        if (states.has('expired') || expires <= Date.now()) {
          if (statusOnly || retries > 0) {
            const expired = rows.value.find(row => row.state === 'expired' ||
              (row.validUntil && Date.parse(row.validUntil) <= Date.now()))
            block('素材已过期', (expired ? '第 ' + (expired.ordinal + 1) + ' 项参考素材，' : '') +
              '素材地址已失效，请重新检查', true)
            return
          }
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
          const item = rows.value.find(row => row.state !== 'ready')
          const reason = item && ({ pending: '上传尚未完成', registering: '注册尚未完成',
            unregistered: '尚未注册', processing: '仍在审核', expired: '已失效' } as Record<string, string>)[item.state]
          block('素材待核实', (item ? '第 ' + (item.ordinal + 1) + ' 项参考素材，' : '') +
            (reason || '素材尚未就绪') + '，请重新检查', true)
          return
        }
        timer = setTimeout(load, 3000)
      } catch (cause) {
        if (!controller.signal.aborted) {
          rows.value = []
          const failure = cause as { code?: number; errorCode?: string }
          const code = failure?.code ?? 0
          retryStatus('无法核对素材状态', [0, 408, 429, 500, 502, 503, 504].includes(code) ||
            failure?.errorCode === 'REFERENCE_CHECK_FAILED')
        }
      }
    }
    block(manual ? '正在核验素材…' : '检查素材…')
    if (token) timer = setTimeout(load, 400)
    cleanup(() => { clearTimeout(timer); controller.abort() })
  }, { immediate: true, flush: 'sync' })
  function recheckStatus() {
    statusOnly = true
    retry.value++
  }
  function refresh() {
    if (preparing()) {
      // 复用进行中的准备请求，恢复状态轮询，不重启上传或注册。
      if (retryable.value) {
        manualCheck = true
        retry.value++
      }
      return
    }
    statusOnly = false
    renewed = false
    manualCheck = !rows.value.some(row => row.state === 'failed')
    if (manualCheck) {
      renewed = true
      renew()
    }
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
  return { rows: visibleRows, status, label, retryable, refresh, confirmed, recheckStatus }
}
