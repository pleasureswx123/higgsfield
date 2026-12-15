<script setup lang="ts">
import ReferenceThumbnail from './ReferenceThumbnail.vue'
import { IconPlayerPlayFilled } from '@tabler/icons-vue'
import { useAssetHoverVideo } from '@/composables/useAssetHoverVideo'
const props = defineProps<{ versionId: string; name: string; enabled: boolean }>()
const { url, player, progress, start, move, seek, syncProgress, stop } = useAssetHoverVideo(() => props.versionId, () => props.enabled)
</script>
<template>
  <span class="asset-video-surface" @pointerenter="start" @pointermove="move" @pointerleave="stop" @pointercancel="stop">
    <ReferenceThumbnail :version-id="versionId" :alt="name" fill passive />
    <video v-if="url" ref="player" class="asset-hover-video" :src="url" muted loop playsinline preload="auto"
      aria-label="视频静音预览" @loadedmetadata="seek" @seeked="seek" @timeupdate="syncProgress" @error="stop" />
    <span v-else class="asset-video-play" aria-hidden="true"><IconPlayerPlayFilled :size="30" /></span>
    <span v-if="progress !== null" class="asset-video-track" aria-hidden="true">
      <span :style="{ transform: `scaleX(${progress})` }" />
    </span>
  </span>
</template>
<style scoped>
.asset-video-surface { display:flex; width:100%; height:100%; }
.asset-video-track { position:absolute; inset:auto 0 0; height:3px; background:rgb(0 0 0 / 55%); pointer-events:none; }
.asset-video-track > span { display:block; height:100%; background:var(--primary); transform-origin:left; }
</style>
