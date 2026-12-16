<script setup lang="ts">
import Button from '@/components/ui/Button.vue'
import { computed, nextTick, ref, watch } from 'vue'
import type { RoleOption } from '@/utils/referenceRole'
import { DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuLabel } from '@/components/ui/dropdown-menu'
import { IconDots, IconCheck, IconX, IconReplace, IconMaximize, IconPlayerPlayFilled } from '@tabler/icons-vue'
import ReferenceDetailDialog from './ReferenceDetailDialog.vue'
import { useReferencePreview } from '@/composables/useReferencePreview'
import type { DraftReference } from '@/api/creation'
import ReferenceThumbnail from './ReferenceThumbnail.vue'
import { useReferenceName } from '@/composables/useReferenceName'
const props = defineProps<{ reviewError?: string; canDownload?: boolean; item: DraftReference; elementAlias?: string; elementId?: string; options?: RoleOption[]; projectId: string; disabled: boolean; protected: boolean; video?: boolean; editSource?: boolean; originalImage?: boolean; label?: string; videoSummary?: string; canMoveEarlier?: boolean; sourceAction?: string; videoModelVersion?: string }>()
const emit = defineEmits<{ detail: [id: string, version: string]; role: [role: string]; remove: []; moveEarlier: []; source: [anchor: HTMLElement] }>()
const preview = useReferencePreview(() => !props.disabled, () => props.videoModelVersion, true)
watch(() => [props.item.assetVersionId, props.item.elementRevisionId], (next, previous) => {
  if (next[0] !== previous[0] || next[1] !== previous[1]) preview.close()
})
const thumbnail = ref<HTMLElement | null>(null)
async function finishSourceAction() {
  await nextTick()
  if (!props.disabled && thumbnail.value) emit('source', thumbnail.value)
}
const frameLabel = () => props.item.mediaRole === 'first_frame' ? '首帧' : props.item.mediaRole === 'last_frame' ? '尾帧' : ''
const slotLabel = computed(() => props.originalImage ? '原图' : props.editSource ? '原片' : frameLabel())
const name = computed(() => props.elementAlias || assetName.value)
const assetName = useReferenceName(() => !props.item.elementRevisionId && props.item.mediaRole === 'reference_audio' ? props.item.assetVersionId : '', () => props.item.elementRevisionId || '', () => props.projectId)
const audio = computed(() => props.item.mediaRole === 'reference_audio')
function enlarge() {
  void preview.show({ elementRevisionId: props.item.elementRevisionId || undefined, displayName: name.value || props.label || (props.video ? '参考视频预览' : '参考图片预览'), assetVersionIds: [props.item.assetVersionId], allowedMediaRoles: [props.item.mediaRole] })
}
</script>
<template>
  <figure v-if="audio" class="selected-reference-item">
    <div class="selected-reference">
      <button type="button" class="audio-preview" :aria-label="'试听' + label" :data-studio-hint="name || label" :disabled="disabled" @click="enlarge">
        <IconPlayerPlayFilled :size="14" /><span>{{ label }}</span>
      </button>
      <button v-if="elementId && item.elementRevisionId" type="button" class="element-caption" :disabled="disabled"
      :aria-label="'查看元素 @' + name" :data-studio-hint="'@' + name" @click="emit('detail', elementId, item.assetVersionId)">@{{ name }}</button>
      <button type="button" class="reference-remove" :disabled="disabled" :aria-label="'移除' + label" @click="emit('remove')"><IconX :size="12" /></button>
    </div>
    <span v-if="reviewError" role="img" class="review-error" :aria-label="reviewError" :data-studio-hint="reviewError">!</span>
  </figure>
  <figure v-else class="selected-reference-item" :class="{ 'source-first': editSource }">
  <div ref="thumbnail" class="selected-reference" :aria-label="audio ? '已选参考音频' : video ? '已选参考视频' : '已选参考图片'">
    <ReferenceThumbnail :element-revision-id="item.elementRevisionId" :version-id="item.assetVersionId" :alt="video ? label : undefined" fill passive :allow-original="!video" />
    <button v-if="elementId && item.elementRevisionId" type="button" class="element-caption" :disabled="disabled"
      :aria-label="'查看元素 @' + name" :data-studio-hint="'@' + name" @click="emit('detail', elementId, item.assetVersionId)">@{{ name }}</button>
    <span v-else-if="item.elementRevisionId" class="element-caption" :data-studio-hint="name ? `@${name}` : '元素引用'">{{ name ? `@${name}` : '@元素' }}</span>
    <span v-if="slotLabel" class="source-badge">{{ slotLabel === '首帧' ? '开始' : slotLabel === '尾帧' ? '结束' : slotLabel }}</span>
    <IconPlayerPlayFilled v-if="video" class="play-mark" :size="12" aria-hidden="true" />
    <button class="reference-enlarge" type="button" :disabled="disabled" :aria-label="frameLabel() ? frameLabel() + '预览' : audio ? '试听' + label : `放大参考${video ? '视频' : '图片'} ${item.assetVersionId}`" :data-studio-hint="audio ? '试听' : video ? label : '放大预览'" @click="enlarge"></button>
    <DropdownMenu :modal="false">
      <DropdownMenuTrigger as-child>
        <button type="button" class="reference-more" :disabled="disabled" :aria-label="'参考素材更多操作 ' + item.assetVersionId"><IconDots :size="15" /></button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" :side-offset="21" class="min-w-36 rounded-xl p-1.5" @close-auto-focus.prevent>
        <template v-if="options?.length">
          <DropdownMenuLabel class="text-xs text-muted-foreground">用作</DropdownMenuLabel>
          <DropdownMenuItem v-for="option in options" :key="option.role" :disabled="!!option.issue"
            @select="!option.current && emit('role', option.role)">
            {{ option.label }}<IconCheck v-if="option.current" class="ml-auto" />
            <span v-if="option.issue" class="max-w-36 text-xs">{{ option.issue }}</span>
          </DropdownMenuItem>
          <DropdownMenuSeparator />
        </template>
        <DropdownMenuItem @select="enlarge"><IconMaximize />全屏</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
    <button v-if="slotLabel && !frameLabel()" class="reference-replace" type="button" :disabled="disabled" :aria-label="'更换' + slotLabel" :data-studio-hint="'更换' + slotLabel" @click="thumbnail && emit('source', thumbnail)"><IconReplace :size="13" /></button>
    <button class="reference-remove" type="button" :disabled="disabled" :aria-label="`移除${audio ? '音频' : video ? '视频' : '图片'}引用 ${item.assetVersionId}`" data-studio-hint="移除引用及提示词中的对应标签" @click="$emit('remove')"><IconX :size="12" /></button>
  </div>
    <span v-if="reviewError" role="img" class="review-error" :aria-label="reviewError" :data-studio-hint="reviewError">!</span>
  </figure>
  <ReferenceDetailDialog v-if="preview.candidate.value" :detail="preview.detail.value" :url="preview.url.value"
    :loading="preview.loading.value" :error="preview.error.value" :alias="elementAlias" :item="item"
    :can-download="canDownload" :label="slotLabel || label" :summary="videoSummary"
    @close="preview.close" @retry="enlarge">
    <Button v-if="(slotLabel && !frameLabel()) || sourceAction" type="button" variant="outline" :disabled="disabled"
      @click="preview.close(); finishSourceAction()">{{ slotLabel ? '更换' + slotLabel : sourceAction }}</Button>
    <Button v-if="canMoveEarlier" type="button" variant="outline" :disabled="disabled" @click="emit('moveEarlier')">前移一位</Button>
    <Button type="button" variant="outline" :disabled="disabled" @click="preview.close(); emit('remove')">移除引用</Button>
  </ReferenceDetailDialog>
