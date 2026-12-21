<script setup lang="ts">
import EmptyState from '@/components/shared/EmptyState.vue'
import { computed, ref, watch } from 'vue'
import { EditorContent } from '@tiptap/vue-3'
import { ElAlert, ElPopover } from 'element-plus'
import { useEventListener, useIntersectionObserver } from '@vueuse/core'
import { IconCheck, IconAt, IconCircleX, IconArrowBackUp } from '@tabler/icons-vue'
import ReferenceThumbnail from '@/components/projects/ReferenceThumbnail.vue'
import ElementEditor from '@/components/projects/ElementEditor.vue'
import Button from '@/components/ui/Button.vue'
import { usePromptReferencePreview } from '@/composables/usePromptReferencePreview'
import type { DraftReference, ModelCapability } from '@/api/creation'
import type { PromptDocument } from '@/utils/promptDocument'
import { referenceLimitNotice } from '@/utils/referenceLimitNotice'
import { usePromptEditor } from '@/composables/usePromptEditor'

const props = defineProps<{
  videoAction?: 'edit' | 'before' | 'after'
  imageEdit?: boolean
  disabled?: boolean
  references: DraftReference[]
  projectId: string
  model?: ModelCapability | null
  context: string
}>()
const document = defineModel<PromptDocument>({ required: true })
const emit = defineEmits<{
  apply: [value: { prompt: PromptDocument; references: DraftReference[] }]
}>()
const clearedPrompt = ref<PromptDocument>()
const hasPrompt = computed(() => document.value.content.some(paragraph =>
  paragraph.content.some(node => node.type === 'mention' || node.text.length > 0)))
watch(hasPrompt, () => {
  if (hasPrompt.value) clearedPrompt.value = undefined
})
watch([() => props.context, () => JSON.stringify(props.references)], () => { clearedPrompt.value = undefined })
function togglePrompt() {
  if (props.disabled) return
  if (clearedPrompt.value) {
    document.value = clearedPrompt.value
    clearedPrompt.value = undefined
  } else if (hasPrompt.value) {
    clearedPrompt.value = document.value
    document.value = { schemaVersion: 1, type: 'doc', content: [{ type: 'paragraph', content: [] }] }
  }
}
const editorState = {
  get document() {
    return document.value
  },
  get references() {
    return props.references
  },
  get projectId() {
    return props.projectId
  },
  get model() {
    return props.model
  },
  get disabled() {
    return props.disabled
  },
  get context() {
    return props.context
  },
}
const { replacing, dismiss, editor, rows, picker, error, visible, anchor, highlighted, select, insert } =
  usePromptEditor(
    () => editorState,
    (value) => emit('apply', value),
  )
const replacementInput = ref<HTMLInputElement>()
useEventListener('pointerdown', event => {
  if (replacing.value && event.target instanceof Element && !event.target.closest('.prompt-element-suggestions')) dismiss()
}, { capture: true })
function navigateReplacement(event: KeyboardEvent) {
  if (event.isComposing) return
  if (event.key === 'Escape') dismiss()
  else if (event.key === 'Enter') select(highlighted.value)
  else if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
    const count = rows.value.length
    const step = event.key === 'ArrowDown' ? 1 : -1
    for (let i = 1; i <= count; i++) {
      const index = (highlighted.value + step * i + count) % count
      if (!rows.value[index]?.disabled) { highlighted.value = index; break }
    }
  } else return
  event.preventDefault()
  event.stopPropagation()
}
const suggestionList = ref<HTMLElement>()
const nextPageMarker = ref<HTMLElement>()
useIntersectionObserver(nextPageMarker, ([entry]) => {
  if (entry?.isIntersecting && entry.target === nextPageMarker.value && visible.value && !picker.error.value)
    void picker.loadMore()
}, { root: suggestionList, rootMargin: '0px 0px 120px 0px' })

