<script setup lang="ts">
import FolderIcon from './FolderIcon.vue'
import { DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuLabel, DropdownMenuItem } from '@/components/ui/dropdown-menu'
import type { UsePreviewAsset } from '@/composables/useVideoAssetMenu'
import DialogHeading from '@/components/shared/DialogHeading.vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useFolderPresentation } from '@/composables/useFolderPresentation'
import ProjectTrash from './ProjectTrash.vue'
import { studioMessage } from '@/utils/studioMessage'
import FolderDestinationTree from './FolderDestinationTree.vue'
import ProjectAssets from './ProjectAssets.vue'
import '@/styles/folders.css'
import {
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElSelect,
  ElOption,
  ElPagination,
  type FormRules,
} from 'element-plus'
import { IconFolder, IconPlus, IconTrash, IconSearch, IconSparkles, IconSortDescending, IconCheck, IconX } from '@tabler/icons-vue'
import AssetProjectTarget from './AssetProjectTarget.vue'
import { useFolderTransferCheck } from '@/composables/useFolderTransferCheck'
import { useFolders } from '@/composables/useFolders'
import type { FolderColor, FolderSort } from '@/api/folders'
import FolderTreeNode from './FolderTreeNode.vue'
import Button from '@/components/ui/Button.vue'
import type { GenerationSummary } from '@/api/generations'
const props = defineProps<{
  generations: GenerationSummary[]
  projectActions?: string[]
  projectId: string
  visible?: boolean
  sidebar?: boolean
  navigationActive?: boolean
  canWrite: boolean
  canUpload: boolean
  canDownload: boolean
  canGenerate?: boolean
  useAsset?: UsePreviewAsset
}>()
const emit = defineEmits<{ elementFoldersChanged: [movedAway: boolean]; useElements: [items: import('@/api/elements').ElementRecord[], completed: () => void]; create: []; selectionChange: [count: number]; emptyChange: [state: { folderId: string | null; empty: boolean }] }>()
const destinationTreeBusy = ref(false)
const folderQuery = ref('')
const searchInput = ref<InstanceType<typeof ElInput>>()
const searchOpen = ref(false)
const searchTrigger = ref<HTMLButtonElement>()
const sortOptions = { createdAsc: '最早创建', createdDesc: '最近创建', updatedDesc: '最近修改', nameAsc: '名称 A-Z', nameDesc: '名称 Z-A' } as const
const sorting = ref(false)
async function toggleSearch(open: boolean) {
  searchOpen.value = open
  folderQuery.value = ''
  await nextTick()
  if (open) searchInput.value?.focus()
  else searchTrigger.value?.focus()
}
const assetRefreshKey = ref(0)
const assetPanel = ref<InstanceType<typeof ProjectAssets>>()
const galleryLayout = ref<'square' | 'masonry'>('square')
const gallerySize = ref(3)
const {
  active,
  assetCounts,
  refreshCounts,
  rows,
  roots,
  crumbs,
  children,
  expanded,
  currentId,
  loading,
  pending: writing,
  saveLocked: pending,
  saveUncertain,
  transferUncertain,
  error,
  search,
  sort,
  page,
  total,
  trash,
  dialog,
  closeEditor,
  form,
  fields,
  editing,
  dialogError,
  treeNext,
  loadTree,
  toggle,
  refresh,
  navigate,
  showTrash,
  filter,
  changePage,
  startCreate,
  startEdit,
  save,
  remove,
  destinationSource,
  destinationOpen,
  destinationProject, chooseDestinationProject,
  destinationMode,
  destinationCrumbs,
  destinationLoading,
  chooseDestination,
  startDestination,
  startDestinationCreate,
  createInDestination,
  transfer: submitTransfer,
} = useFolders(props.projectId, () => props.visible !== false, props.sidebar ? 'createdDesc' : 'nameAsc',
  (folder, movedAway) => { if (folder.folderKind === 'element') emit('elementFoldersChanged', movedAway) })
