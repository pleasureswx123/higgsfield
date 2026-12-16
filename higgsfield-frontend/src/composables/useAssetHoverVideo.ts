import { ref, watch, onBeforeUnmount, onDeactivated } from 'vue'
import { readMedia } from '@/api/assets'
import { useAuthStore } from '@/stores/auth'

/** 悬停时授权读取视频，离开后立即取消读取并释放媒体。 */
export function useAssetHoverVideo(version: () => string, enabled: () => boolean) {
  const url = ref(''), auth = useAuthStore()
  const player = ref<HTMLVideoElement>()
  const progress = ref<number | null>(null)
  let pending = false
  let lastX = 0
  let enteredAt = 0
  let lastY = 0
  let resumeTimer: ReturnType<typeof setTimeout> | undefined
  function resume() {
    const video = player.value
    if (progress.value === null || resumeTimer !== undefined || pending || !video ||
        !video.readyState || video.seeking || !video.paused) return
    void video.play().catch(() => { /* 浏览器限制播放时仍可滑动查看画面。 */ })
  }
  function syncProgress() {
    const video = player.value
    if (progress.value !== null && resumeTimer === undefined && !pending && video &&
        !video.seeking && Number.isFinite(video.duration) && video.duration > 0) {
      progress.value = video.currentTime / video.duration
    }
  }
  // 解码过程中只保留最新位置，避免连续跳转让画面一直停在旧帧。
  function seek() {
    const video = player.value
    if (!pending) return resume()
    if (progress.value === null || !video || video.seeking ||
        !Number.isFinite(video.duration) || video.duration <= 0) return
    pending = false
    video.currentTime = Math.min(progress.value * video.duration, Math.max(0, video.duration - 0.001))
  }
  function move(event: PointerEvent) {
    if (event.pointerType === 'touch' || progress.value === null) return
    // 防误触只从移入时算一次，连续移动不会推迟进度定位。
    if (event.timeStamp - enteredAt < 240 || !player.value || (player.value.readyState < 2 && !player.value.seeking)) {
      lastX = event.clientX
      lastY = event.clientY
      return
    }
    const dx = Math.abs(event.clientX - lastX)
    const dy = Math.abs(event.clientY - lastY)
    if (resumeTimer === undefined && dy > dx && dy >= 8) {
      lastX = event.clientX
      lastY = event.clientY
      return
    }
    if (dx < (resumeTimer === undefined ? 8 : 1)) return
    const { left, width } = (event.currentTarget as HTMLElement).getBoundingClientRect()
    if (!width) return
    const ratio = Math.min(1, Math.max(0, (event.clientX - left) / width))
    lastX = event.clientX
    lastY = event.clientY
    player.value?.pause()
    clearTimeout(resumeTimer)
    resumeTimer = setTimeout(() => {
      resumeTimer = undefined
      resume()
    }, 160)
    progress.value = ratio
    pending = true
    seek()
  }
  let controller: AbortController | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  function stop() {
    progress.value = null
    pending = false
    clearTimeout(timer)
    clearTimeout(resumeTimer)
    resumeTimer = undefined
    player.value?.pause()
    controller?.abort()
    if (url.value) URL.revokeObjectURL(url.value)
    url.value = ''
  }
  function start(event: PointerEvent) {
    if (event.pointerType === 'touch' || !enabled() || !auth.token || progress.value !== null) return
    enteredAt = event.timeStamp
    lastY = event.clientY
    lastX = event.clientX
    progress.value = 0
    timer = setTimeout(async () => {
      const current = new AbortController()
      controller = current
      try {
        const blob = await readMedia(version(), false, current.signal, () => {})
        if (!current.signal.aborted) url.value = URL.createObjectURL(blob)
      } catch {
        if (!current.signal.aborted) stop()
      }
    }, 180)
  }
  watch(() => [version(), enabled(), auth.token, JSON.stringify(auth.user?.permissions)], stop)
  onBeforeUnmount(stop)
  onDeactivated(stop)
  return { url, player, progress, start, move, seek, syncProgress, stop }
}