watch([visible, picker.q], () => {
  if (suggestionList.value) suggestionList.value.scrollTop = 0
}, { flush: 'post' })
watch(highlighted, index => {
  const list = suggestionList.value
  const option = list?.querySelectorAll<HTMLElement>('[role="option"]')[index]
  if (!list || !option || !visible.value) return
  const bounds = list.getBoundingClientRect()
  const item = option.getBoundingClientRect()
  if (item.top < bounds.top) list.scrollTop += item.top - bounds.top
  else if (item.bottom > bounds.bottom) list.scrollTop += item.bottom - bounds.bottom
}, { flush: 'post' })
const preview = usePromptReferencePreview(
  () => props.projectId,
  () => props.references,
  () => !!props.disabled,
)
watch(replacing, value => {
  if (value) preview.visible.value = false
})
defineExpose({ referenceLimit: computed(() => referenceLimitNotice(error.value)), insert, focus: () => editor.value?.commands.focus('end') })
</script>

<template>
  <div class="composer-rich-prompt" :data-video-action="videoAction" :class="{ disabled, 'is-image-edit': imageEdit, 'is-empty': !hasPrompt }">
    <button v-if="hasPrompt || clearedPrompt" type="button" class="prompt-clear" :disabled="disabled"
      :aria-label="clearedPrompt ? '撤销清空提示词' : '清空提示词'" @click="togglePrompt">
      <IconArrowBackUp v-if="clearedPrompt" :size="16" aria-hidden="true" />
      <IconCircleX v-else :size="16" aria-hidden="true" />
    </button>
    <EditorContent :editor="editor" @mouseover="!visible && preview.show($event)" @mousedown="preview.hide" @mouseleave="preview.hide" />
    <ElPopover
      :visible="visible"
      :virtual-ref="anchor"
      virtual-triggering
      placement="top-start"
      :width="replacing ? 264 : 300"
      @after-enter="replacementInput?.focus({ preventScroll: true })"
      :show-arrow="false"
      popper-class="prompt-element-suggestions"
    >
      <div v-if="replacing" class="replace-search">
        <strong>替换 @{{ replacing.label }}</strong>
        <input ref="replacementInput" v-model="picker.q.value" placeholder="搜索素材或元素" aria-label="搜索素材或元素"
          @input="highlighted = 0; picker.search()" @keydown="navigateReplacement" />
      </div>
      <div v-if="rows.length || picker.loading.value || picker.error.value" ref="suggestionList" class="mention-scroll">
        <div v-if="rows.length" role="listbox" aria-label="素材与元素候选" :aria-busy="picker.loading.value">
          <template v-for="(row, index) in rows" :key="`${row.candidate.kind}:${row.candidate.id}`">
          <div v-if="replacing && row.candidate.kind !== rows[index - 1]?.candidate.kind" class="replacement-group">{{ row.candidate.kind === 'asset' ? '参考素材' : '元素' }}</div>
          <button
            type="button"
            role="option"
            :aria-selected="index === highlighted"
            :disabled="row.disabled"
            class="mention-option"
            :class="{ active: index === highlighted }"
            @mousedown.prevent
            @click="select(index)"
          >
            <span v-if="row.candidate.allowedMediaRoles.includes('reference_audio')" aria-hidden="true">♫</span>
            <ReferenceThumbnail
              v-else-if="row.candidate.assetVersionIds.length"
              :element-revision-id="row.candidate.elementRevisionId" :version-id="row.candidate.primaryAssetVersionId || row.candidate.assetVersionIds[0]!"
              passive
              allow-original
            />
            <span class="mention-option-copy"
              ><strong>{{ row.candidate.kind === 'element' && row.candidate.alias || row.candidate.displayName }}</strong
              ><small v-if="row.disabled">{{ row.issue }}</small></span
            >
            <IconCheck v-if="row.selected" :size="16" class="mention-check" aria-label="已在提示词中引用" />
          </button>
          </template>
        </div>
        <div v-if="picker.error.value" class="mention-status" role="alert">
          {{ picker.error.value }}
          <Button variant="ghost" type="button" @mousedown.prevent
            @click="picker.hasMore.value ? picker.loadMore() : picker.search()">重试</Button>
        </div>
        <div v-else-if="picker.loading.value" class="mention-status" role="status">
          {{ picker.rows.value.length ? '正在加载更多元素…' : '正在查找…' }}
        </div>
        <div v-else-if="picker.hasMore.value" ref="nextPageMarker" class="mention-marker" aria-hidden="true" />
      </div>
      <EmptyState v-else compact>没有匹配的项目元素，可使用下方 @ 浏览或创建。</EmptyState>
    </ElPopover>
    <ElPopover
      :visible="!visible && preview.visible.value"
      :virtual-ref="preview.anchor.value"
      virtual-triggering
      placement="top"
      :width="122"
      :show-arrow="false"
      popper-class="prompt-reference-preview"
    >
      <div @mouseenter="preview.keep" @mouseleave="preview.hide">
        <div class="mention-preview-media">
          <ReferenceThumbnail
            v-if="preview.reference.value && preview.reference.value.mediaRole !== 'reference_audio'"
            :element-revision-id="preview.reference.value.elementRevisionId" :version-id="preview.reference.value.assetVersionId"
            passive
            allow-original
            fill
            class="mention-preview-image"
          />
          <strong class="mention-preview-label" :data-studio-hint="`@${preview.label.value}`">@{{ preview.label.value }}</strong>
        </div>
        <Button
          v-if="preview.reference.value && !preview.reference.value.elementRevisionId && preview.reference.value.mediaRole !== 'reference_audio'"
          variant="outline"
          class="mention-preview-save"
          :disabled="disabled || preview.creator.loading.value"
          @click="preview.saveAsElement"
          ><IconAt :size="13" />保存为元素</Button
        >
        <p v-if="preview.error.value || preview.creator.error.value" role="alert">
          {{ preview.error.value || preview.creator.error.value }}
        </p>
      </div>
    </ElPopover>
    <ElementEditor
      v-if="preview.creator.open.value && preview.initialAsset.value"
      visible
      :project-id="projectId"
      :element-id="null"
      :initial-asset="preview.initialAsset.value"
      :actions="preview.creator.actions.value"
      @close="preview.creator.open.value = false"
      @saved="preview.creator.open.value = false"
    />
    <ElAlert v-if="error && !referenceLimitNotice(error)" :title="error" type="warning" show-icon :closable="false" />
  </div>
