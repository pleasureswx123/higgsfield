import { ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { prepareReferences, type VideoReferenceInput } from '@/api/generations'

/** 只跟踪当前选区。准备请求不写回素材、角色、提示词或生成参数。 */
export function useReferencePreparation(input: () => VideoReferenceInput | undefined) {
  const preparing = ref(false)
  const auth = useAuthStore()
  const retry = ref(0)
  watch([() => JSON.stringify(input()), () => auth.token, retry], ([snapshot, token, attempt], previous, cleanup) => {
    preparing.value = false
    if (!snapshot || !token) return
    preparing.value = true
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        await prepareReferences(JSON.parse(snapshot), controller.signal, attempt > 0 && attempt !== previous?.[2])
      } catch {
        // 准备请求可能超时，以后续逐项状态核验为准。
      } finally {
        if (!controller.signal.aborted) preparing.value = false
      }
    }, 300)
    cleanup(() => { clearTimeout(timer); controller.abort() })
  }, { immediate: true, flush: 'sync' })
  return { preparing, retry: () => retry.value++ }
}