const { allowed: treeAllowed, checking: treeChecking, error: treeError, browsing, reuseNotice } = useFolderTransferCheck(
  () => active.value && destinationOpen.value && props.canWrite ? destinationSource.value?.id : undefined,
  () => destinationProject.value.id, () => destinationMode.value,
)
const canCross = computed(() => Boolean(props.projectActions?.includes('transfer:' + destinationMode.value)))
const sameProject = computed(() => destinationProject.value.id === props.projectId)
const canSubmitTransfer = computed(() =>
  treeAllowed.value && !writing.value && !saveUncertain.value && !destinationLoading.value &&
  !destinationTreeBusy.value && props.canWrite && (sameProject.value || canCross.value) &&
  (transferUncertain.value || !sameProject.value || destinationMode.value !== 'move' ||
    (destinationCrumbs.value.at(-1)?.id ?? null) !== destinationSource.value?.parentId))
function transfer() {
  if (canSubmitTransfer.value) void submitTransfer()
}
watch(error, value => { if (value && !trash.value && props.visible !== false) studioMessage.error(value) })
const personal = useFolderPresentation(expanded, loadTree)
const orderedRoots = computed(() => personal.arrange(roots.value))
const orderedChildren = computed(() => Object.fromEntries(Object.entries(children).map(([id, values]) => [id, personal.arrange(values)])))
const { usePersonalOrder } = personal
async function sortFolders(value: FolderSort) {
  if (sorting.value || (value === sort.value && !usePersonalOrder.value)) return
  sorting.value = true
  sort.value = value
  usePersonalOrder.value = false
  try {
    await loadTree()
    for (const id of [...expanded]) await loadTree(id)
  } finally {
    sorting.value = false
  }
}
const matchingFolders = computed(() => {
  const query = folderQuery.value.trim().toLowerCase()
  const folders = [...roots.value, ...Object.values(children).flat()]
  return personal.arrange(folders.filter(folder => folder.name.toLowerCase().includes(query)))
})
async function refreshAll() {
  await refresh()
  assetRefreshKey.value++
}
async function refreshGenerated(folders: (string | null)[]) {
  // 生成不会改变目录结构；只刷新素材数量及当前受影响目录的素材页。
  if (folders.includes(currentId.value) || assetPanel.value?.includeDescendants) assetRefreshKey.value++
  await refreshCounts()
}
defineExpose({ startDestination, refreshAll, refreshGenerated, galleryTaskIds: computed(() => assetPanel.value?.galleryTaskIds) })
watch(pending, (value, before) => {
  if (before && !value) assetRefreshKey.value++
})
const colors: { value: FolderColor; label: string }[] = [
  { value: 'slate', label: '岩灰' },
  { value: 'lime', label: '青柠' },
  { value: 'cyan', label: '青色' },
  { value: 'violet', label: '紫罗兰' },
  { value: 'purple', label: '紫色' },
  { value: 'pink', label: '粉色' },
  { value: 'yellow', label: '黄色' },
]
const rules: FormRules = {
  name: [
    { required: true, whitespace: true, message: '请输入目录名称', trigger: 'blur' },
    { max: 200, message: '名称最多200字符', trigger: 'blur' },
  ],
}
</script>
<template>
  <section class="folder-workspace">
    <Teleport to="#project-sidebar-tree" :disabled="!sidebar">
    <aside v-show="visible !== false" class="folder-sidebar" aria-label="项目文件夹">
      <div v-if="sidebar && searchOpen" class="folder-inline-search" @keydown.esc.stop="toggleSearch(false)">
        <ElInput ref="searchInput" v-model="folderQuery" placeholder="查找文件夹……" aria-label="查找文件夹">
          <template #prefix><IconSearch :size="15" /></template>
          <template #suffix>
            <button class="folder-icon-button" aria-label="关闭搜索" @click="toggleSearch(false)"><IconX :size="14" /></button>
          </template>
        </ElInput>
      </div>
      <div v-else-if="sidebar" class="folder-section-title">
        <span>文件夹</span>
        <button ref="searchTrigger" class="folder-icon-button" aria-label="搜索文件夹" title="搜索文件夹" @click="toggleSearch(true)"><IconSearch :size="16" /></button>
        <DropdownMenu :modal="false">
          <DropdownMenuTrigger as-child>
            <button class="folder-icon-button" aria-label="文件夹排序" :title="'文件夹排序 · ' + sortOptions[sort]"><IconSortDescending :size="16" /></button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" :side-offset="7" class="folder-sort-menu">
            <DropdownMenuLabel class="folder-sort-title">排序方式</DropdownMenuLabel>
            <DropdownMenuItem v-for="(label, value) in sortOptions" :key="value" :disabled="sorting" @select="sortFolders(value)">
              {{ label }}<IconCheck v-if="sort === value" class="folder-sort-check" aria-label="已选中" />
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
      <div class="folder-sidebar-scroll">
      <div class="folder-heading" :class="{ active: navigationActive !== false && !currentId && !trash }">
        <button
          class="folder-total-button"
          :class="{ active: navigationActive !== false && !currentId && !trash }"
          :aria-label="`查看所有资产，共 ${assetCounts?.total ?? '未知'} 个`"
          data-studio-hint="查看所有资产"
          @click="navigate([])"
        ><span class="all-assets-icon" aria-hidden="true"><IconSparkles :size="16" /></span><span>所有资产</span><span class="folder-total-count">{{ assetCounts?.total ?? '—' }}</span></button>
      </div>
      <button v-if="canWrite" class="folder-tree-label folder-add" :disabled="pending" @click="startCreate(null)"><span class="folder-add-icon" aria-hidden="true"><IconPlus :size="14" /></span>添加文件夹</button>
      <div v-if="sorting" class="folder-placeholders" role="status" aria-label="正在排序">
        <span v-for="n in 3" :key="n" />
      </div>
      <div v-else-if="folderQuery.trim()" class="folder-matches">
        <button v-for="folder in matchingFolders" :key="folder.id" class="folder-tree-label" @click="navigate([folder]); toggleSearch(false)">
          <FolderIcon :size="21" :open="folder.id === currentId && navigationActive !== false && !trash" :class="'folder-color-' + folder.color" /><span>{{ folder.name }}</span>
          <span class="folder-asset-count">{{ assetCounts?.folders[folder.id] ?? 0 }}</span>
        </button>
        <p v-if="!matchingFolders.length" role="status">未找到文件夹</p>
      </div>
      <ul v-else class="folder-tree">
        <FolderTreeNode
          v-for="folder in orderedRoots"
          :key="folder.id"
          :folder="folder"
          :counts="assetCounts?.folders"
          :path="[]"
          :children="orderedChildren"
          :pinned="personal.pinned.value"
          :expanded="expanded"
          :current-id="navigationActive === false || trash ? null : currentId"
          :can-write="canWrite"
          :pending="pending"
          :tree-next="treeNext"
          @navigate="navigate"
          @toggle="toggle"
          @create="startCreate" @edit="startEdit" @remove="remove"
          @move="startDestination($event, 'move')" @copy="startDestination($event, 'copy')"
          @more="loadTree($event, true)"
          @pin="personal.pin"
          @move-up="usePersonalOrder = true; personal.moveUp($event.parentId ? children[$event.parentId] || [] : roots, $event.id)"
        />
      </ul>
      <p v-if="!sidebar" class="muted">置顶和顺序仅影响本人已加载的同级目录，点击“保存素材视图”保存。</p>
      <p v-if="personal.notice.value" role="status">{{ personal.notice.value }}</p>
      <button v-if="treeNext.root" class="folder-text-button" @click="loadTree(null, true)">
        加载更多目录
      </button>
      </div>
      <button
        v-if="canWrite || projectActions?.includes('asset:remove') || projectActions?.includes('element:remove')"
        class="folder-tree-label folder-root folder-trash-entry sidebar-utility"
        :class="{ active: navigationActive !== false && trash }"
        @click="showTrash"
      >
        <span class="project-nav-icon"><IconTrash :size="17" aria-hidden="true" /></span><span>回收站</span>
      </button>
    </aside>
    </Teleport>
    <div class="folder-content">
      <header v-if="!sidebar && !trash" class="folder-toolbar">
        <nav class="folder-breadcrumb" aria-label="目录路径">
          <button @click="navigate([])">全部</button>
          <template v-if="!trash"
            ><span v-for="(crumb, index) in crumbs" :key="crumb.id">
              /
              <button @click="navigate(crumbs.slice(0, index + 1))">{{ crumb.name }}</button></span
            ></template
          >
          <span v-else> / 回收站</span>
        </nav>
        <Button variant="ghost" :disabled="loading || pending" @click="refreshAll">刷新</Button>
        <Button
          v-if="canWrite && !trash"
          variant="outline"
          :disabled="pending"
          @click="startCreate(currentId)"
        >
          <IconPlus :size="16" />新建目录</Button
        >
      </header>
      <details v-if="!trash && !sidebar" class="folder-filter-details"><summary>查找与排序文件夹</summary><div class="folder-filters">
        <ElInput
          v-model="search"
          placeholder="搜索项目内目录"
          clearable
          aria-label="搜索目录"
          @input="filter"
        />
        <ElSelect v-model="sort" aria-label="目录排序" @change="filter">
          <ElOption label="名称 A–Z" value="nameAsc" /><ElOption
            label="名称 Z–A"
            value="nameDesc"
          />
          <ElOption label="最早创建" value="createdAsc" /><ElOption
            label="最新创建"
            value="createdDesc"
          />
          <ElOption label="最近修改" value="updatedDesc" />
        </ElSelect>
      </div>
      </details>
      <ProjectTrash v-if="trash" v-model:layout="galleryLayout" v-model:card-size="gallerySize" :project-id="projectId" :actions="projectActions || []" :visible="active && visible !== false && navigationActive !== false" :refresh-related="refreshAll" />
      <span v-if="loading && !trash" class="folder-loading-status" role="status">正在加载目录…</span>
      <template v-if="!trash && !sidebar">
        <div v-for="folder in rows" :key="folder.id" class="folder-list-row">
          <IconFolder :size="25" :class="'folder-color-' + folder.color" />
          <button
            class="folder-row-title"
            @click="navigate(search ? [folder] : [...crumbs, folder])"
          >
            <strong>{{ folder.name }}</strong
            ><small>{{ folder.description || '文件夹' }}</small>
          </button>
          <div v-if="canWrite" class="folder-actions">
            <button v-if="folder.canManage" :disabled="pending" @click="startEdit(folder)">编辑</button>
            <button v-if="folder.canManage" :disabled="pending" @click="startDestination(folder, 'move')">移动</button>
            <button :disabled="pending" @click="startDestination(folder, 'copy')">复制</button>
            <button v-if="folder.canManage" :disabled="pending" @click="remove(folder)">删除</button>
          </div>
        </div>
        <div v-if="!rows.length && search" class="folder-empty">
          <IconFolder :size="42" />
          <h3>{{ search ? '没有匹配的目录' : '这里还没有子目录' }}</h3>
        </div>
      </template>
      <ElPagination
        v-if="total > 30 && !sidebar && !trash"
        :current-page="page"
        :page-size="30"
        :total="total"
        layout="prev, pager, next"
        @current-change="changePage"
      />
      <ProjectAssets ref="assetPanel" :generations="generations" @use-elements="(items, done) => emit('useElements', items, done)" @empty-change="emit('emptyChange', $event)"
        v-model:layout="galleryLayout" v-model:card-size="gallerySize"
        :compact="sidebar"
        :project-actions="projectActions"
        v-show="!trash"
        :visible="active && !trash"
        :project-id="projectId"
        :folder-id="currentId"
        :can-upload="canUpload && !trash"
        :can-download="canDownload"
        :can-generate="canGenerate" :use-asset="useAsset"
        :can-move="canWrite && !trash"
        :refresh-key="assetRefreshKey"
        :folder-settings="personal.settings.value"
        @contents-changed="refresh"
        @selection-change="emit('selectionChange', $event)"
        @restore-folders="personal.restore"
        @create="emit('create')"
      >
        <template v-if="sidebar" #breadcrumb>
        <nav class="folder-breadcrumb" aria-label="目录路径">
          <button @click="navigate([])">全部</button>
          <template v-if="!trash"
            ><span v-for="(crumb, index) in crumbs" :key="crumb.id">
              /
              <button @click="navigate(crumbs.slice(0, index + 1))">{{ crumb.name }}</button></span
            ></template
          >
          <span v-else> / 回收站</span>
        </nav>
        </template>
      </ProjectAssets>
    </div>
    <ElDialog
      append-to-body
      :model-value="active && dialog"
      :before-close="closeEditor"
      :title="editing ? '编辑文件夹' : createInDestination ? '新建目标文件夹' : '新建文件夹'"
      width="460px"
      :close-on-click-modal="!pending"
      :close-on-press-escape="!pending"
      :show-close="!pending"
    >
      <template #header="{ titleId, titleClass }">
        <DialogHeading :title-id="titleId" :title-class="titleClass" :title="editing ? '编辑文件夹' : createInDestination ? '新建目标文件夹' : '新建文件夹'" />
      </template>
      <ElForm
        ref="form"
        :model="fields"
        :rules="rules"
        label-position="top"
        :disabled="pending || !canWrite"
      >
        <ElFormItem label="名称" prop="name"
          ><ElInput v-model="fields.name" maxlength="200"
        /></ElFormItem>
        <ElFormItem label="描述"
          ><ElInput v-model="fields.description" type="textarea" :rows="3"
        /></ElFormItem>
        <ElFormItem label="颜色"
          ><div class="folder-colors">
            <button
              v-for="color in colors"
              :key="color.value"
              type="button"
              :disabled="pending || !canWrite"
              :class="['folder-color-' + color.value, { selected: fields.color === color.value }]"
              :aria-label="color.label"
              :aria-pressed="fields.color === color.value"
              @click="fields.color = color.value"
            >
              <IconFolder :size="26" />
            </button></div
        ></ElFormItem>
      </ElForm>
      <p v-if="transferUncertain" role="status">目录移动或复制结果尚未确认，请重试原请求；确认前暂不能更换目标或关闭。</p>
      <p v-if="saveUncertain" role="status">目录保存结果尚未确认，请重试原请求，确认前暂不能修改或关闭。</p>
      <p v-if="dialogError" class="project-error" role="alert">{{ dialogError }}</p>
      <template #footer
        ><Button variant="ghost" :disabled="pending" @click="closeEditor">取消</Button>
        <Button :disabled="writing || !canWrite || (!saveUncertain && !fields.name.trim())" @click="save">{{
          writing ? '保存中…' : saveUncertain ? '重试确认原请求' : '保存'
        }}</Button></template
      >
    </ElDialog>
    <ElDialog
      append-to-body
      :model-value="active && destinationOpen" @update:model-value="active && (destinationOpen = $event)"
      class="folder-destination-dialog"
      top="5vh"
      :title="destinationMode === 'move' ? '移动到' : '复制到'"
      width="min(500px,94vw)"
      :close-on-click-modal="!pending"
      :close-on-press-escape="!pending"
      :show-close="!pending"
    >
      <template #header="{ titleId, titleClass }">
        <DialogHeading :title-id="titleId" :title-class="titleClass" :title="destinationMode === 'move' ? '移动到' : '复制到'" />
      </template>
      <AssetProjectTarget v-if="active && destinationOpen" :source="projectId" :target="destinationProject"
        :operation="destinationMode" :kind="destinationSource?.folderKind" :disabled="pending || transferUncertain || dialog"
        :allow-transfer="canCross" @choose="chooseDestinationProject" @browsing="browsing = $event" />
      <p v-if="treeChecking" class="muted" role="status">正在检查文件夹及内部内容的权限…</p>
      <p v-else-if="treeError" role="alert" class="project-error">{{ treeError }}</p>
      <p v-else-if="treeAllowed && !sameProject && reuseNotice" role="status" class="muted">{{ reuseNotice }}</p>
      <p v-if="!sameProject && destinationMode === 'move'" class="muted">移动成功后，原文件夹及内部内容将移入来源项目回收站。</p>
      <FolderDestinationTree v-if="active && destinationOpen" :key="destinationProject.id" :project-id="destinationProject.id" :kind="destinationSource?.folderKind || 'media'" :path="destinationCrumbs" :operation="destinationMode" :exclude-id="destinationSource?.id" :disabled="pending" @select="chooseDestination" @busy="destinationTreeBusy = $event" />
      <Button v-if="canWrite" variant="ghost" class="destination-create-link" :disabled="pending || browsing || destinationLoading || destinationTreeBusy" @click="startDestinationCreate">＋ 新建文件夹</Button>
      <p v-if="sameProject && destinationMode === 'move' && (destinationCrumbs.at(-1)?.id ?? null) === destinationSource?.parentId" class="muted">此文件夹已在所选位置。</p>
      <p v-if="transferUncertain" role="status">目录移动或复制结果尚未确认，请重试原请求；确认前暂不能更换目标或关闭。</p>
      <p v-if="saveUncertain" role="status">目录保存结果尚未确认，请重试原请求，确认前暂不能修改或关闭。</p>
      <p v-if="dialogError" class="project-error" role="alert">{{ dialogError }}</p>
      <template #footer
        ><Button variant="ghost" :disabled="pending" @click="destinationOpen = false">取消</Button>
        <Button :disabled="!canSubmitTransfer" @click="transfer">{{
          writing ? '处理中…' : transferUncertain ? '重试确认原请求' : destinationMode === 'move' ? '移动到此处' : '复制到此处'
        }}</Button></template
      >
    </ElDialog>
  </section>