</template>

<style scoped>

.composer-rich-prompt {
  position:relative;
  width: 100%;
  color: var(--foreground);
}
.prompt-clear {
  position:absolute; top:50%; right:0; transform:translateY(-50%);
  display:grid; place-items:center; width:28px; height:28px; padding:0; border:0; border-radius:6px;
  color:var(--muted-foreground); background:transparent; cursor:pointer;
}
.prompt-clear:hover:enabled { color:var(--foreground); background:var(--surface-hover); }
.prompt-clear:focus-visible { outline:2px solid var(--focus); }
.composer-rich-prompt:has(.prompt-clear) :deep(.tiptap) { margin-right:32px; }
.composer-rich-prompt.disabled {
  opacity: 0.6;
}
:deep(.tiptap) {
  border-radius: 8px;
  min-height: 58px;
  max-height: min(280px, 40dvh);
  overflow-x: hidden;
  overflow-y: auto;
  padding: 0 4px;
  border: 0;
  outline: none;
  box-shadow: none;
  font-size: 12px;
  line-height: 1.7;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
:deep(.tiptap:focus),
:deep(.tiptap:focus-visible) {
  background-color: color-mix(in srgb, var(--foreground) 4%, transparent);
  outline: none;
  border: 0;
  box-shadow: none;
}
:deep(.tiptap p) {
  margin: 0;
  padding: 0;
}
/* 末尾换行也会产生 br，不能只用子元素数量判断正文为空。 */
.composer-rich-prompt.is-empty :deep(.tiptap p:only-child:has(> br:only-child)::before) {
  content: var(--prompt-placeholder, '描述你想创作的画面，输入 @ 引用元素…');
  color: var(--muted-foreground);
  float: left;
  pointer-events: none;
  height: 0;
}
.replace-search { display:grid; gap:8px; padding:6px; font-size:13px; }
.replace-search strong { white-space:nowrap; text-overflow:ellipsis; overflow:hidden; }
.replace-search input { width:100%; min-width:0; background:var(--surface-hover); color:var(--foreground); padding:7px 10px; border:0; border-radius:8px; }
.replacement-group { padding:8px; font-size:12px; color:var(--muted-foreground); }
.replace-search + .mention-scroll { max-height:min(260px, 35vh); }
.replace-search + .mention-scroll .mention-option { min-height:42px; padding:4px 8px; }
:deep(.prompt-element-tag) {
  cursor:pointer;
  display: inline-block;
  box-sizing: border-box;
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
  vertical-align: middle;
  line-height: 1.35;
  padding: 2px 6px;
  border-radius: 5px;
  background: color-mix(in srgb, var(--primary) 18%, transparent);
  color: var(--mention-foreground, var(--foreground));
  font-weight: 650;
}
.mention-option {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 60px;
  width: 100%;
  padding: 8px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--foreground);
  cursor: pointer;
  text-align: left;
}
.mention-option.active,
.mention-option:hover {
  background: var(--surface-hover);
}
.mention-option:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.mention-option small {
  color: var(--muted-foreground);
}
.prompt-error {
  color: var(--el-color-danger);
  font-size: 12px;
  margin: 4px;
}
</style>

