<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { IconPlayerPauseFilled, IconPlayerPlayFilled, IconLoader2 } from '@tabler/icons-vue'
import type { ReferenceCandidate } from '@/api/references'
import { useReferencePreview } from '@/composables/useReferencePreview'
import { studioMessage } from '@/utils/studioMessage'

const props = defineProps<{ row: ReferenceCandidate }>()
const listening = defineModel<string>({ required: true })
const id = computed(() => props.row.kind + ':' + props.row.id)
const active = computed(() => listening.value === id.value)
const { url, loading, error, show, close, audioBlob } = useReferencePreview(() => true)
const player = ref<HTMLAudioElement>()
const playing = ref(false)
const progress = ref(0)
const peaks = ref<number[]>([])
const bars = computed(() => peaks.value.length ? peaks.value : Array.from({ length: 44 }, (_, i) =>
  5 + 10 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * .33))))
const label = computed(() => (loading.value ? '取消加载' : playing.value ? '暂停试听' : '试听') + ' ' + props.row.displayName)

// 点击试听后才解码短音频，复用播放器已读取的文件，不为列表批量下载原件。
watch(audioBlob, async blob => {
  if (!blob || peaks.value.length || blob.size > 15_000_000) return
  const seconds = Number(props.row.files?.[props.row.assetVersionIds[0]!]?.seconds)
  if (!(seconds > 0 && seconds <= 30)) return
  try {
    const buffer = await new OfflineAudioContext(1, 1, 12000).decodeAudioData(await blob.arrayBuffer())
    if (audioBlob.value !== blob) return
    const samples = buffer.getChannelData(0)
    const step = Math.ceil(samples.length / 44)
    const values = Array.from({ length: 44 }, (_, i) => {
      let peak = 0
      for (let j = i * step; j < Math.min((i + 1) * step, samples.length); j++) peak = Math.max(peak, Math.abs(samples[j]!))
      return peak
    })
    const max = Math.max(.001, ...values)
    peaks.value = values.map(value => 2 + 26 * value / max)
  } catch { /* 波形解码失败不影响浏览器试听。 */ }
})
function stop() {
  player.value?.pause()
  playing.value = false
  progress.value = 0
  close()
}
watch(active, value => { if (!value) stop() }, { flush: 'sync' })
onBeforeUnmount(stop)
function fail(message: string) {
  if (!active.value) return
  listening.value = ''
  studioMessage.error(message)
}
watch(error, message => { if (message) fail(message) })
async function toggle() {
  if (loading.value) { listening.value = ''; return }
  if (playing.value) { player.value?.pause(); return }
  if (!url.value) {
    listening.value = id.value
    await show(props.row)
    return
  }
  try { await player.value?.play() } catch { fail('音频无法播放，请重试') }
}
function sync() {
  const audio = player.value
  if (audio?.duration) progress.value = audio.currentTime / audio.duration
}
</script>

<template>
  <svg class="sample-wave" viewBox="0 0 132 30" aria-hidden="true">
    <rect v-for="(h, i) in bars" :key="i" :x="i * 3" :y="15 - h / 2" width="2" :height="h" rx="1"
      :fill="i < progress * bars.length ? 'var(--primary)' : 'currentColor'" />
  </svg>
  <button type="button" class="sample-toggle" :aria-label="label" :data-studio-hint="label" @click="toggle">
    <IconLoader2 v-if="loading" class="motion-safe:animate-spin" :size="15" />
    <IconPlayerPauseFilled v-else-if="playing" :size="14" />
    <IconPlayerPlayFilled v-else :size="14" />
  </button>
  <audio v-if="url && active" ref="player" :src="url" autoplay @playing="playing = true" @pause="playing = false"
    @timeupdate="sync" @ended="progress = 0" @error="fail('浏览器无法播放此音频')" />
</template>

<style scoped>
.sample-wave { position:absolute; width:100%; top:50%; left:0; transform:translateY(-50%); color:var(--picker-muted); pointer-events:none; }
.sample-toggle { position:absolute; bottom:7px; right:7px; display:grid; place-items:center; width:30px; height:30px; border:1px solid var(--border); border-radius:50%; background:var(--picker-shell); color:var(--foreground); cursor:pointer; }
.sample-toggle:is(:hover,:focus-visible) { background:var(--primary); color:var(--foreground); }
</style>
