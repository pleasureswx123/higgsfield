import { computed, ref, watch } from 'vue'
import { checkVideoReferences, type VideoReferenceInput } from '@/api/generations'
import { useAuthStore } from '@/stores/auth'

/** 切换项目、模型、引用或登录身份时，丢弃上一轮检查结果。 */
export function useVideoReferenceCheck(input: () => VideoReferenceInput | undefined) {
  const auth = useAuthStore()
  const checking = ref(false), error = ref(''), notice = ref(''), revision = ref(0)
  const durations = ref<Record<string, string>>({})
  const videoDuration = ref('')
  const signature = computed(() => JSON.stringify(input()))
  watch([signature, revision, () => auth.token], (_, __, cleanup) => {
    const payload = input()
    error.value = ''; notice.value = ''; videoDuration.value = ''; durations.value = {}
    checking.value = Boolean(payload)
    if (!payload) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const { data } = await checkVideoReferences(payload, controller.signal)
        if (controller.signal.aborted) return
        durations.value = data.videoDurations ?? {}
        if (data.videoSeconds) videoDuration.value = ' · ' + Number(data.videoSeconds) + '/30 秒'
        error.value = data.issues.join('；')
        if (data.adapted.length) notice.value = data.adapted.join('、') + '将使用自动适配的副本，原素材保留。'
      } catch (cause) {
        if (!controller.signal.aborted) error.value = cause instanceof Error ? cause.message : '参考素材检查失败，请重试'
      } finally {
        if (!controller.signal.aborted) checking.value = false
      }
    }, 250)
    cleanup(() => { clearTimeout(timer); controller.abort() })
  }, { immediate: true, flush: 'sync' })
  const block = computed(() => checking.value ? '正在检查参考素材…' : error.value)
  return { block, durations, videoDuration, checking, notice, error, retry: () => revision.value++ }
}
