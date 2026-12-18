<script setup lang="ts">
import { computed, shallowRef } from 'vue'
import { watchDebounced } from '@vueuse/core'
import FolderIcon from './FolderIcon.vue'
import { IconChevronRight, IconSearch, IconCheck, IconFolderPlus } from '@tabler/icons-vue'
import type { ElementRecord } from '@/api/elements'
import { studioMessage } from '@/utils/studioMessage'
import { useElementDestinations } from '@/composables/useElementDestinations'
import DialogHeading from '@/components/shared/DialogHeading.vue'
import { ElDialog, ElForm, ElFormItem, ElInput, ElPagination } from 'element-plus'
import Button from '@/components/ui/Button.vue'
import { useElementBatchCopy } from '@/composables/useElementBatchCopy'
const props = defineProps<{ actions: string[]; allowed: boolean; visible?: boolean; canCreateFolder?: boolean }>()
const emit = defineEmits<{ changed: [ids: string[]]; local: [items: ElementRecord[]] }>()
const {
  active,
  opened,
  fields,
  form,
  projects,
  search,
  page,
  total,
  loading,
  searching,
  checking,
  saving,
  error,
  eligible,
  locked,
  uncertain,
  remaining,
  moving, localMove, open: start,
  close,
  filter,
  submit: transfer,
} = useElementBatchCopy(
  () => props.allowed,
  (ids) => emit('changed', ids),
  () => props.visible !== false,
  () => props.actions,
)
const sources = shallowRef<ElementRecord[]>([])
const title = computed(() => moving.value ? '将元素移动到' : '将元素复制到')
const { folders, expanded, toggle, busy, error: folderError } = useElementDestinations(
  () => props.allowed && opened.value && active.value ? fields.targetProjectId : '',
)
const destinations = computed(() => {
  const entries: { folder: typeof folders.value[number]; depth: number }[] = []
  function append(parent: string | null, depth: number) {
    for (const folder of folders.value.filter(item => item.parentId === parent)) {
      entries.push({ folder, depth })
      if (expanded.value.includes(folder.id)) append(folder.id, depth + 1)
    }
  }
  append(null, 1)
  return entries
})
async function open(items: ElementRecord[], move = false) {
  sources.value = items
  await start(items, move)
}
async function submit() {
  await transfer()
  if (opened.value && !remaining.value.length && fields.items.length && !locked.value) {
    studioMessage.success(moving.value ? '元素已移动' : '元素已复制')
    await close()
  }
}
async function local() {
  await close()
  if (!opened.value) emit('local', sources.value)
}
watchDebounced(search, () => {
  if (opened.value && !locked.value) filter()
}, { debounce: 250 })
defineExpose({ open, locked })
</script>
<template>
  <ElDialog
    :model-value="opened && active"
    :title="title"
    class="batch-copy-dialog"
    align-center
    width="min(366px, 94vw)"
    destroy-on-close
    :transition="{ name: 'element-transfer-fade' }"
    append-to-body
    :before-close="close"
    :show-close="!locked"
    :close-on-press-escape="!locked"
    :close-on-click-modal="false"
  >
    <template #header="{ titleId, titleClass }">
      <DialogHeading :busy="loading || searching || checking" :title-id="titleId" :title-class="titleClass" :title="title" />
    </template>
    <div class="batch-copy-body">
      <p class="transfer-source">{{ sources.length === 1 ? sources[0]?.name : '已选择 ' + sources.length + ' 个元素' }}</p>
      <span v-if="loading" class="sr-only" role="status">正在核验所选元素…</span>
      <ElForm ref="form" :model="fields" label-position="top" :disabled="locked || loading" @submit.prevent="filter">
        <ElFormItem prop="targetProjectId">
          <div class="element-copy-projects">
            <ElInput v-model="search" class="target-search" placeholder="搜索项目" aria-label="搜索项目"
              clearable @keydown.enter.prevent="filter">
              <template #prefix><IconSearch :size="14" /></template>
            </ElInput>
            <span v-if="searching" class="sr-only" role="status">正在加载项目…</span>
            <div class="targets">
              <template v-for="project in projects" :key="project.id">
                <button type="button" class="destination" :aria-pressed="fields.targetProjectId === project.id && !fields.targetFolderId"
                  :disabled="locked || loading" @click="fields.targetProjectId = project.id; fields.targetFolderId = null">
                  <IconChevronRight :size="14" :class="{ down: fields.targetProjectId === project.id }" />
                  <span class="project-initial" aria-hidden="true">{{ Array.from(project.name)[0] }}</span>
                  <span class="target-name">{{ project.name }}</span>
                  <IconCheck v-if="fields.targetProjectId === project.id && !fields.targetFolderId" :size="16" />
                </button>
                <template v-if="project.id === fields.targetProjectId">
                  <button v-for="{ folder, depth } in destinations" :key="folder.id" type="button"
                    class="destination" :style="{ paddingLeft: (8 + depth * 18) + 'px' }"
                    :disabled="locked || loading || busy" :aria-pressed="fields.targetFolderId === folder.id"
                    @click="fields.targetFolderId = folder.id; toggle(folder)">
                    <IconChevronRight v-if="folder.hasChildren" :size="14" :class="{ down: expanded.includes(folder.id) }" />
                    <FolderIcon :size="17" :class="'folder-color-' + folder.color" /><span class="target-name">{{ folder.name }}</span>
                    <IconCheck v-if="fields.targetFolderId === folder.id" :size="16" />
                  </button>
                  <p v-if="folderError" role="alert">{{ folderError }}</p>
                  <p v-if="busy" class="muted">正在加载目录…</p>
                </template>
              </template>
              <p v-if="!searching && !projects.length" class="muted">暂无匹配的项目</p>
            </div>
            <ElPagination
              v-if="total > 10"
              v-model:current-page="page"
              :page-size="10"
              :total="total"
              layout="prev, pager, next"
              :disabled="locked || loading"
            />
          </div>
        </ElFormItem>
        <div class="destination-notes">
          <p v-if="!checking && !loading && !eligible && !localMove && remaining.length" class="muted">
            {{ remaining.some(item => item.hasMedia) ? `请确认两边项目都允许${moving ? '移动' : '复制'}、查看和引用素材，并且目标项目允许创建元素和素材。` : '请选择有创建权限的项目。' }}
          </p>
          <p v-else-if="moving && !localMove && !loading" class="muted">原素材保留。目标项目已有相同版本时直接使用，缺少的自动复制。源元素将移入回收站，原草稿引用可能失效。</p>
          <p v-else-if="!moving" class="muted">重复 ID 自动加数字后缀。副本不继承负责人和审核状态。</p>
          <button v-else-if="canCreateFolder && localMove && !locked && !fields.items.some(item => item.result)" type="button" class="new-folder" @click="local">
            <IconFolderPlus :size="15" />新建文件夹
          </button>
          <p v-else-if="localMove" class="muted">选择项目可移至根目录。</p>
        </div>
        <p v-for="item in remaining.filter(row => row.error)" :key="item.id" role="alert">{{ item.name }} · {{ item.error }}</p>
      </ElForm>
      <p v-if="error" role="alert">{{ error }}</p>
    </div>
    <template #footer>
      <Button class="transfer-cancel" variant="ghost" :disabled="locked" @click="close">取消</Button>
      <Button class="transfer-confirm" :disabled="saving || !eligible || busy || !projects.some(p => p.id === fields.targetProjectId)" @click="submit">{{
        saving ? '处理中…' : uncertain ? '重试未完成项' : moving ? '移动到' : '复制到'
      }}</Button>
    </template>
  </ElDialog>
