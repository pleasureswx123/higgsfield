import { onActivated, onDeactivated, onBeforeUnmount, ref, watch } from 'vue'
import { canRetainList } from '@/utils/listFeedback'
import { ElMessageBox } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import {
  copyElement,
  listElements,
  listElementTrash,
  recycleElement,
  type ElementCategory,
  type ElementRecord,
  type RecycledElement,
  type WorkStatus,
} from '@/api/elements'

export function useElements(projectId: string, visible: () => boolean = () => true) {
  const auth = useAuthStore()
  let epoch = 0, interaction = 0, alive = true, active = visible(), mountedActive = true
  const currentSession = (ticket: number) => alive && ticket === epoch && Boolean(auth.token)
  const pinKey = () => 'element-pins:' + auth.user?.user?.userId + ':' + projectId
  function readPins(): string[] {
    try {
      return (localStorage.getItem(pinKey()) || '').split(',').filter(id => /^[1-9]\d{0,18}$/.test(id)).slice(0, 50)
    } catch { return [] }
  }
  const pins = ref(readPins())
  const pinned = (id: string) => pins.value.includes(id)
  function togglePin(id: string) {
    if (!pinned(id) && pins.value.length >= 50) throw new Error('最多固定 50 个元素，请先取消部分固定')
    const next = pinned(id) ? pins.value.filter(item => item !== id) : [id, ...pins.value]
    localStorage.setItem(pinKey(), next.join(','))
    pins.value = next
    if (page.value !== 1) page.value = 1
    else void reconcilePage()
  }
  const duplicateKeys = new Map<string, string>()
  async function duplicate(row: ElementRecord) {
    if (!active || pending.value || !auth.token) return
    const ticket = epoch
    const identity = JSON.stringify([row.id, row.revision, row.currentRevisionId])
    const key = duplicateKeys.get(identity) || crypto.randomUUID()
    duplicateKeys.set(identity, key)
    pending.value = true
    try {
      const result = await copyElement(row.id, {
        targetProjectId: projectId, sourceRevisionId: row.currentRevisionId,
        targetFolderId: row.folderId, alias: row.alias, autoAlias: true,
        name: Array.from(row.name).slice(0, 197).join('') + ' 副本',
      }, key)
      if (!currentSession(ticket)) return
      duplicateKeys.delete(identity)
      if (page.value !== 1) page.value = 1
      else await reconcilePage()
      if (currentSession(ticket)) return result.data
    } finally {
      if (currentSession(ticket)) pending.value = false
    }
  }
  const rows = ref<ElementRecord[]>([]),
    recycled = ref<RecycledElement[]>([]),
    total = ref(0),
    page = ref(1)
  const search = ref(''),
    category = ref<'' | ElementCategory>(''),
    group = ref<'' | 'active' | 'drafts'>(''),
    trash = ref(false)
  const folderId = ref('')
  const workStatus = ref<'' | WorkStatus>('')
  const loading = ref(false),
    error = ref(''),
    pending = ref(false),
    editorOpen = ref(false),
    editingId = ref<string | null>(null)
  let controller: AbortController | undefined
  let correctingPage = false
  let loadedQuery = ''
  const keys = new Map<string, string>()
  const refresh = () => loadPage(false)
  const reconcilePage = () => loadPage(true)
  async function loadPage(quiet: boolean) {
    if (!alive || !active || !auth.token) return
    controller?.abort()
    const current = new AbortController()
    controller = current
    loading.value = !quiet
    error.value = ''
    const requestedPage = page.value
    const query = JSON.stringify([trash.value, requestedPage, search.value, folderId.value, category.value, group.value, workStatus.value])
    async function correctPage(count: number) {
      const lastPage = Math.max(1, Math.ceil(count / 30))
      if (requestedPage <= lastPage) return false
      // 页码修正由当前刷新负责，避免页码侦听再发一次请求。
      correctingPage = true
      page.value = lastPage
      correctingPage = false
      total.value = count
      if (!quiet || !count) { rows.value = []; recycled.value = [] }
      if (count > 0) await loadPage(quiet)
      return true
    }
    try {
      if (trash.value) {
        const result = await listElementTrash(projectId, requestedPage, current.signal)
        if (!current.signal.aborted) {
          if (await correctPage(result.total)) return
          if (current.signal.aborted) return
          recycled.value = result.rows
          loadedQuery = query
          total.value = result.total
        }
      } else {
        const result = await listElements(
          projectId,
          {
            pageNum: requestedPage,
            pinned: pins.value.join(',') || undefined,
            q: search.value,
            folderId: folderId.value || undefined,
            category: category.value || undefined,
            statusGroup: group.value || undefined,
            workStatus: workStatus.value || undefined,
          },
          current.signal,
        )
        if (!current.signal.aborted) {
          if (await correctPage(result.total)) return
          if (current.signal.aborted) return
          rows.value = result.rows
          loadedQuery = query
          total.value = result.total
        }
      }
    } catch (cause) {
      if (!current.signal.aborted) {
        if (loadedQuery !== query || !canRetainList(cause)) {
          rows.value = []; recycled.value = []; total.value = 0
        }
        error.value = cause instanceof Error ? cause.message : '元素加载失败'
      }
    } finally {
      if (!current.signal.aborted) loading.value = false
    }
  }
  function filter() {
    if (page.value !== 1) page.value = 1
    else void refresh()
  }
  function open(id: string | null) {
    if (!alive || !active || !auth.token) return
    editingId.value = id
    editorOpen.value = true
  }
  async function restore(item: RecycledElement) {
    const ticket = epoch, viewTicket = interaction, snapshot = { ...item }
    if (!active || !currentSession(ticket) || pending.value || !snapshot.canRestore) return
    pending.value = true
    try {
      await ElMessageBox.confirm(`恢复“${snapshot.name}”到原目录，保留原有修订。`, '恢复元素', {
        confirmButtonText: '恢复',
        cancelButtonText: '取消',
      })
    } catch {
      if (currentSession(ticket)) pending.value = false
      return
    }
    if (!active || !currentSession(ticket) || viewTicket !== interaction) {
      if (currentSession(ticket)) pending.value = false
      return
    }
    error.value = ''
    const identity = `${snapshot.targetId}:${snapshot.revision}`
    const key = keys.get(identity) || crypto.randomUUID()
    keys.set(identity, key)
    try {
      await recycleElement(snapshot.targetId, snapshot.revision, true, key)
      if (!currentSession(ticket)) return
      keys.delete(identity)
      await refresh()
    } catch (cause) {
      if (currentSession(ticket)) error.value = cause instanceof Error ? cause.message : '恢复失败'
    } finally {
      if (currentSession(ticket)) pending.value = false
    }
  }
  watch(page, () => {
    if (!correctingPage) void refresh()
  }, { flush: 'sync' })
  watch(trash, filter)
  void refresh()
  function clear() {
    epoch++; controller?.abort(); keys.clear(); duplicateKeys.clear(); pins.value = readPins(); rows.value = []; recycled.value = []
    total.value = 0; loading.value = false; pending.value = false; error.value = ''
    editorOpen.value = false; editingId.value = null
  }
  watch(() => [auth.token, auth.user?.permissions.join('|')], () => { clear(); if (active && auth.token) void refresh() }, { flush: 'sync' })
  function suspend() {
    if (!active) return
    interaction++
    active = false; controller?.abort(); loading.value = false
  }
  function resume() {
    if (active || !mountedActive || !visible()) return
    active = true
    void refresh()
  }
  onDeactivated(() => {
    mountedActive = false; suspend()
    rows.value = []; recycled.value = []; total.value = 0; error.value = ''
  })
  onActivated(() => { mountedActive = true; resume() })
  watch(visible, value => value ? resume() : suspend(), { flush: 'sync' })
  onBeforeUnmount(() => { alive = false; clear() })
  return {
    rows,
    recycled,
    pinned, togglePin, duplicate,
    total,
    page,
    search,
    category,
    group,
    folderId,
    workStatus,
    trash,
    loading,
    error,
    pending,
    editorOpen,
    editingId,
    refresh,
    reconcilePage,
    filter,
    open,
    restore,
  }
}
