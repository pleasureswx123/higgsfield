<script setup lang="ts">
import LoadingState from '@/components/shared/LoadingState.vue'
import { useTimeoutFn } from '@vueuse/core'
import { Switch } from '@/components/ui/switch'
import { Slider } from '@/components/ui/slider'
import { Separator } from '@/components/ui/separator'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import StudioPopover from '@/components/ui/StudioPopover.vue'
import StudioPagination from '@/components/ui/StudioPagination.vue'
import { ref, watch, computed, useId, nextTick } from 'vue'
import ElementDetailDialog from './ElementDetailDialog.vue'
import { useRoute, useRouter } from 'vue-router'
import { useElementCommands } from '@/composables/useElementCommands'
import { ElSelect, ElOption, ElInput } from 'element-plus'
import { IconX, IconRefresh, IconAdjustmentsHorizontal, IconPlus, IconSearch, IconFilter, IconLayoutGrid, IconTable, IconLayoutColumns, IconUpload } from '@tabler/icons-vue'
import DirectoryMoveDialog from './DirectoryMoveDialog.vue'
import ElementBatchCopyDialog from './ElementBatchCopyDialog.vue'
import type { ElementDetail, ElementRecord } from '@/api/elements'
import { useElementDownload } from '@/composables/useElementDownload'
import { useContentSelection } from '@/composables/useContentSelection'
import ElementViewCollection from './ElementViewCollection.vue'
import ElementViewPreference from './ElementViewPreference.vue'
import type { ElementViewSettings } from '@/api/viewPreferences'
import Button from '@/components/ui/Button.vue'
import ElementEditor from './ElementEditor.vue'
import ElementImportDialog from './ElementImportDialog.vue'
import PropertyDefinitionsDialog from './PropertyDefinitionsDialog.vue'
import { useElementLibrary } from '@/composables/useElementLibrary'
import { useElements } from '@/composables/useElements'
import LoadFailure from '@/components/shared/LoadFailure.vue'
import { useBatchFeedback, useRefreshFeedback } from '@/composables/useStudioFeedback'
import { studioMessage } from '@/utils/studioMessage'
import { useElementBatchDelete } from '@/composables/useElementBatchDelete'
import '@/styles/elements.css'
const props = defineProps<{
  projectId: string
  visible?: boolean
  actions: string[]
  using?: boolean
  useError?: string
}>()
const emit = defineEmits<{ transferFolder: [folder: import('@/api/folders').Folder, mode: 'copy' | 'move']; use: [elements: ElementRecord[], completed?: () => void] }>()
const mover = ref<InstanceType<typeof DirectoryMoveDialog>>()
const copier = ref<InstanceType<typeof ElementBatchCopyDialog>>()
const propertiesOpen = ref(false)
const importOpen = ref(false)
const layout = ref<'grid' | 'board' | 'table'>('table')
const cardSize = ref(4),
  splitByDate = ref(false)