</template>



<style scoped>
.folder-section-title { display:flex; align-items:center; padding:0 6px; min-height:36px; margin:0 0 4px; color:var(--muted-foreground); font-size:12px; }
.folder-section-title span { margin-right:auto; }
.folder-section-title button { width:26px; height:26px; border-radius:7px; color:inherit; cursor:pointer; }
.folder-section-title button:is(:hover,:focus-visible,[data-state=open]), .folder-matches button:hover { background:var(--surface-hover); color:var(--foreground); }
.folder-inline-search { height:36px; margin-bottom:4px; }
.folder-inline-search :deep(.el-input__wrapper) { height:36px; border-radius:12px; background:var(--surface-raised); padding:0 8px 0 12px; }
.folder-inline-search button { color:var(--muted-foreground); cursor:pointer; }
:global(.folder-sort-menu.studio-action-menu) { width:182px; min-width:0; padding:8px; border-radius:14px; }
:global(.folder-sort-menu .folder-sort-title) { padding:8px; color:var(--muted-foreground); font-size:12px; font-weight:400; }
:global(.folder-sort-menu.studio-action-menu [role=menuitem]) { min-height:36px; margin:2px 0; padding:0 8px; border-radius:9px; font-size:13px; }
.folder-sort-check { margin-left:auto; color:var(--foreground); }
:global(.dark .folder-sort-menu .folder-sort-check) { color:#d6f500; }
.folder-placeholders span { display:flex; align-items:center; gap:8px; height:38px; padding-left:22px; }
.folder-placeholders span::before,.folder-placeholders span::after { content:''; background:var(--surface-raised); border-radius:8px; width:24px; height:24px; }
.folder-placeholders span::after { width:60%; height:14px; border-radius:4px; }
.folder-matches button { width:100%; border-radius:12px; padding:7px 8px 7px 24px; cursor:pointer; }
.folder-matches p { color:var(--muted-foreground); padding:8px; }
.folder-heading { margin:0 0 2px; padding:4px 8px 4px 6px; gap:6px; border-radius:12px; font-size:13px; font-weight:600; transition:background-color .15s; }
.folder-heading:hover,.folder-heading:focus-within,.folder-heading.active { background:var(--surface-hover); }
.all-assets-icon, .folder-add-icon { display:grid; place-items:center; flex-shrink:0; width:24px; height:24px; border-radius:8px; color:var(--foreground); border:1px solid color-mix(in srgb, var(--foreground) 22%, transparent); background:linear-gradient(145deg, color-mix(in srgb, var(--foreground) 20%, var(--surface-raised)), var(--surface-raised)); box-shadow:inset 0 1px 3px color-mix(in srgb, var(--foreground) 14%, transparent); }

.folder-add { width:100%; justify-content:flex-start; padding:6px 0 6px 22px; margin-bottom:2px; }
.folder-add:not(:disabled):hover { color:var(--foreground); }
.folder-total-button { display:flex; align-items:center; gap:8px; flex:1; min-width:0; padding:2px 0; border:0; border-radius:6px; background:transparent; color:var(--foreground); font:inherit; font-variant-numeric:tabular-nums; cursor:pointer; }
.folder-total-count { font-size:12px; font-weight:400; margin-left:auto; padding:0 4px; color:var(--muted-foreground); }
.folder-total-button:hover,.folder-total-button.active { background:transparent; color:var(--foreground); }
.folder-total-button:focus-visible { outline:2px solid var(--ring); outline-offset:2px; }
</style>
