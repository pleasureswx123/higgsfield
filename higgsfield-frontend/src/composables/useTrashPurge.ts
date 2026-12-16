import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { purgeProjectTrash } from '@/api/projectTrash'

export function useTrashPurge(projectId: string, allowed: () => boolean, snapshot: () => Promise<string[]>, reload: () => Promise<void>) {
  const auth = useAuthStore()
  const intent = ref<{ ids: string[]; key: string; clear: boolean }>()
  const pending = ref(false), error = ref(''), result = ref('')
  const open = computed(() => !!intent.value)
  let epoch = 0
  function reset() {
    epoch++
    intent.value = undefined
    pending.value = false
    error.value = result.value = ''
  }
  watch([allowed, () => auth.token], reset, { flush: 'sync' })
  onBeforeUnmount(reset)

  async function ask(ids?: string[]) {
    if (pending.value || !allowed() || !auth.token) return
    const current = epoch
    result.value = error.value = ''
    pending.value = true
    try {
      const entries = ids ? [...ids] : await snapshot()
      if (current !== epoch || !entries.length) return
      intent.value = { ids: entries, clear: !ids, key: crypto.randomUUID() }
    } catch (cause) {
      if (current === epoch) error.value = cause instanceof Error ? cause.message : '读取回收站失败，请刷新重试。'
    } finally {
      if (current === epoch) pending.value = false
    }
  }
  async function confirm() {
    const action = intent.value
    if (!action || pending.value || !allowed() || !auth.token) return
    const current = epoch
    pending.value = true
    error.value = ''
    try {
      const { data } = await purgeProjectTrash(projectId, action.ids, action.key)
      if (current !== epoch) return
      intent.value = undefined
      result.value = `已永久删除 ${data.count} 项内容。`
      await reload()
    } catch (cause) {
      if (current === epoch) error.value = cause instanceof Error ? cause.message : '未能确认删除结果，请重试。'
    } finally {
      if (current === epoch) pending.value = false
    }
  }
  function cancel() {
    if (pending.value) return
    intent.value = undefined
    error.value = ''
  }
  return { intent, pending, error, result, open, ask, confirm, cancel }
}
