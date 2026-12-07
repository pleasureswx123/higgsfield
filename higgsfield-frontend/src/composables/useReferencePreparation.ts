import { ref, watch } from 'vue'
import { prepareReferences, type VideoReferenceInput } from '@/api/generations'

/** 只跟踪当前选区。准备请求不写回素材、角色、提示词或生成参数。 */
export function useReferencePreparation(input: () => VideoReferenceInput | undefined) {
  const preparing = ref(false)
  watch(() => JSON.stringify(input()), (snapshot, _, cleanup) => {
    preparing.value = false
    if (!snapshot) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      preparing.value = true
      try {
        await prepareReferences(JSON.parse(snapshot), controller.signal)
      } catch {
        // 正式提交会重新校验并补齐，预处理失败不阻止编辑或提交。
      } finally {
        if (!controller.signal.aborted) preparing.value = false
      }
    }, 300)
    cleanup(() => { clearTimeout(timer); controller.abort() })
  }, { immediate: true })
  return preparing
}