const route = useRoute()
const router = useRouter()
const detailTarget = ref<{ row: Pick<ElementRecord, 'id' | 'projectId' | 'performerName' | 'projectName'>; version?: string }>()
async function viewSource(id: string) {
  if (route.query.asset || route.query.assetVersion || !detailTarget.value) return
  await router.push({ query: { ...route.query, asset: id, previewFrom: 'elements', folderView: undefined } })
}
function previewAsset(version: string | undefined, row: ElementRecord) {
  if (!batchBusy.value) detailTarget.value = { row, version }
}
watch(() => props.visible, visible => { if (!visible) detailTarget.value = undefined })
const {
  rows,
  total,
  page,
  search,
  category,
  group,
  folderId,
  workStatus,
  trash,
  loading,
  error,
  pending,
  editorOpen,
  editingId,
  refresh,
  reconcilePage, pinned, togglePin, duplicate,
  filter,
  open,
} = useElements(props.projectId, () => props.visible !== false)
watch(() => [route.query.elementDetail, props.visible, rows.value], () => {
  const id = route.query.elementDetail
  if (props.visible === false || typeof id !== 'string' || route.params.id !== props.projectId) return
  const row = rows.value.find(item => item.id === id)
  if (/^[1-9]\d*$/.test(id)) detailTarget.value = { row: row ?? { id, projectId: props.projectId } }
  void router.replace({ query: { ...route.query, elementDetail: undefined } })
}, { immediate: true })
const readOnlyEditor = ref(false)
function showElement(id: string | null, readOnly = false) {
  if (batchBusy.value) return
  readOnlyEditor.value = readOnly
  open(id)
}
const categoryPanelId = useId()
const toolbarMenu = ref('')
const searchExpanded = ref(false)
const searchInput = ref<InstanceType<typeof ElInput>>()
const statusInputId = useId()
const folderInputId = useId()
const dateSwitchId = useId()
const searchDraft = ref('')
const { start: scheduleSearch, stop: stopSearch } = useTimeoutFn(applySearch, 350, { immediate: false })
function openToolbar(name: string, open: boolean) { toolbarMenu.value = open ? name : '' }
async function openSearch() {
  toolbarMenu.value = ''
  searchDraft.value = search.value
  searchExpanded.value = true
  await nextTick()
  searchInput.value?.focus()
}
function applySearch() {
  stopSearch()
  const next = searchDraft.value.trim()
  if (search.value !== next) { search.value = next; filter() }
}
function blurSearch() {
  applySearch()
  if (!searchDraft.value.trim()) searchExpanded.value = false
}
function closeSearch() {
  stopSearch()
  searchDraft.value = ''
  applySearch()
  searchExpanded.value = false
}
watch(() => props.visible, value => { if (value === false) toolbarMenu.value = '' })
const library = useElementLibrary(props.projectId, rows, () => props.visible !== false && !trash.value, () => ({ q: search.value, category: category.value || undefined, statusGroup: group.value || undefined, workStatus: workStatus.value || undefined, folderId: folderId.value || undefined }))
const selection = useContentSelection(
  () => rows.value,
  () => pending.value || loading.value || batchBusy.value,
)
const batchDelete = useElementBatchDelete(
  () => rows.value,
  () =>
    props.visible !== false &&
    !trash.value &&
    props.actions.includes('element:remove') &&
    !pending.value &&
    !loading.value &&
    !editorOpen.value &&
    !mover.value?.locked &&
    !copier.value?.locked &&
    !downloader.pending.value,
  refresh,
  selection.selected,
)
const downloader = useElementDownload(
  () =>
    props.visible !== false &&
    props.actions.includes('asset:download') &&
    !trash.value &&
    !pending.value &&
    !loading.value &&
    !editorOpen.value &&
    !batchDelete.pending.value &&
    !copier.value?.locked &&
    !mover.value?.locked,
  (ids) => {
    selection.selected.value = selection.selected.value.filter((id) => !ids.includes(id))
  },
)
const singleDeleteSelection = ref<string[]>([])
const singleDelete = useElementBatchDelete(
  () => rows.value,
  () => props.visible !== false && !trash.value && props.actions.includes('element:remove') && !pending.value && !loading.value && !editorOpen.value && !batchDelete.pending.value && !mover.value?.locked && !copier.value?.locked && !downloader.pending.value,
  reconcilePage,
  singleDeleteSelection,
  true,
  undo => {
    const removed = rows.value.find(item => item.id === singleDeleteSelection.value[0])
    if (removed) {
      library.updateRow(removed, true)
      total.value = Math.max(0, total.value - 1)
    }
    studioMessage.success('元素已移入回收站', { label: '撤销', run: async () => {
      await undo()
      studioMessage.success('元素已恢复')
    } })
  },
)
useRefreshFeedback(error, () => rows.value.length > 0)
watch(singleDelete.message, value => {
  if (value && singleDelete.hasFailures.value) studioMessage.warning(value)
})
useBatchFeedback(batchDelete)
watch(library.error, value => {
  if (value && value !== error.value && props.visible !== false) studioMessage.error(value)
})
watch(downloader.message, value => { if (value) studioMessage.info(value) })
const selectedFolder = computed(() => library.folders.value.find(folder => folder.id === folderId.value))
function transferFolder(mode: 'copy' | 'move') {
  const folder = selectedFolder.value
  if (!folder || !props.actions.includes('folder:write') || (mode === 'move' && !folder.canManage)) return
  toolbarMenu.value = ''
  emit('transferFolder', folder, mode)
}
defineExpose({ refreshFolders(movedAway: boolean) {
  if (movedAway) folderId.value = ''
  void library.loadFolders()
  void refresh()
} })
function removeElement(row: ElementRecord) {
  if (batchBusy.value || !row.allowedActions?.includes('element:remove')) return
  singleDeleteSelection.value = [row.id]
  void singleDelete.execute()
}
const batchBusy = computed(
  () =>
    batchDelete.pending.value || singleDelete.pending.value ||
    Boolean(mover.value?.locked) ||
    Boolean(copier.value?.locked) ||
    downloader.pending.value,
)
const commands = useElementCommands({
  rows: () => library.displayRows.value,
  selection,
  enabled: () => props.visible !== false && !trash.value && !loading.value && !pending.value &&
    !batchBusy.value && !props.using && !editorOpen.value && !detailTarget.value && !toolbarMenu.value,
  permissions: () => props.actions,
  pinned,
  togglePin(id) {
    try { togglePin(id) } catch (cause) { studioMessage.error(cause instanceof Error ? cause.message : '无法保存固定顺序') }
  },
  async duplicate(row) {
    try {
      const result = await duplicate(row)
      if (result) studioMessage.success('已创建副本 @' + result.alias)
    } catch (cause) { studioMessage.error(cause instanceof Error ? cause.message : '创建副本失败') }
  },
  view: row => previewAsset(undefined, row),
  edit: row => showElement(row.id),
  use: items => emit('use', items),
  download: items => void downloader.download(items),
  copy: items => copier.value?.open(items),
  move: items => {
    const cross = ['element:copy', 'element:remove'].every(code =>
      props.actions.includes(code) && items.every(row => row.allowedActions?.includes(code)))
    if (cross) void copier.value?.open(items, true)
    else mover.value?.openMany(items)
  },
  remove: removeElement,
  removeSelected: () => void batchDelete.execute(),
})
function copied(ids: string[]) {
  selection.selected.value = selection.selected.value.filter((id) => !ids.includes(id))
  void reconcilePage()
}
function moved(ids: string[], summary: string) {
  void library.loadFolders()
  selection.selected.value = selection.selected.value.filter((id) => !ids.includes(id))
  studioMessage.info(summary)
  void refresh()
}
const viewSettings = computed<ElementViewSettings>(() => ({
  layout: layout.value,
  cardSize: cardSize.value,
  splitByDate: splitByDate.value,
  category: category.value || null,
  workStatus: workStatus.value || null,
  statusGroup: group.value || null,
}))
function restoreView(value: ElementViewSettings) {
  layout.value = value.layout
  category.value = value.category || ''
  workStatus.value = value.workStatus || ''
  cardSize.value = value.cardSize
  splitByDate.value = value.splitByDate
  group.value = value.statusGroup || ''
  filter()
}
const categoryNames = { character: '角色', scene: '场景', prop: '道具', other: '其他' }
watch(
  () => [route.params.id, route.query.element],
  () => {
    const id = route.query.element
    if (
      route.params.id === props.projectId &&
      typeof id === 'string' &&
      /^[1-9]\d*$/.test(id) &&
      !editorOpen.value &&
      !batchBusy.value
    )
      open(id)
  },
  { immediate: true },
)
function applyEditedRow(updated: ElementRecord) {
  if (!rows.value.some(row => row.id === updated.id)) return false
  const term = search.value.trim().toLowerCase()
  const remove = Boolean(
    (term && ![updated.name, updated.alias].some(value => value.toLowerCase().includes(term))) ||
    (category.value && category.value !== updated.category) ||
    (workStatus.value && workStatus.value !== updated.workStatus) ||
    (group.value === 'active' && updated.workStatus !== 'approved') ||
    (group.value === 'drafts' && !['none', 'working', 'review'].includes(updated.workStatus)),
  )
  library.updateRow(updated, remove)
  if (remove) {
    total.value = Math.max(0, total.value - 1)
    selection.selected.value = selection.selected.value.filter(id => id !== updated.id)
  }
  return remove
}
function needsPageFill() {
  return page.value > 1 || total.value > rows.value.length
}
function updateCategoryRow(updated: ElementRecord) {
  if (applyEditedRow(updated) && needsPageFill()) void reconcilePage()
}
function saved(detail?: ElementDetail) {
  if (detail) studioMessage.success(editingId.value ? '元素已保存' : '元素已创建')
  editorOpen.value = false
  if (!detail || !editingId.value) {
    void refresh()
    return
  }
  const { element, currentRevision, primaryAssetPortrait } = detail
  const onPage = rows.value.some(row => row.id === element.id)
  const removed = applyEditedRow({ ...element, mediaType: currentRevision.mediaType, media: currentRevision.media, description: currentRevision.description,
    label: currentRevision.label, revisionNo: currentRevision.revisionNo })
  let refill = !onPage || (removed && needsPageFill())
  for (const patch of primaryAssetPortrait?.linkedElements ?? []) {
    const row = rows.value.find(item => item.id === patch.id)
    if (row) {
      if (applyEditedRow({ ...row, ...patch }) && needsPageFill()) refill = true
    } else if (category.value && patch.category === category.value && patch.previousCategory !== patch.category) {
      refill = true
    }
  }
  if (refill) void reconcilePage()
}
</script>
<template>
  <section class="element-workspace element-library">
    <header class="element-library-heading" :inert="batchBusy">
      <strong>{{ trash ? '元素回收站' : '全部元素' }}</strong>
      <div class="element-library-actions">
        <Button v-if="!trash && actions.includes('element:import')" variant="outline" @click="importOpen = true"><IconUpload :size="16" />导入</Button>
        <Button v-if="!trash" variant="outline" :disabled="library.exporting.value" @click="library.exportCsv">{{ library.exporting.value ? '导出中…' : '导出 CSV' }}</Button>
        <Button v-if="!trash && actions.includes('element:create')" @click="showElement(null)"><IconPlus :size="17" />新建元素</Button>
        <Button v-if="trash" variant="ghost" @click="trash = false">返回元素</Button>
      </div>
    </header>
    <div v-if="!trash" class="element-library-navigation" :inert="batchBusy">
      <Tabs :model-value="category || 'all'" @update:model-value="value => { category = value === 'all' ? '' : value as typeof category; filter() }">
        <TabsList class="element-category-tabs studio-tabs studio-pill-tabs" aria-label="元素分类">
          <TabsTrigger :aria-controls="categoryPanelId" value="all">全部</TabsTrigger>
          <TabsTrigger :aria-controls="categoryPanelId" v-for="(label, value) in categoryNames" :key="value" :value="value">{{ label }}</TabsTrigger>
        </TabsList>
      </Tabs>
      <div class="element-library-actions">
        <div class="element-inline-search" :class="{ 'is-expanded': searchExpanded }">
          <ElInput v-if="searchExpanded" ref="searchInput" v-model="searchDraft" placeholder="搜索名称或别名" aria-label="搜索名称或别名" clearable maxlength="200" @input="scheduleSearch()" @clear="applySearch" @keydown.enter.prevent="applySearch" @keydown.esc.stop="closeSearch" @blur="blurSearch">
            <template #prefix><IconSearch :size="16" /></template>
          </ElInput>
          <Button v-else variant="outline" class="element-toolbar-button" @click="openSearch"><IconSearch :size="16" />搜索</Button>
        </div>
        <StudioPopover :disabled="visible === false" :visible="toolbarMenu === 'filter'" placement="bottom-end" :width="300" popper-class="element-toolbar-popover" @update:visible="openToolbar('filter', $event)">
          <template #reference><Button variant="outline" class="element-toolbar-button" :class="{ 'has-value': workStatus }"><IconFilter :size="16" />筛选<span v-if="workStatus || folderId" class="toolbar-value-dot" aria-label="已设置筛选条件"></span></Button></template>
          <div class="element-library-options"><label :for="statusInputId">制作状态</label><ElSelect :id="statusInputId" v-model="workStatus" aria-label="制作状态" placeholder="全部状态" :teleported="false" @change="filter"><ElOption label="全部状态" value="" /><ElOption label="未开始" value="none" /><ElOption label="制作中" value="working" /><ElOption label="待审核" value="review" /><ElOption label="已通过" value="approved" /><ElOption label="已驳回" value="rejected" /></ElSelect>
            <template v-if="library.folders.value.length || folderId">
              <label :for="folderInputId">元素目录</label>
              <ElSelect :id="folderInputId" v-model="folderId" aria-label="元素目录" :teleported="false" @change="filter">
                <ElOption value="" label="全部目录" />
                <ElOption v-for="item in library.folders.value" :key="item.id" :value="item.id"
                  :label="item.name" :style="{ paddingLeft: (12 + item.depth * 16) + 'px' }" />
              </ElSelect>
              <div v-if="selectedFolder && actions.includes('folder:write')" class="flex gap-2">
                <Button variant="outline" @click="transferFolder('copy')">复制文件夹到…</Button>
                <Button v-if="selectedFolder.canManage" variant="outline" @click="transferFolder('move')">移动文件夹到…</Button>
              </div>
            </template>
            <Button variant="outline" class="element-reset-filter" :disabled="!workStatus && !folderId" @click="workStatus = ''; folderId = ''; filter()">重置筛选</Button></div>
        </StudioPopover>
        <StudioPopover :disabled="visible === false" :visible="toolbarMenu === 'view'" placement="bottom-end" :width="300" popper-class="element-toolbar-popover" @update:visible="openToolbar('view', $event)">
          <template #reference><Button variant="outline" class="element-toolbar-button"><IconLayoutGrid :size="16" />视图</Button></template>
          <div class="element-library-options">
            <span class="toolbar-field-label">显示方式</span>
            <div class="element-layout-choices" role="group" aria-label="元素布局">
              <button type="button" :aria-pressed="layout === 'table'" @click="layout = 'table'"><IconTable :size="18" />表格</button>
              <button type="button" :aria-pressed="layout === 'grid'" @click="layout = 'grid'"><IconLayoutGrid :size="18" />网格</button>
              <button type="button" :aria-pressed="layout === 'board'" @click="layout = 'board'"><IconLayoutColumns :size="18" />看板</button>
            </div>
            <div class="element-view-switch"><label :for="dateSwitchId">按日期分组</label><Switch :id="dateSwitchId" v-model="splitByDate" /></div>
            <div v-if="layout !== 'table'" class="element-card-size"><div><span>卡片尺寸</span><span>{{ cardSize }} / 8</span></div><Slider :model-value="[cardSize]" :min="1" :max="8" :step="1" aria-label="卡片尺寸" @update:model-value="value => { if (value?.[0] !== undefined) cardSize = value[0] }" /></div>
            <Separator />
            <ElementViewPreference compact :project-id="projectId" :settings="viewSettings" @restore="restoreView" />
            <div class="element-view-menu">
              <Button variant="ghost" @click="refresh"><IconRefresh :size="16" /><span>刷新列表</span></Button>
              <Button v-if="actions.includes('element:configure')" variant="ghost" @click="toolbarMenu = ''; propertiesOpen = true"><IconAdjustmentsHorizontal :size="16" /><span>属性配置</span></Button>

            </div>
          </div>
        </StudioPopover>
      </div>
    </div>
    <LoadFailure v-if="error && !rows.length" title="元素加载失败" :message="error" @retry="refresh" />
    <LoadingState v-else-if="loading && !library.displayRows.value.length">正在加载元素…</LoadingState>
    <p v-else-if="loading" class="element-list-loading" role="status">正在加载元素…</p>
    <div v-if="(!loading && !error) || rows.length" class="element-library-results">
      <Transition name="element-dock">
        <div v-if="visible !== false && (selection.selected.value.length || downloader.pending.value)"
          class="element-command-dock" role="group" aria-label="元素批量操作">
          <strong aria-live="polite">已选 {{ selection.selected.value.length }} 项</strong>
          <template v-if="downloader.pending.value">
            <span role="status">正在下载 {{ downloader.currentName.value }}</span>
            <Button variant="ghost" @click="downloader.stop">停止下载</Button>
          </template>
          <template v-else>
            <Button variant="ghost" :disabled="batchBusy || using || loading || selection.allSelected.value"
              aria-label="全选当前页" @click="selection.selectAll(true)">全选</Button>
            <Button v-for="action in commands" :key="action.label" variant="ghost"
              :class="{ 'text-destructive': action.danger }" :aria-label="action.label"
              :data-studio-hint="action.label" :disabled="batchBusy || using || loading || action.disabled" @click="action.run">
              <component :is="action.icon" :size="17" /><span>{{ action.label }}</span>
            </Button>
            <Button variant="ghost" :disabled="batchBusy || using" aria-label="取消选择" data-studio-hint="取消选择"
              @click="selection.selectAll(false)"><IconX :size="17" /></Button>
          </template>
        </div>
      </Transition>
      <div class="element-library-body" :aria-busy="loading" :inert="loading"><div :id="categoryPanelId" class="element-library-content" role="tabpanel" aria-label="元素分类结果"><ElementViewCollection
        @saved="updateCategoryRow"
        :can-edit="actions.includes('element:edit')"
        :can-review="actions.includes('content:review')"
        selectable
        :selected="selection.selected.value"
        :selection-disabled="batchBusy || using || pending"
        @select="selection.toggle"
        @preview="previewAsset"
        :rows="library.displayRows.value"
        :layout="layout"
        :card-size="cardSize"
        :split-by-date="splitByDate"
        @open="showElement($event.id)"
        @view="previewAsset(undefined, $event)"
        @remove="removeElement"
        :can-remove="actions.includes('element:remove') && !trash"
      /></div>
      </div>
    </div>
    <ElementBatchCopyDialog :actions="actions"
      :visible="visible !== false"
      ref="copier"
      :allowed="
        actions.includes('element:copy') &&
        !trash &&
        !batchDelete.pending.value &&
        !editorOpen &&
        !pending &&
        !using &&
        !mover?.locked
      "
      :can-create-folder="actions.includes('folder:write')"
      @local="mover?.openMany($event)"
      @changed="copied"
    />
    <DirectoryMoveDialog
      :visible="visible !== false"
      ref="mover"
      :project-id="projectId"
      kind="element"
      :can-create-folder="actions.includes('folder:write')"
      :allowed="
        actions.includes('folder:write') && actions.includes('element:edit') &&
        !trash &&
        !batchDelete.pending.value &&
        !editorOpen &&
        !pending
      "
      @changed="moved"
    />
    <StudioPagination
      v-if="total > 30"
      v-model:current-page="page"
      :disabled="pending || batchBusy"
      :page-size="30"
      :total="total"
      layout="prev, pager, next"
    />
    <ElementDetailDialog v-if="detailTarget" :row="detailTarget.row" :initial-version="detailTarget.version"
      @source="viewSource" :actions="actions" :using="using" :use-error="useError" @close="detailTarget = undefined"
      @edit="id => { detailTarget = undefined; showElement(id) }"
      @use="item => emit('use', [item], () => { detailTarget = undefined })" />
    <ElementEditor
      :visible="visible !== false"
      v-if="editorOpen"
      :project-id="projectId"
      :element-id="editingId"
      :read-only="readOnlyEditor"
      :using="using"
      :use-error="useError"
      @use="
        (item) =>
          emit('use', [item], () => {
            editorOpen = false
          })
      "
      :actions="actions"
      @close="editorOpen = false"
      @saved="saved"
    />
    <ElementImportDialog
      :visible="visible !== false"
      v-if="importOpen"
      :project-id="projectId"
      :can-import="actions.includes('element:import')"
      :can-upload="actions.includes('asset:upload')"
      :can-create="actions.includes('element:create')"
      @close="importOpen = false"
      @changed="refresh"
    />
    <PropertyDefinitionsDialog
      :visible="visible !== false"
      v-if="propertiesOpen"
      :project-id="projectId"
      @close="propertiesOpen = false"
    />
  </section>
</template>

