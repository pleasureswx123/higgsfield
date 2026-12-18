import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { listProjectTrash, restoreProjectTrash, type TrashEntry, type TrashKind } from '@/api/projectTrash'
import { canRetainList } from '@/utils/listFeedback'
import { useBatchRestore } from './useBatchRestore'

export function useProjectTrash(projectId: string, actions: () => string[], visible: () => boolean, changed: () => void | Promise<void>) {
  const auth = useAuthStore()
  const category = ref<'all' | 'generated' | 'upload' | TrashKind>('all')
  const kinds = computed(() => (['asset', 'element', 'folder'] as TrashKind[]).filter(kind => actions().includes(kind === 'folder' ? 'folder:write' : `${kind}:remove`)))
  const records = reactive<Record<TrashKind, TrashEntry[]>>({ asset: [], element: [], folder: [] })
  const totals = reactive<Record<TrashKind, number>>({ asset: 0, element: 0, folder: 0 })
  const pages = reactive<Record<TrashKind, number>>({ asset: 0, element: 0, folder: 0 })
  const errors = reactive<Record<TrashKind, string>>({ asset: '', element: '', folder: '' })
  const loading = ref(false)
  let controller: AbortController | undefined
  const sourceFilter = computed(() => category.value === 'generated' || category.value === 'upload')
  const shownKinds = computed(() => kinds.value.filter(kind => category.value === 'all' || category.value === kind || (kind === 'asset' && sourceFilter.value)))
  const rows = computed(() => shownKinds.value.flatMap(kind => records[kind])
    .filter(item => !sourceFilter.value || Boolean(item.generated) === (category.value === 'generated'))
    .sort((a, b) => b.deletedTime.localeCompare(a.deletedTime)))
  const allTotal = computed(() => kinds.value.reduce((sum, kind) => sum + totals[kind], 0))
  const total = computed(() => shownKinds.value.reduce((sum, kind) => sum + totals[kind], 0))
  const hasMore = computed(() => shownKinds.value.some(kind => records[kind].length < totals[kind]))
  async function load(append = false, complete = false) {
    if (!visible() || !auth.token) return
    controller?.abort()
    const request = new AbortController()
    controller = request
    loading.value = true
    const targets = append ? shownKinds.value.filter(kind => records[kind].length < totals[kind] || errors[kind]) : kinds.value
    await Promise.all(targets.map(async kind => {
      errors[kind] = ''
      try {
        // 恢复后重取已加载的页，保留后续页失败项的重试入口；失败时不清空旧列表。
        const lastPage = complete ? Math.max(1, Math.ceil(totals[kind] / 30)) : append ? pages[kind] + 1 : Math.max(1, pages[kind])
        const values: TrashEntry[] = append ? [...records[kind]] : []
        let nextTotal = totals[kind], loadedPage = pages[kind]
        for (let page = append ? pages[kind] + 1 : 1; page <= lastPage; page++) {
          const result = await listProjectTrash(projectId, kind, page, request.signal)
          if (request.signal.aborted) return
          values.push(...result.rows)
          nextTotal = result.total
          loadedPage = page
          if (!result.hasNext && page * 30 >= result.total) break
        }
        records[kind] = [...new Map(values.map(row => [row.id, row])).values()]
        totals[kind] = nextTotal
        pages[kind] = loadedPage
      } catch (cause) {
        if (!request.signal.aborted) {
          if (!canRetainList(cause)) { records[kind] = []; totals[kind] = 0; pages[kind] = 0 }
          errors[kind] = cause instanceof Error ? cause.message : '加载失败，请重试'
        }
      }
    }))
    if (!request.signal.aborted) loading.value = false
  }
  // 来源分类共用素材分页。首批无匹配项时继续查找，避免把后续页误判为空。
  watch([category, loading], () => {
    if (sourceFilter.value && !loading.value && !errors.asset && !rows.value.length &&
        hasMore.value && pages.asset * 30 < totals.asset) void load(true)
  })
  async function snapshot() {
    if (allTotal.value > 20000) throw new Error('单次最多清空 20000 项，请先分批永久删除部分内容。')
    await load(false, true)
    const ids = kinds.value.flatMap(kind => records[kind].map(item => item.id))
    if (loading.value || kinds.value.some(kind => errors[kind]) || ids.length !== allTotal.value) {
      throw new Error('回收站内容有变化或未加载完整，请刷新后重试。')
    }
    return ids
  }
  async function refresh() { await load(); await changed() }
  const batch = useBatchRestore(() => rows.value, () => visible() && Boolean(auth.token), refresh, restoreProjectTrash,
    '内容', (): string => rows.value.some(item => item.kind === 'folder' && batch.selected.value.includes(item.id)) ? '文件夹恢复后，已经移到上一级的素材和子文件夹不会自动移回。' : '', false)
  function restore(item: TrashEntry) {
    if (loading.value || batch.pending.value || !item.canRestore) return
    batch.selected.value = [item.id]
    return batch.restore()
  }
  watch([visible, () => auth.token, () => kinds.value.join(','), () => actions().includes('trash:purge')], () => {
    controller?.abort()
    for (const kind of ['asset', 'element', 'folder'] as TrashKind[]) { records[kind] = []; pages[kind] = 0; totals[kind] = 0; errors[kind] = '' }
    loading.value = false
    if (visible() && auth.token) void load()
  }, { immediate: true, flush: 'sync' })
  onBeforeUnmount(() => controller?.abort())
  return { category, kinds, shownKinds, rows, total, allTotal, hasMore, errors, loading, batch, load, refresh, restore, snapshot }
}
