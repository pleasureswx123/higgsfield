<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { IconLoader2 } from '@tabler/icons-vue'
import { useReferenceThumbnail } from '@/composables/useReferenceThumbnail'
const props = defineProps<{ versionId: string; elementRevisionId?: string | null; fill?: boolean; passive?: boolean; alt?: string; allowOriginal?: boolean }>()
const host = ref<HTMLElement>(), visible = ref(false)
const { url, loading, error, load, mediaFailed } = useReferenceThumbnail(() => props.versionId, () => visible.value, () => Boolean(props.allowOriginal), undefined, () => props.elementRevisionId)
const displayedUrl = ref('')
function onMediaLoad(event: Event) {
  displayedUrl.value = (event.currentTarget as HTMLImageElement).src
}
function onMediaError(event: Event) {
  mediaFailed((event.currentTarget as HTMLImageElement).src)
}
let observer: IntersectionObserver | undefined
onMounted(() => {
  if (!host.value) return
  observer = new IntersectionObserver(entries => { visible.value = entries.some(entry => entry.isIntersecting) }, { rootMargin: '120px' })
  observer.observe(host.value)
})
onBeforeUnmount(() => observer?.disconnect())
</script>
<template>
  <span ref="host" class="reference-thumbnail" :class="{ 'thumbnail-fill': fill }">
    <img v-if="url" :key="url" :src="url" :alt="alt || `参考图片版本 ${versionId}`" :class="{ 'awaiting-image': displayedUrl !== url }" @load="onMediaLoad" @error="onMediaError" />
    <span v-if="loading || (url && displayedUrl !== url)" class="thumbnail-loading" role="status" aria-label="正在加载图片"><IconLoader2 :size="16" aria-hidden="true" /></span>
    <span v-else-if="error && passive" :data-studio-hint="error">预览暂不可用</span>
    <button v-else-if="error" type="button" :data-studio-hint="error" @click="load">缩略图暂不可用，重试</button>
  </span>
</template>
<style scoped>
.reference-thumbnail { display: inline-flex; width: 96px; height: 72px; flex: 0 0 96px; align-items: center; justify-content: center; border: 1px solid var(--border); border-radius: 8px; overflow: hidden; background: var(--surface-raised); color: var(--muted-foreground); font-size: 12px; }
.reference-thumbnail img { width: 100%; height: 100%; object-fit: contain; }
.reference-thumbnail { position:relative; }
.awaiting-image { opacity:0; }
.thumbnail-loading { position:absolute; inset:0; display:grid; place-items:center; pointer-events:none; }
.thumbnail-loading svg { animation:thumbnail-turn 1s linear infinite; }
@keyframes thumbnail-turn { to { transform:rotate(360deg); } }
@media (prefers-reduced-motion:reduce) { .thumbnail-loading svg { animation:none; } }
.reference-thumbnail button { color: inherit; background: transparent; border: 0; cursor: pointer; }
.reference-thumbnail.thumbnail-fill { width:100%; height:100%; flex:1; border:0; border-radius:inherit; }
</style>
