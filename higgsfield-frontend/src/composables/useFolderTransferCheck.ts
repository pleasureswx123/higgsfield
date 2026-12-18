import { computed, ref, watch } from 'vue'
import { checkFolderTransfer } from '@/api/folders'
import { useAuthStore } from '@/stores/auth'

export function useFolderTransferCheck(source: () => string | undefined, target: () => string, mode: () => 'move' | 'copy') {
  const auth = useAuthStore()
  const verified = ref(false), checking = ref(false), error = ref('')
  // 选择器核验目标期间仍显示原项目，此时不能使用原项目的授权提交。
  const browsing = ref(false)
  const allowed = computed(() => !browsing.value && !checking.value && verified.value)
  watch([source, target, mode, () => auth.token], async ([id, projectId, action, token], _, cleanup) => {
    verified.value = checking.value = false
    if (!id) browsing.value = false
    error.value = ''
    if (!id || !projectId || !token) return
    const controller = new AbortController()
    cleanup(() => controller.abort())
    checking.value = true
    try {
      const result = await checkFolderTransfer(id, projectId, action, controller.signal)
      if (!controller.signal.aborted) verified.value = result.data.allowed === true
    } catch (cause) {
      if (!controller.signal.aborted) error.value = cause instanceof Error ? cause.message : '无法核验文件夹权限，请重新打开后重试。'
    } finally {
      if (!controller.signal.aborted) checking.value = false
    }
  }, { flush: 'sync', immediate: true })
  return { allowed, checking, error, browsing }
}