</template>
<style scoped>
:global(.element-transfer-fade-enter-active) { transition:opacity .12s ease-out; }
:global(.element-transfer-fade-enter-from) { opacity:0; }
.batch-copy-body { max-height:calc(90dvh - 126px); overflow:auto; scrollbar-width:thin; }
.batch-copy-body .transfer-source { margin:0 0 10px; color:var(--muted-foreground); font-size:12px; line-height:18px; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; }
.batch-copy-body :deep(.el-form-item) { margin:0; }
.element-copy-projects { width:100%; min-width:0; }
.target-search :deep(.el-input__wrapper) { background:var(--studio-inset); border-radius:8px; box-shadow:none; padding:0 10px; }
.target-search :deep(.el-input__wrapper.is-focus) { box-shadow:inset 0 0 0 1px var(--studio-edge); }
.target-search :deep(.el-input__inner) { height:32px; font-size:12px; }
.targets { height:clamp(100px, 19vh, 152px); overflow:auto; overscroll-behavior:contain; margin-top:8px; scrollbar-width:thin; scrollbar-color:var(--studio-scroll) transparent; }
.destination,.new-folder { appearance:none; display:flex; align-items:center; gap:8px; border:0; border-radius:7px; background:transparent; color:var(--foreground); padding:0 8px; height:32px; font-size:12px; font-weight:500; line-height:1.4; cursor:pointer; }
.destination { width:100%; text-align:left; }
.destination:hover,.new-folder:hover { background:var(--studio-highlight); }
.destination[aria-pressed=true] { background:color-mix(in srgb, var(--foreground) 11%, transparent); }
.destination:focus-visible,.new-folder:focus-visible { outline:1px solid var(--focus); outline-offset:-1px; }
.project-initial { display:grid; place-items:center; width:19px; height:19px; background:color-mix(in srgb,var(--primary) 24%,var(--studio-inset)); border-radius:5px; font-size:11px; font-weight:600; }
.target-name { flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.down { transform:rotate(90deg); }
.destination-notes { min-height:40px; display:flex; align-items:center; margin-top:6px; }
.new-folder { color:var(--muted-foreground); }
.batch-copy-body .muted,[role=alert] { margin:0; font-size:12px; line-height:1.55; overflow-wrap:anywhere; }
[role=alert] { color:var(--destructive); }
</style>
