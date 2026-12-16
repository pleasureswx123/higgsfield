import { ref, watch } from 'vue'

/** 元素和素材共用播放状态，切换版本时释放上一段播放。 */
export function usePreviewPlayback() {
  const player = ref<HTMLVideoElement>()
  const time = ref(0), duration = ref(0), playing = ref(false), expanded = ref(false)
  function syncPlayback() {
    time.value = player.value?.currentTime || 0
    duration.value = player.value?.duration || 0
    playing.value = !!player.value && !player.value.paused
  }
  function seek(value: number) {
    if (!player.value) return
    player.value.pause()
    player.value.currentTime = value
  }
  watch(player, (_, previous) => {
    previous?.pause()
    syncPlayback()
  }, { flush: 'sync' })
  return { player, time, duration, playing, expanded, syncPlayback, seek }
}
