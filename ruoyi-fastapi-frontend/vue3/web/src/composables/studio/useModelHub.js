import { ref, computed, watch, onMounted, onActivated, onDeactivated, onBeforeUnmount } from 'vue'
import useUserStore from '@/store/modules/user'
import { readKeyForCopy } from '@/api/studio/providers'
import { ElMessage } from 'element-plus'
import * as api from '@/api/studio/modelSetup'
import { setupRows } from '@/utils/modelSetup'
import { modelHubState, toggleModelRoutes, usesGatewayCatalog } from '@/utils/modelHub'

export function useModelHub() {
  const user = useUserStore()
  const connections = ref([]), selected = ref(''), models = ref([]), loading = ref(false), error = ref('')
  const search = ref(''), kind = ref('')
  const can = permission => user.permissions.includes('*:*:*') || user.permissions.includes(permission)
  const connection = computed(() => connections.value.find(row => row.id === selected.value))
  const copyingKey = ref('')
  async function copyKey(versionId) {
    if (!connection.value?.canCopyKey || copyingKey.value) return
    if (!navigator.clipboard?.writeText) return ElMessage.warning('请通过 HTTPS 或 localhost 打开管理端以复制密钥')
    const connectionId = selected.value, token = user.token
    copyingKey.value = versionId
    try {
      const result = await readKeyForCopy(connectionId, versionId)
      if (!active || user.token !== token || selected.value !== connectionId) return
      await navigator.clipboard.writeText(result.data)
      ElMessage.success('API Key 已复制')
    } catch {
      ElMessage.error('复制失败，请检查密钥状态和浏览器剪贴板权限')
    } finally {
      copyingKey.value = ''
    }
  }
  const visible = computed(() => models.value.filter(row => (!kind.value || row.kind === kind.value)
    && `${row.displayName} ${row.code}`.toLowerCase().includes(search.value.trim().toLowerCase())))
  const changing = ref(''), changeError = ref('')
  let changeAttempt
  let identity = 0
  async function toggle(row) {
    if (changing.value || !can('provider:route')) return
    const ticket = identity, token = user.token
    const current = () => active && identity === ticket && user.token === token
    changing.value = row.id; changeError.value = ''
    try {
      if (changeAttempt && changeAttempt.modelId !== row.id) throw new Error('上一项操作结果尚未确认，请先重试原模型')
      if (!changeAttempt) {
        const config = (await api.getPlatformRouting()).data
        if (!current()) return
        const enabled = !row.enabled
        changeAttempt = { modelId: row.id, payload: toggleModelRoutes(config, row.id, enabled), key: crypto.randomUUID() }
      }
      await api.savePlatformRouting(changeAttempt.payload, changeAttempt.key)
      if (!current()) return
      changeAttempt = undefined
      await load()
    } catch (cause) {
      if (!current()) return
      if (cause?.code === 601 || cause?.response?.status === 422) changeAttempt = undefined
      changeError.value = cause?.message || '操作未完成，请重试确认原请求'
    }
    finally { if (current()) changing.value = '' }
  }
  let active = true, epoch = 0
  async function load() {
    const ticket = ++epoch, token = user.token
    models.value = []; error.value = ''
    if (!active || !token) return
    loading.value = true
    const current = () => active && epoch === ticket && user.token === token
    const read = async action => { const value = await action(); if (!current()) throw new Error('读取已失效'); return value }
    const rows = (loader, params) => setupRows(query => read(() => loader(query)), params)
    try {
      if (!can('provider:read') || !can('model:read')) throw new Error('需要供应商和模型查看权限')
      connections.value = await rows(api.listProviderConnections)
      if (!connections.value.some(row => row.id === selected.value)) {
        const gateway = connections.value.find(usesGatewayCatalog)
        selected.value = gateway?.id ?? (connections.value.length === 1 ? connections.value[0].id : '')
      }
      if (!selected.value) return
      let routes = null
      if (can('provider:route')) {
        try { routes = (await read(() => api.getPlatformRouting())).data.routes }
        catch (cause) { if (!current()) throw cause; error.value = '全平台开放状态未能读取；模型配置仍保留。' }
      }
      const parents = await rows(api.listModels, { connectionId: selected.value })
      const result = []
      for (const parent of parents) {
        const versions = await rows(query => api.listModelVersions(parent.id, query))
        const route = routes?.find(row => row.modelId === parent.id)
        const published = versions.some(row => row.status === 'published')
        const enabled = !!(published && route?.enabled && route.credentials.length)
        const availability = !published ? '未启用' : routes === null ? '状态未读取' :
          enabled ? '已启用' : route && !route.enabled ? '已停用' : '未启用'
        result.push({ ...parent, versions, state: modelHubState(parent, versions, routes, usesGatewayCatalog(connection.value)),
          availability, canToggle: !!route?.credentials.length && published, enabled })
      }
      if (current()) models.value = result
    } catch (cause) { if (current()) error.value = cause?.message || '读取失败，请重试' }
    finally { if (current()) loading.value = false }
  }
  const clear = () => { epoch++; identity++; changing.value = ''; changeAttempt = undefined; changeError.value = ''; models.value = []; connections.value = []; selected.value = ''; error.value = ''; loading.value = false }
  onMounted(load)
  onActivated(() => { if (!active) { active = true; load() } })
  onDeactivated(() => { active = false; clear() })
  onBeforeUnmount(() => { active = false; clear() })
  watch(() => [user.token, JSON.stringify(user.permissions)], () => { clear(); if (active) load() }, { flush: 'sync' })
  return { changing, changeError, toggle, copyingKey, copyKey, connections, selected, connection, models, visible, loading, error, search, kind, can, load }
}
