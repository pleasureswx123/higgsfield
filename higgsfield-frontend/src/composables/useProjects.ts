import { canRetainList } from '@/utils/listFeedback'
import { ref, computed, onActivated, onDeactivated, onBeforeUnmount, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError } from '@/api/client'
import { getProjects, getProject, type Project, type ProjectStatus } from '@/api/projects'
import { useAuthStore } from '@/stores/auth'
import { useProjectUpdatesStore } from '@/stores/projectUpdates'
export function useProjectPermissions() {
  const auth = useAuthStore()
  const canCreate = computed(
    () => auth.user?.permissions.some((p) => p === '*:*:*' || p === 'project:create') ?? false,
  )
  return { canCreate }
}
export function useProjects(infinite = false) {
  const auth = useAuthStore()
  const updates = useProjectUpdatesStore()
  watch(() => updates.revision, () => { void load() })
  const route = useRoute(),
    router = useRouter()
  const rows = ref<Project[]>([]),
    loading = ref(false),
    error = ref(''),
    total = ref(0),
    page = ref(1)
  const search = ref(''),
    status = ref<ProjectStatus | ''>('')
  const hidden = ref(false), pinned = ref(false), collectionId = ref('')
  let controller: AbortController | undefined,
    sequence = 0,
    active = false
  let loadedQuery = ''
  const hasMore = ref(false)
  const appendError = ref('')
  function load() { return requestPage(false) }
  function loadMore() {
    if (infinite && hasMore.value && !loading.value) return requestPage(true)
  }
  async function requestPage(append: boolean) {
    if (!active || !auth.token) return
    controller?.abort()
    controller = new AbortController()
    const ticket = ++sequence
    if (!append) {
      search.value = typeof route.query.q === 'string' ? route.query.q : ''
      status.value = ['active', 'paused', 'archived', 'pending_delete'].includes(
        String(route.query.status),
      )
        ? (route.query.status as ProjectStatus)
        : ''
      page.value = infinite ? 1 : Math.max(1, Math.floor(Number(route.query.page) || 1))
      hidden.value = route.query.hidden === 'true'
      pinned.value = route.query.pinned === 'true'
      // 集合分组暂不开放，旧链接中的集合条件不再限制可见列表。
      collectionId.value = ''
    }
    loading.value = true
    error.value = ''
    appendError.value = ''
    const nextPage = append ? page.value + 1 : page.value
    // 翻页使用已提交的关键词，避免输入中的文字混入旧列表。
    const keyword = typeof route.query.q === 'string' ? route.query.q : ''
    const query = JSON.stringify([infinite ? 1 : nextPage, keyword, status.value, hidden.value, pinned.value])
    if (query !== loadedQuery) {
      rows.value = []
      total.value = 0
      hasMore.value = false
    }
    try {
      const result = await getProjects(
        {
          pageNum: nextPage,
          pageSize: 20,
          q: keyword || undefined,
          archivedLast: true,
          status: status.value || undefined,
          // 后端优先采用个人拖动顺序，同序时与侧栏统一按名称排列。
          sort: 'name_asc',
          hidden: hidden.value,
          pinned: pinned.value ? true : undefined,
          collectionId: collectionId.value || undefined,
        },
        controller.signal,
      )
      if (ticket === sequence) {
        const lastPage = Math.max(1, Math.ceil(result.total / 20))
        if (!infinite && page.value > lastPage) {
          rows.value = []; total.value = result.total
          applyFilters(lastPage)
          return
        }
        if (append) {
          const existing = new Set(rows.value.map(project => project.id))
          rows.value.push(...result.rows.filter(project => !existing.has(project.id)))
        } else {
          rows.value = result.rows
        }
        page.value = nextPage
        hasMore.value = result.rows.length > 0 && nextPage < lastPage
        loadedQuery = query
        total.value = result.total
      }
    } catch (cause) {
      if (ticket === sequence && !controller.signal.aborted) {
        if (append && canRetainList(cause)) {
          appendError.value = cause instanceof Error ? cause.message : '加载更多项目失败'
          return
        }
        hasMore.value = false
        if (query !== loadedQuery || !canRetainList(cause)) { rows.value = []; total.value = 0 }
        error.value = cause instanceof Error ? cause.message : '项目加载失败'
      }
    } finally {
      if (ticket === sequence) loading.value = false
    }
  }
  function applyFilters(nextPage = 1) {
    const query = {
      q: search.value.trim() || undefined,
      status: status.value || undefined,
      page: infinite ? undefined : String(nextPage),
      hidden: hidden.value ? 'true' : undefined,
      pinned: pinned.value ? 'true' : undefined,
      collectionId: collectionId.value || undefined,
    }
    void router.replace({ path: infinite ? '/home' : '/projects', query })
  }
  watch(
    () => route.query,
    () => {
      if (active && route.path === (infinite ? '/home' : '/projects')) void load()
    },
  )
  onActivated(() => {
    active = true
    void load()
  })
  onDeactivated(() => {
    active = false
    sequence++
    controller?.abort()
  })
  watch(() => [auth.token, auth.user?.permissions.join('|')], () => {
    sequence++
    controller?.abort()
    hasMore.value = false; appendError.value = ''
    rows.value = []; total.value = 0; error.value = ''; loading.value = false
    if (active && auth.token) void load()
  }, { flush: 'sync' })
  onBeforeUnmount(() => { active = false; sequence++; controller?.abort() })
  return {
    rows,
    loading,
    error,
    total,
    page,
    search,
    status,
    hidden,
    pinned,
    collectionId,
    load,
    applyFilters,
    hasMore,
    appendError,
    loadMore,
    ...useProjectPermissions(),
  }
}
export function useProjectDetail() {
  const route = useRoute()
  const router = useRouter()
  const project = ref<Project | null>(null),
    loading = ref(false),
    error = ref('')
  let controller: AbortController | undefined
  async function load() {
    controller?.abort()
    const current = new AbortController()
    controller = current
    loading.value = !project.value
    error.value = ''
    const id = String(route.params.id)
    try {
      const result = await getProject(id, current.signal)
      if (!current.signal.aborted) project.value = result.data
    } catch (cause) {
      if (current.signal.aborted || route.name !== 'project-detail' || String(route.params.id) !== id) return
      // 失效的分享链接不留在历史栈中，避免后退时反复进入无权访问的项目。
      if (cause instanceof ApiError && (cause.errorCode === 'RESOURCE_NOT_FOUND' || cause.code === 403 || cause.code === 404)) {
        project.value = null
        await router.replace('/home')
        return
      }
      error.value = cause instanceof Error ? cause.message : '项目加载失败'
    } finally {
      if (!current.signal.aborted) loading.value = false
    }
  }
  onActivated(load)
  onDeactivated(() => controller?.abort())
  onBeforeUnmount(() => controller?.abort())
  function acceptProject(value: Project) {
    if (value.id !== String(route.params.id)) return
    controller?.abort()
    project.value = value
    loading.value = false
    error.value = ''
  }
  return { project, loading, error, load, acceptProject }
}
