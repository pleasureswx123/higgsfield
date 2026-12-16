<script setup lang="ts">
import { computed } from 'vue'
import { IconMovie, IconMusic, IconPhoto, IconWaveSine } from '@tabler/icons-vue'
import type { ElementMediaType } from '@/api/elements'
import ReferenceThumbnail from './ReferenceThumbnail.vue'

const props = defineProps<{ versionId: string; elementRevisionId?: string; kind?: ElementMediaType | null; alt?: string; compact?: boolean }>()
const types = {
  image: { icon: IconPhoto, label: '图片' },
  video: { icon: IconMovie, label: '视频' },
  audio: { icon: IconMusic, label: '音频' },
}
const type = computed(() => types[props.kind ?? 'image'])
</script>

<template>
  <span class="element-thumbnail" :class="{ compact }">
    <IconWaveSine v-if="kind === 'audio'" :size="compact ? 18 : 42" aria-hidden="true" />
    <ReferenceThumbnail v-else :element-revision-id="elementRevisionId" :version-id="versionId" fill passive :allow-original="kind !== 'video'" :alt="alt" />
    <span v-if="!compact" class="media-type" :data-studio-hint="type.label" role="img" :aria-label="type.label">
      <component :is="type.icon" :size="15" aria-hidden="true" />
    </span>
  </span>
</template>

<style scoped>
.element-thumbnail { display:grid; place-items:center; position:relative; width:100%; height:100%; min-width:0; overflow:hidden; color:var(--muted-foreground); background:var(--surface-raised); }
.media-type { position:absolute; top:6px; left:6px; display:grid; place-items:center; width:23px; height:23px; color:white; background:rgb(0 0 0 / 68%); border:1px solid rgb(255 255 255 / 24%); border-radius:6px; pointer-events:none; }
</style>
