<script setup lang="ts">
import { computed } from 'vue'
import { IconX, IconMaximize, IconPlayerPlayFilled } from '@tabler/icons-vue'
import { ElDialog } from 'element-plus'
import DialogHeading from '@/components/shared/DialogHeading.vue'
import { useReferencePreview } from '@/composables/useReferencePreview'
import type { DraftReference } from '@/api/creation'
import ReferenceThumbnail from './ReferenceThumbnail.vue'
import { useReferenceName } from '@/composables/useReferenceName'
const props = defineProps<{ item: DraftReference; projectId: string; disabled: boolean; protected: boolean; video?: boolean; label?: string; videoSummary?: string; canMoveEarlier?: boolean; videoModelVersion?: string }>()
const emit = defineEmits<{ remove: []; moveEarlier: [] }>()
const preview = useReferencePreview(() => !props.disabled, () => props.videoModelVersion)
const frameLabel = () => props.item.mediaRole === 'first_frame' ? '首帧' : props.item.mediaRole === 'last_frame' ? '尾帧' : ''
const name = useReferenceName(() => props.item.elementRevisionId || props.item.mediaRole === 'reference_audio' ? props.item.assetVersionId : '', () => props.item.elementRevisionId || '', () => props.projectId)
const audio = computed(() => props.item.mediaRole === 'reference_audio')
function enlarge() {
  void preview.show({ displayName: name.value || props.label || (props.video ? '参考视频预览' : '参考图片预览'), assetVersionIds: [props.item.assetVersionId], allowedMediaRoles: [props.item.mediaRole] })
}
</script>
<template>
  <figure v-if="audio" class="selected-audio-item">
    <button type="button" class="audio-preview" :disabled="disabled" @click="enlarge">
      <IconPlayerPlayFilled :size="13" /><span>{{ label }}</span>
    </button>
    <button type="button" :disabled="disabled" :aria-label="'移除' + label" @click="emit('remove')"><IconX :size="14" /></button>
  </figure>
  <figure v-else class="selected-reference-item">
  <div class="selected-reference" :aria-label="audio ? '已选参考音频' : video ? '已选参考视频' : '已选参考图片'">
    <span v-if="label && !video" class="image-ordinal">{{ label }}</span>
    <ReferenceThumbnail :version-id="item.assetVersionId" :alt="video ? label : undefined" fill passive :allow-original="!video" />
    <span v-if="item.elementRevisionId" class="element-caption" :title="name ? `@${name}` : '元素引用'">{{ name ? `@${name}` : '@元素' }}</span>
    <IconPlayerPlayFilled v-if="video" class="play-mark" :size="12" aria-hidden="true" />
    <button class="reference-enlarge" type="button" :disabled="disabled" :aria-label="audio ? '试听' + label : `放大参考${video ? '视频' : '图片'} ${item.assetVersionId}`" :title="audio ? '试听' : video ? label : '放大预览'" @click="enlarge"><IconMaximize :size="19" /></button>
    <button class="reference-remove" type="button" :disabled="disabled" :aria-label="`移除${audio ? '音频' : video ? '视频' : '图片'}引用 ${item.assetVersionId}`" title="移除引用及提示词中的对应标签" @click="$emit('remove')"><IconX :size="12" /></button>
  </div>
  <button v-if="frameLabel()" type="button" class="frame-preview" :disabled="disabled" @click="enlarge">{{ frameLabel() }}预览</button>
  </figure>
  <ElDialog :model-value="Boolean(preview.candidate.value)" :width="audio ? 'min(360px, 94vw)' : 'min(1000px, 94vw)'" append-to-body :before-close="preview.close" :close-on-click-modal="false">
    <template #header="{ titleId, titleClass }"><DialogHeading :title-id="titleId" :title-class="titleClass" :title="frameLabel() ? frameLabel() + '提交画面预览' : audio ? name || label || '参考音频试听' : video ? label || '参考视频预览' : '参考图片预览'" /></template>
    <p v-if="preview.loading.value" role="status">正在读取预览…</p>
    <p v-if="preview.error.value" role="alert">{{ preview.error.value }}</p>
    <audio class="audio-player" v-if="preview.url.value && audio" :src="preview.url.value" controls autoplay preload="metadata" aria-label="试听参考音频" />
    <video v-else-if="preview.url.value && video" :src="preview.url.value" controls playsinline preload="metadata" aria-label="参考视频预览" class="selected-reference-preview" />
    <img v-else-if="preview.url.value" :src="preview.url.value" alt="参考图片预览" class="selected-reference-preview" />
    <template v-if="video" #footer>
      <div class="preview-actions"><small>{{ videoSummary }}</small><button v-if="canMoveEarlier" type="button" class="studio-button" :disabled="disabled" @click="emit('moveEarlier')">前移一位</button></div>
    </template>
  </ElDialog>
</template>
<style scoped>
.selected-audio-item { display:flex; align-items:center; gap:1px; margin:0; padding:4px 2px; width:max-content; border-radius:8px; background:var(--surface-hover); }
.selected-audio-item button { display:flex; align-items:center; gap:3px; min-width:0; padding:4px; color:var(--foreground); background:transparent; border:0; cursor:pointer; }
.audio-player { display:block; width:100%; }
.audio-preview span { overflow:hidden; white-space:nowrap; text-overflow:ellipsis; font-size:12px; }
.image-ordinal { position:absolute; bottom:2px; left:2px; z-index:1; pointer-events:none; background:rgb(0 0 0 / 72%); color:white; font-size:10px; padding:0 3px; border-radius:3px; }
.selected-reference-item { flex:0 0 48px; width:48px; margin:0; }
.frame-preview { background:transparent; border:0; padding:3px 0; color:var(--foreground); font-size:11px; cursor:pointer; }
.element-caption { position:absolute; bottom:0; left:0; right:0; z-index:1; padding:8px 3px 3px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; border-radius:0 0 7px 7px; background:linear-gradient(transparent,#000b); color:white; font-size:10px; line-height:14px; pointer-events:none; }
.selected-reference { position:relative; flex:0 0 48px; width:48px; height:48px; border-radius:7px; background:var(--surface-hover); }
.selected-reference :deep(.reference-thumbnail img) { object-fit:cover; }
.selected-reference button { position:absolute; right:2px; top:2px; display:grid; place-items:center; width:18px; height:18px; padding:0; border:0; border-radius:50%; background:var(--surface-raised); color:var(--foreground); cursor:pointer; }
.selected-reference button { opacity:0; transition:opacity .15s; }
.selected-reference:hover button,.selected-reference:focus-within button { opacity:1; }
.selected-reference:hover button:disabled,.selected-reference:focus-within button:disabled { opacity:.45; cursor:not-allowed; }
.selected-reference .reference-enlarge { inset:0; width:100%; height:100%; border-radius:inherit; background:#0005; color:white; }
.selected-reference .reference-remove { z-index:1; }
.selected-reference-preview { display:block; width:100%; height:65vh; object-fit:contain; }
@media (hover:none) { .selected-reference button { opacity:1; } }
.selected-reference button:focus-visible { outline:2px solid var(--focus); }
.play-mark { position:absolute; bottom:3px; left:3px; padding:2px; box-sizing:content-box; border-radius:50%; color:white; background:#0009; pointer-events:none; }
.preview-actions { display:flex; align-items:center; justify-content:space-between; gap:12px; color:var(--muted-foreground); }
</style>
