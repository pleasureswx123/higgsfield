import { onActivated, onBeforeUnmount, onDeactivated, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { canRetainList } from '@/utils/listFeedback'
import { libraryWindow } from '@/utils/libraryWindow'
import {
  listGenerations,
  type GenerationKind,
  type GenerationState,
  type GenerationSummary,
} from '@/api/generations'

export function useGenerations(projectId: () => string | undefined, active: () => boolean, projectFilter: () => string | undefined = () => undefined) {
  const auth = useAuthStore()
  const rows = ref<GenerationSummary[]>([]),
    total = ref(0),
    page = ref(1),
    pageSize = ref(20)
  const creatorId = ref('')
  const creators = ref<Record<string, string>>({})
  watch([projectId, () => auth.token], () => {
    creatorId.value = ''
    creators.value = {}
  })
  const kind = ref<GenerationKind | ''>(''),
    state = ref<GenerationState | ''>('')
  const category = ref<'' | 'active' | 'attention' | 'done'>('')
  const dates = ref<string[] | null>(null)
  const loading = ref(false),
    error = ref('')
  let controller: AbortController | undefined
  let loadedPage = 0
  let loadedPageSize = 0
  let deactivated = false
  let alive = true
  function clear() {
    controller?.abort()
    rows.value = []
    total.value = 0
    loading.value = false
    error.value = ''
  }
  async function refresh() {
    controller?.abort()
    if (!alive || !active() || deactivated || !auth.token) return
    const current = new AbortController()
    controller = current
    loading.value = true
    error.value = ''
    try {
      const result = await listGenerations(
        {
          scope: projectId() ? 'project' : 'mine',
          projectId: projectId() || projectFilter(),
          pageNum: page.value,
          pageSize: pageSize.value,
          creatorId: projectId() && creatorId.value || undefined,
          kind: kind.value || undefined,
          state: state.value || undefined,
          category: category.value || undefined,
          ...libraryWindow(dates.value),
        },
        current.signal,
      )
      if (!current.signal.aborted) {
        creators.value = result.creators ?? {}
        rows.value = result.rows
        total.value = result.total
        loadedPage = page.value
        loadedPageSize = pageSize.value
      }
    } catch (cause) {
      if (!current.signal.aborted) {
        if (loadedPage !== page.value || loadedPageSize !== pageSize.value || !canRetainList(cause)) {
          rows.value = []
          total.value = 0
        }
        error.value = cause instanceof Error ? cause.message : '生成记录加载失败'
      }
    } finally {
      if (!current.signal.aborted) loading.value = false
    }
  }
  watch([projectId, projectFilter, creatorId, kind, state, category, dates], () => {
    clear()
    page.value = 1
  })
  // 翻页期间保留表格高度，避免先清空列表导致浏览器将滚动位置重置到顶部。
  watch(pageSize, () => { page.value = 1 })
  watch(
    [projectId, projectFilter, active, page, pageSize, creatorId, kind, state, category, dates],
    () => {
      void refresh()
    },
    { immediate: true },
  )
  watch(
    () => [auth.token, auth.user?.user.userId, JSON.stringify(auth.user?.permissions || [])],
    () => {
      clear()
      if (page.value !== 1) page.value = 1
      else void refresh()
    },
    { flush: 'sync' },
  )
  watch(active, (value) => { if (!value) clear() }, { flush: 'sync' })
  onDeactivated(() => {
    deactivated = true
    clear()
  })
  onActivated(() => {
    if (deactivated) {
      deactivated = false
      void refresh()
    }
  })
  onBeforeUnmount(() => { alive = false; clear() })
  return { rows, total, page, pageSize, creatorId, creators, kind, state, category, dates, loading, error, refresh }
}
