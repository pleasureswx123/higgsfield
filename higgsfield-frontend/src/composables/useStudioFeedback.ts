import { watch, type Ref } from 'vue'
import { studioMessage } from '@/utils/studioMessage'

// 初次失败由列表自身提供重试入口，已有结果才使用悬浮提示。
export function useRefreshFeedback(error: Ref<string>, hasRows: () => boolean) {
  watch(error, value => {
    if (value && hasRows()) studioMessage.error(value)
  })
}

export function useBatchFeedback(batch: { message: Ref<string>; hasFailures: Ref<boolean> }) {
  watch(batch.message, value => {
    if (value) studioMessage[batch.hasFailures.value ? 'warning' : 'success'](value)
  })
}