</template>
<style scoped>
.selected-reference button.audio-preview { inset:0; width:100%; height:100%; align-content:center; gap:2px; border-radius:inherit; background:transparent; opacity:1; }
.audio-preview span { overflow:hidden; white-space:nowrap; text-overflow:ellipsis; font-size:12px; }
.selected-reference-item.source-first { order:-1; }
.review-error { position:absolute; z-index:4; top:0; left:0; display:grid; place-items:center; width:16px; height:16px; border-radius:50%; background:var(--destructive); color:var(--destructive-foreground); font-size:12px; font-weight:800; }
.selected-reference-item:has(.review-error) .selected-reference { box-shadow:0 0 0 2px var(--destructive); }
.selected-reference-item { position:relative; flex:0 0 var(--composer-thumbnail-size); width:var(--composer-thumbnail-size); margin:0; }
.element-caption { position:absolute; bottom:0; left:0; right:0; z-index:1; padding:8px 3px 3px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; border-radius:0 0 7px 7px; background:linear-gradient(transparent,#000b); color:white; font-size:10px; line-height:14px; pointer-events:none; }
.selected-reference { position:relative; width:100%; aspect-ratio:1; border-radius:7px; background:var(--surface-hover); }
.selected-reference :deep(.reference-thumbnail img) { object-fit:cover; }
.selected-reference button { position:absolute; right:2px; top:2px; display:grid; place-items:center; width:18px; height:18px; padding:0; border:0; border-radius:50%; background:var(--surface-raised); color:var(--foreground); cursor:pointer; }
.selected-reference button { opacity:0; transition:opacity .15s; }
.selected-reference:hover button,.selected-reference:focus-within button { opacity:1; }
.selected-reference:hover button:disabled,.selected-reference:focus-within button:disabled { opacity:.45; cursor:not-allowed; }
.selected-reference .reference-enlarge { inset:0; width:100%; height:100%; border-radius:inherit; background:#0005; color:white; }
.selected-reference .reference-replace { left:2px; right:auto; z-index:1; }
.selected-reference:is(:hover,:focus-within,:has([data-state=open])) { outline:1px solid #fffd; }
.selected-reference .reference-more { inset:50% auto auto 50%; transform:translate(-50%,-50%); width:21px; height:21px; background:#151515cd; color:white; z-index:2; }
.selected-reference .reference-more[data-state=open] { opacity:1; }
.selected-reference .reference-remove { z-index:3; top:-4px; right:-4px; background:#222e; color:white; }
.selected-reference button.element-caption { display:block; top:auto; bottom:0; left:0; width:100%; height:16px; padding:0 3px; border-radius:0 0 7px 7px; background:#0009; color:white; opacity:1; pointer-events:auto; }
.selected-reference button.element-caption:hover { text-decoration:underline; }
.selected-reference:has(.source-badge) button.element-caption { border-radius:7px 7px 0 0; }
.selected-reference:has(.element-caption) .reference-replace { display:none; }
@media (hover:none) { .selected-reference button { opacity:1; } }
.selected-reference button:focus-visible { outline:2px solid var(--focus); }
.source-badge { position:absolute; bottom:2px; left:2px; z-index:1; border-radius:3px; padding:1px 3px; background:#000b; color:white; font-size:10px; line-height:13px; pointer-events:none; }
.source-badge + .play-mark { left:auto; right:2px; }
.selected-reference:has(.source-badge) .element-caption { top:0; bottom:auto; }
.play-mark { position:absolute; bottom:3px; left:3px; padding:2px; box-sizing:content-box; border-radius:50%; color:white; background:#0009; pointer-events:none; }
</style>
