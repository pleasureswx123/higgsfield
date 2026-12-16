import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { readMedia } from '@/api/assets'
import { useAuthStore } from '@/stores/auth'

export function useMediaFile() {
  const route = useRoute()
  const auth = useAuthStore()
  const url = ref('')
  const kind = ref('')
  const error = ref('')
  const attempt = ref(0)
  watch([() => route.params.versionId, () => auth.token, () => route.query.elementRevisionId, attempt], async ([version, token, revision], _, cleanup) => {
    url.value = error.value = kind.value = ''
    if (!token) return
    if (typeof version !== 'string' || !/^[1-9]\d{0,18}$/.test(version)) {
      error.value = '素材链接无效，请重新复制链接。'
      return
    }
    const controller = new AbortController()
    cleanup(() => {
      controller.abort()
      if (url.value) URL.revokeObjectURL(url.value)
    })
    try {
      const blob = await readMedia(version, false, controller.signal, () => {}, undefined,
        typeof revision === 'string' && /^[1-9]\d{0,18}$/.test(revision) ? revision : undefined)
      if (controller.signal.aborted) return
      kind.value = blob.type.split('/')[0]
      if (!['image', 'video', 'audio'].includes(kind.value)) {
        error.value = '此文件不支持直接播放或查看。'
        return
      }
      url.value = URL.createObjectURL(blob)
    } catch {
      if (!controller.signal.aborted) error.value = '无法打开素材，请检查网络或确认你有项目访问权限。'
    }
  }, { immediate: true })
  return { url, kind, error, retry: () => { attempt.value++ } }
}
