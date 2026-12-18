<script setup lang="ts">
import { computed, ref } from 'vue'
import { useElementVisibility } from '@vueuse/core'
import { IconArrowBackUp, IconTrash, IconFolder, IconPhoto, IconMovie, IconMusic, IconFileText, IconBox, IconPlayerPlayFilled, IconSparkles, IconCloud } from '@tabler/icons-vue'
import { Checkbox } from '@/components/ui/checkbox'
import { readTrashThumbnail, type TrashEntry } from '@/api/projectTrash'
import { useReferenceThumbnail } from '@/composables/useReferenceThumbnail'
import { formatProjectDate } from '@/utils/projects'

const props = defineProps<{ canPurge: boolean; projectId: string; item: TrashEntry; selected: boolean; busy: boolean; now: number }>()
defineEmits<{ select: [checked: boolean]; restore: []; purge: []; preview: [] }>()
const card = ref<HTMLElement>()
const visible = useElementVisibility(card)
const media = computed(() => props.item.mediaType)
const cover = computed(() => props.item.kind === 'element' || media.value === 'image' || media.value === 'video')
const { url, mediaFailed } = useReferenceThumbnail(() => props.item.id, () => visible.value && cover.value, () => false,
  (id, signal) => readTrashThumbnail(props.projectId, id, signal))
const icon = computed(() => props.item.kind === 'folder' ? IconFolder : props.item.kind === 'element' ? IconBox :
  media.value === 'video' ? IconMovie : media.value === 'audio' ? IconMusic : media.value === 'document' ? IconFileText : IconPhoto)
const categories = { character: '角色', scene: '场景', prop: '道具', other: '其他' }
const caption = computed(() => props.item.kind === 'element' && props.item.alias
  ? `${categories[props.item.category ?? 'other']} · @${props.item.alias}` : props.item.name)
const label = computed(() => props.item.kind === 'asset' ? (props.item.generated ? '生成' : '上传') : props.item.kind === 'element' ? '元素' : '文件夹')
const days = computed(() => Math.max(0, Math.ceil((Date.parse(props.item.restoreUntil) - props.now) / 86400000)))
</script>
<template>
  <article ref="card" :class="{ selected }" :aria-label="item.name">
    <div class="cover" :title="'删除于 ' + formatProjectDate(item.deletedTime)">
      <img v-if="url" :src="url" :alt="item.name" @error="mediaFailed(($event.target as HTMLImageElement).src)" />
      <div v-else class="fallback"><component :is="icon" :size="38" /><span>{{ item.name }}</span></div>
      <span v-if="media === 'video' && url" class="asset-video-play" aria-hidden="true"><IconPlayerPlayFilled :size="30" /></span>
      <button class="open-detail" type="button" :aria-label="'查看详情 ' + item.name" :disabled="busy" @click="$emit('preview')" />
      <Checkbox class="pick" :aria-label="'选择 ' + item.name" :model-value="selected" :disabled="busy || !item.canRestore"
        @update:model-value="$emit('select', $event === true)" />
      <div class="tools">
        <button type="button" :disabled="busy || !item.canRestore" :aria-label="'恢复 ' + item.name"
          :data-studio-hint="item.canRestore ? '恢复' : '不可恢复'" @click="$emit('restore')"><IconArrowBackUp :size="19" /></button>
        <button v-if="canPurge" type="button" :disabled="busy" :aria-label="'永久删除 ' + item.name" data-studio-hint="永久删除"
          @click="$emit('purge')"><IconTrash :size="17" /></button>
      </div>
    </div>
    <footer><span class="name" :title="item.name">{{ caption }}</span>
      <span :title="'恢复期限 ' + formatProjectDate(item.restoreUntil)">{{ days ? days + ' 天' : '已过期' }}</span>
      <span class="source" :aria-label="label" role="img" :data-studio-hint="label">
        <component :is="item.kind === 'asset' ? (item.generated ? IconSparkles : IconCloud) : icon" :size="15" />
      </span>
    </footer>
  </article>
</template>
<style scoped>
article { break-inside:avoid; background:var(--surface-raised); position:relative; color:var(--foreground); }
article.selected::after { content:''; position:absolute; inset:0; border:2px solid var(--foreground); pointer-events:none; }
.asset-filmstrip .cover { max-height:75dvh; }
.asset-filmstrip .cover img { object-fit:contain; }
.cover { position:relative; aspect-ratio:var(--media-ratio); background:var(--surface); overflow:hidden; }
img { width:100%; height:100%; display:block; object-fit:cover; }
.fallback { position:absolute; inset:0; display:grid; justify-items:center; align-content:center; gap:10px; padding:12px; color:var(--muted-foreground); font-size:12px; }
.fallback span,.name { max-width:100%; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.open-detail { position:absolute; inset:0; background:transparent; border:0; cursor:pointer; }
.open-detail:focus-visible { outline:2px solid var(--foreground); outline-offset:-3px; }
.cover :deep(.pick),.tools { position:absolute; top:10px; opacity:0; transition:opacity .15s; }
.cover :deep(.pick) { left:10px; width:18px; height:18px; border:2px solid #fffb; background:#16171985; border-radius:6px; }
.cover :deep(.pick[data-state=checked]) { background:white; color:#111; border-color:white; }
.tools { right:10px; display:grid; gap:7px; }
.tools button { width:32px; height:32px; display:grid; place-items:center; border-radius:50%; border:1px solid #ffffff29; background:#141518b8; color:white; cursor:pointer; }
.tools button:hover { background:#16171b; }
.tools button:disabled { opacity:.45; cursor:default; }
footer { display:flex; align-items:center; gap:10px; height:32px; padding:0 9px; font-size:12px; }
.name { flex:1; min-width:0; font-weight:600; }
.source { display:flex; }
footer { background:var(--surface); border-top:1px solid var(--border); white-space:nowrap; }
footer span:not(:first-child) { color:var(--muted-foreground); }
@media (hover:hover) {
  article:not(:hover,:focus-within) .tools { pointer-events:none; }
}
@media (prefers-reduced-motion:reduce) {
  .cover :deep(.pick),.tools { transition:none; }
}
article:is(:hover,:focus-within) .tools,article:is(:hover,:focus-within,.selected) :deep(.pick) { opacity:1; }
@media (hover:none) { .cover :deep(.pick),.tools { opacity:1; } }
</style>
