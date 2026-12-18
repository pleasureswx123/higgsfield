import { computed, ref, shallowRef, watch } from 'vue'
import { getProjects } from '@/api/projects'
import { readBrief } from '@/api/projectWorkspace'
import type { Asset } from "@/api/assets"
import { assignAsset, listElements, type ElementCategory, type ElementRecord } from '@/api/elements'
import { useAuthStore } from '@/stores/auth'

function useTargets<T>(enabled: () => string, load: (key: string, q: string, page: number, signal: AbortSignal) =>
  Promise<{ rows: T[]; total: number }>) {
  const auth = useAuthStore()
  const q = ref(''), page = ref(1), total = ref(0), error = ref(''), busy = ref(false)
  const rows = shallowRef<T[]>([])
  const refresh = ref(0)
  watch(q, () => { page.value = 1 })
  watch([enabled, q, page, refresh, () => auth.token], ([key, query, number], _, cleanup) => {
    rows.value = []
    error.value = ''
    if (!key || !auth.token) { busy.value = false; return }
    const controller = new AbortController()
    busy.value = true
    const timer = setTimeout(async () => {
      try {
        const result = await load(key, query.trim(), number, controller.signal)
        if (!controller.signal.aborted) {
          rows.value = result.rows
          total.value = result.total
        }
      } catch (cause) {
        if (!controller.signal.aborted) error.value = cause instanceof Error ? cause.message : '读取失败，请重试'
      } finally {
        if (!controller.signal.aborted) busy.value = false
      }
    }, query ? 220 : 0)
    cleanup(() => { clearTimeout(timer); controller.abort() })
  }, { immediate: true })
  return { q, rows, page, total, busy, error, retry: () => refresh.value++ }
}

export function useAssetProjectTargets(source: string, enabled: () => boolean, choose: (value: { id: string; name: string }) => void,
  operation: () => 'copy' | 'move' = () => 'copy', kind: () => 'media' | 'element' = () => 'media') {
  const search = useTargets(() => enabled() ? source : '', (_, q, pageNum, signal) =>
    getProjects({ q, pageNum, pageSize: 10, status: 'active', transferSource: source, transferKind: kind(), transferAction: operation() }, signal))
  const pending = ref('')
  let task: AbortController | undefined
  const auth = useAuthStore()
  watch([enabled, search.q, search.page, () => auth.token], (_, __, cleanup) => {
    cleanup(() => { task?.abort(); pending.value = '' })
  }, { immediate: true, flush: 'sync' })
  async function select(project: { id: string; name: string }) {
    if (!enabled() || pending.value) return
    search.error.value = ''
    if (project.id === source) return choose(project)
    const controller = new AbortController()
    task = controller
    pending.value = project.id
    try {
      const { data } = await readBrief(project.id, controller.signal)
      if (controller.signal.aborted) return
      if (!data.allowedActions.includes('transfer:' + operation())) {
        search.error.value = '目标项目不允许该跨项目操作，请选择其他项目。'
        return
      }
      if (kind() === 'media' && operation() === 'move' &&
        !['asset:read', 'asset:reference'].every(code => data.allowedActions.includes(code))) {
        search.error.value = '目标项目缺少查看或引用素材权限，请选择其他项目。'
        return
      }
      if (!['folder:write', kind() === 'media' ? 'asset:create' : 'element:create'].every(code => data.allowedActions.includes(code))) {
        search.error.value = '此项目没有目录写入或内容创建权限，请选择其他项目。'
        return
      }
      choose(project)
    } catch (cause) {
      if (!controller.signal.aborted) search.error.value = cause instanceof Error ? cause.message : '无法核验项目权限'
    } finally {
      if (!controller.signal.aborted) pending.value = ''
    }
  }
  return { ...search, select, pending }
}

export function useAssetElementTargets(source: string, asset: Asset) {
  const project = ref({ id: source, name: '当前项目' })
  const category = ref<ElementCategory>()
  const emptyOnly = ref(false)
  const selected = shallowRef<ElementRecord>()
  const saving = ref(false)
  const failure = ref('')
  const key = computed(() => JSON.stringify([project.value.id, category.value, emptyOnly.value]))
  const search = useTargets(() => key.value, (_, q, pageNum, signal) =>
    listElements(project.value.id, {
      q, pageNum, pageSize: 20, scope: 'project', assignmentTargets: true,
      assignmentVersionId: asset.currentVersionId, assignmentSourceId: source, category: category.value, emptyOnly: emptyOnly.value,
    }, signal))
  watch(key, () => { search.page.value = 1 }, { flush: 'sync' })
  watch([key, search.q, search.page, search.rows], () => {
    selected.value = undefined
    failure.value = ''
  }, { flush: 'sync' })
  let intent: { row: ElementRecord; key: string } | undefined
  async function submit() {
    const row = selected.value
    if (!row || saving.value || search.busy.value || !search.rows.value.includes(row)) return
    if (intent?.row !== row) intent = { row, key: crypto.randomUUID() }
    saving.value = true
    failure.value = ''
    try {
      return (await assignAsset(row, source, asset.currentVersionId, asset.revision, intent.key)).data
    } catch (cause) {
      failure.value = cause instanceof Error ? cause.message : '分配失败，请重试'
    } finally {
      saving.value = false
    }
  }
  return { ...search, project, category, emptyOnly, selected, saving, failure, submit }
}
