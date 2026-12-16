<script setup lang="ts">
import Button from '@/components/ui/Button.vue'
import { useMediaFile } from '@/composables/useMediaFile'

const { url, kind, error, retry } = useMediaFile()
function failed() {
  error.value = '浏览器无法显示此文件，请重试或更换浏览器。'
}
</script>

<template>
  <main class="media-file">
    <div v-if="error" role="alert">
      <p>{{ error }}</p>
      <Button @click="retry">重试</Button>
    </div>
    <span v-else-if="!url" role="status">正在打开素材…</span>
    <img v-else-if="kind === 'image'" :src="url" alt="素材原图" @error="failed" />
    <video v-else-if="kind === 'video'" :src="url" controls autoplay playsinline @error="failed" />
    <audio v-else :src="url" controls @error="failed" />
  </main>
</template>

<style scoped>
.media-file { position:fixed; inset:0; display:grid; place-items:center; text-align:center; background:var(--background); color:var(--foreground); }
.media-file > :is(img,video,audio) { max-width:100vw; max-height:100dvh; }
</style>