<style scoped>
[data-video-action="edit"] { --prompt-placeholder: '描述要改什么、保留什么，例如把白天改成黄昏，保留人物动作…'; }
[data-video-action="before"] { --prompt-placeholder: '描述原片开始前的画面，例如镜头从街口移向人物…'; }
[data-video-action="after"] { --prompt-placeholder: '描述原片结束后发生什么，例如人物转身走向门口…'; }
.is-image-edit { --prompt-placeholder: '描述要修改和保留的内容，输入 @ 引用元素…'; }
:global(.dark .prompt-element-tag) {
  color: var(--primary);
}
.mention-option :deep(.reference-thumbnail) {
  width: 44px;
  height: 44px;
  flex: 0 0 44px;
  border: 0;
}
.mention-option :deep(img) {
  object-fit: cover;
}
.mention-option-copy {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.mention-option-copy small {
  display: block;
}
.mention-check {
  color: var(--muted-foreground);
  flex-shrink: 0;
}
.mention-scroll {
  max-height: min(360px, 45dvh);
  overflow-y: auto;
  overscroll-behavior: contain;
}
.mention-marker { height: 1px; }
.mention-status {
  padding: 8px;
  color: var(--muted-foreground);
  font-size: 13px;
  text-align: center;
  overflow-wrap: anywhere;
}
.mention-preview-media {
  position: relative;
  width: 100%;
  aspect-ratio: 1;
  overflow: hidden;
  border-radius: 8px;
  background: var(--surface-hover);
  border: 1px solid var(--border);
}
.mention-preview-image :deep(img) { object-fit: cover; }
.mention-preview-label {
  position: absolute;
  inset: auto 0 0;
  padding: 16px 5px 5px;
  color: white;
  background: linear-gradient(transparent, #0009);
  font-size: 12px;
  font-weight: 700;
  line-height: 1.3;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  pointer-events: none;
}
.mention-preview-save {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  width: 100%;
  height: 20px;
  min-height: 20px;
  margin: 2px 0 0;
  padding: 0 4px;
  line-height: 18px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--surface-hover);
  color: var(--foreground);
  font-size: 11px;
  font-weight: 650;
}
.mention-preview-save svg { color: var(--muted-foreground); flex-shrink: 0; }
.mention-preview-save:hover { background: var(--surface-raised); }
</style>

<style>
.prompt-reference-preview.el-popover {
  padding: 6px;
  min-width: 0;
  max-width: calc(100vw - 24px);
  border: 0;
  border-radius: 12px;
  background: var(--surface-raised);
  color: var(--foreground);
  box-shadow: 0 6px 16px #0003;
}
</style>
