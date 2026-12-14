import { nextTick, onBeforeUnmount, onDeactivated, ref, watch } from 'vue'
import { readAssetVersion } from '@/api/assets'
import { getGeneration, type GenerationSnapshot } from '@/api/generations'
import { useGenerationCopy } from './useGenerationCopy'
import { useRoute } from 'vue-router'

/** 列表只带来源标记，点击后按固定版本读取有权限访问的原任务。 */
export function useCardGenerationCopy(scope: () => string) {
  const jobId = ref<string>()
  const restore = useAssetGenerationCopy(() => jobId.value)
  const pending = ref(false)
  let request: AbortController | undefined
  function cancel() {
    request?.abort()
    request = undefined
    jobId.value = undefined
    pending.value = false
  }
  watch(scope, cancel)
  onBeforeUnmount(cancel)
  onDeactivated(cancel)
  async function load(versionId: string) {
    if (pending.value) return
    pending.value = true
    const current = new AbortController()
    request = current
    try {
      const { data } = await readAssetVersion(versionId, current.signal)
      if (current.signal.aborted) return
      if (!data.generation?.jobId) throw new Error('无法读取原生成任务，请检查任务权限或使用素材作为参考。')
      jobId.value = data.generation.jobId
      await nextTick()
      if (current.signal.aborted) return
      await restore.load()
      const message = restore.error.value || restore.copyError.value
      if (message && !current.signal.aborted) throw new Error(message)
    } catch (cause) {
      if (!current.signal.aborted) throw cause
    } finally {
      if (request === current) pending.value = false
    }
  }
  return { pending, load }
}

/** 从已授权的来源任务载入完整输入，复用草稿幂等保存与路由恢复。 */
export function useAssetGenerationCopy(identity: () => string | undefined) {
  const snapshot = ref<GenerationSnapshot>()
  const loading = ref(false), error = ref('')
  const route = useRoute()
  const copy = useGenerationCopy(() => snapshot.value, () => {
    const folder = typeof route.query.folder === 'string' && /^[1-9]\d*$/.test(route.query.folder) ? route.query.folder : null
    const query: Record<string, string> = { tab: 'folders' }
    if (folder) query.folder = folder
    return { folderId: folder, query }
  })
  let request: AbortController | undefined
  function reset() {
    request?.abort()
    snapshot.value = undefined
    loading.value = false
    error.value = ''
  }
  watch(identity, reset)
  onBeforeUnmount(reset)
  async function load() {
    const id = identity()
    if (!id || loading.value || copy.pending.value) return
    loading.value = true
    error.value = ''
    const current = new AbortController()
    request = current
    try {
      if (!copy.retryable.value) {
        const result = await getGeneration(id, current.signal)
        if (current.signal.aborted || id !== identity()) return
        if (!result.data.allowedActions.includes('generation:copy-input'))
          throw new Error('暂无载入该任务创作参数的权限')
        snapshot.value = result.data
      }
      await copy.copy()
    } catch (cause) {
      if (!current.signal.aborted) error.value = cause instanceof Error ? cause.message : '载入失败，请重试'
    } finally {
      if (request === current) loading.value = false
    }
  }
  return { loading, error, copyError: copy.error, load }
}
