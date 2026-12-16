<script setup lang="ts">
import EmptyState from '@/components/shared/EmptyState.vue'
import ElementDescriptionCell from './ElementDescriptionCell.vue'
import ElementAliasCell from './ElementAliasCell.vue'
import ElementCategoryCell from './ElementCategoryCell.vue'
import ElementMediaThumbnail from './ElementMediaThumbnail.vue'
import { elementMenuKey } from '@/composables/useElementCommands'
import { computed, inject } from 'vue'
import { IconPin, IconPhoto, IconDotsVertical, IconEye, IconPencil, IconTrash } from '@tabler/icons-vue'
import { DropdownMenuSeparator, DropdownMenuLabel, DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem } from '@/components/ui/dropdown-menu'
import { ElCheckbox } from 'element-plus'
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '@/components/ui/table'
import { Checkbox } from '@/components/ui/checkbox'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import type { ElementRecord } from '@/api/elements'
const props = defineProps<{
  canRemove?: boolean; canReview?: boolean; canEdit?: boolean
  rows: ElementRecord[]
  layout: 'grid' | 'board' | 'table'
  showProject?: boolean
  selectable?: boolean
  selected?: string[]
  selectionDisabled?: boolean
}>()
const emit = defineEmits<{ view: [element: ElementRecord]; remove: [element: ElementRecord]; open: [element: ElementRecord]; select: [id: string, checked: boolean]; preview: [versionId: string, element: ElementRecord]; saved: [row: ElementRecord] }>()
const names = computed(() => props.rows.map(row => row.name))
const menu = inject(elementMenuKey, null)
function setMenu(id: string, open: boolean, event?: MouseEvent) {
  if (!menu || (!open && menu.active.value !== id)) return
  if (open && props.selectionDisabled) return
  if (open && menu.selection.selected.value.length && !menu.selection.selected.value.includes(id))
    menu.selection.selectAll(false)
  const x = event?.clientX, y = event?.clientY
  menu.anchor.value = x || y ? { getBoundingClientRect: () => new DOMRect(x, y, 0, 0) } : undefined
  menu.active.value = open ? id : ''
}
function context(event: MouseEvent, id: string) {
  if (!menu || (event.target instanceof Element && event.target.closest('input,textarea,[contenteditable=true]'))) return
  event.preventDefault()
  setMenu(id, true, event)
}
function selectRange(event: MouseEvent, id: string) {
  if (!menu || !(event.shiftKey || event.ctrlKey || event.metaKey) || event.button !== 0 || props.selectionDisabled) return
  if (event.target instanceof Element && event.target.closest('input,textarea,[contenteditable=true]')) return
  event.preventDefault()
  event.stopPropagation()
  if (event.shiftKey) menu.range(id)
  else menu.selection.toggle(id, !menu.selection.selected.value.includes(id))
}
const categoryNames = { character: '角色', scene: '场景', prop: '道具', other: '其他' }
const statusNames = {
  none: '未开始',
  working: '制作中',
  review: '待审核',
  approved: '已通过',
  rejected: '已驳回',
}
const columns = computed(() =>
  Object.entries(statusNames).map(([status, title]) => ({
    status,
    title,
    rows: props.rows.filter((row) => row.workStatus === status),
  })),
)
const textColumns = computed(() => [
  { key: 'name', title: '名称', width: 180, value: (row: ElementRecord) => row.name },
  ...(props.showProject ? [{ key: 'project', title: '项目', width: 140, value: (row: ElementRecord) => row.projectName || '' }] : []),
  { key: 'category', title: '分类', width: 100, value: (row: ElementRecord) => categoryNames[row.category] },
  { key: 'alias', title: '元素 ID', width: 140, value: (row: ElementRecord) => `@${row.alias}` },
  { key: 'description', title: '描述', width: 220, value: (row: ElementRecord) => row.description || '' },
  { key: 'label', title: '版本', width: 130, value: (row: ElementRecord) => row.label || '—' },
  { key: 'performer', title: '负责人', width: 150, value: (row: ElementRecord) => row.performerName || (row.performerId ? `成员 ${row.performerId}` : '未分配') },
  { key: 'status', title: '状态', width: 110, value: (row: ElementRecord) => statusNames[row.workStatus] },
])
const tableWidth = computed(() => 376 + textColumns.value.reduce((sum, column) => sum + column.width, 0))
</script>
<template>
  <div v-if="layout === 'table'" class="element-table-scroll">
    <TooltipProvider :delay-duration="300">
      <Table class="element-table" :style="{ '--element-table-min-width': `${tableWidth}px` }" aria-label="元素列表">
        <colgroup>
          <col style="width: 48px" />
          <col style="width: 280px" />
          <col v-for="column in textColumns" :key="column.key" :style="{ width: `${column.width}px` }" />
          <col style="width: 48px" />
        </colgroup>
        <TableHeader>
          <TableRow>
            <TableHead scope="col">
              <Checkbox v-if="menu" aria-label="选择当前页元素" :disabled="selectionDisabled || !rows.length"
                :model-value="menu.selection.allSelected.value || (selected?.length ? 'indeterminate' : false)"
                @update:model-value="menu.selection.selectAll($event === true)" />
              <template v-else>#</template>
            </TableHead>
            <TableHead scope="col">素材</TableHead>
            <TableHead v-for="column in textColumns" :key="column.key" scope="col">{{ column.title }}</TableHead>
            <TableHead scope="col"><span class="sr-only">操作</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow v-for="(row, index) in rows" :key="row.id" @contextmenu.capture="context($event, row.id)"
            @pointerdown.capture="menu && ($event.shiftKey || $event.ctrlKey || $event.metaKey) && $event.button === 0 && $event.stopPropagation()"
            @click.capture="selectRange($event, row.id)" :class="{ 'element-menu-active': menu?.active.value === row.id }"
            :data-state="selected?.includes(row.id) ? 'selected' : undefined">
            <TableCell class="element-index-cell" @click="selectable && !selectionDisabled && !($event.target as Element).closest('button') && emit('select', row.id, !selected?.includes(row.id))">
              <IconPin v-if="menu?.pinned(row.id)" class="element-pin" :size="13" aria-label="已固定" />
              <span class="element-row-index">{{ index + 1 }}</span>
              <Checkbox v-if="selectable" class="element-row-select" :model-value="selected?.includes(row.id) || false" :aria-label="`选择元素 ${row.name}`" :disabled="selectionDisabled" @update:model-value="emit('select', row.id, $event === true)" />
            </TableCell>
            <TableCell class="element-media-cell">
              <div class="element-table-media">
                <template v-if="row.media?.length">
                  <button v-for="media in row.media.slice(0, 3)" :key="media.assetVersionId" type="button" class="element-media-preview" :aria-label="`查看元素详情 ${row.name}`" data-studio-hint="查看元素详情" @click.stop="showProject ? emit('open', row) : emit('preview', media.assetVersionId, row)">
                    <ElementMediaThumbnail :element-revision-id="row.currentRevisionId" :version-id="media.assetVersionId" :kind="row.mediaType" :alt="row.name" />
                  </button>
                </template>
                <button v-else type="button" class="element-empty-media" :aria-label="`为 ${row.name} 添加素材`" @click="emit('open', row)"><span>＋</span>添加元素素材</button>
              </div>
            </TableCell>
            <TableCell v-for="column in textColumns" :key="column.key" :class="{ 'element-category-cell': (menu && column.key === 'name') || ['category', 'alias', 'description', 'label', 'performer', 'status'].includes(column.key) }">
              <ElementAliasCell v-if="menu && column.key === 'name'" field="name" :names="names" :row="row" :can-edit="canEdit" :disabled="selectionDisabled" @saved="emit('saved', $event)" />
              <ElementCategoryCell :can-review="canReview" v-else-if="column.key === 'category' || column.key === 'performer' || column.key === 'status'" :field="column.key" :row="row" :can-edit="canEdit" :disabled="selectionDisabled" @saved="emit('saved', $event)" />
              <ElementAliasCell v-else-if="column.key === 'alias' || column.key === 'label'" :field="column.key" :row="row" :can-edit="canEdit" :disabled="selectionDisabled" @saved="emit('saved', $event)" />
              <ElementDescriptionCell v-else-if="column.key === 'description'" :row="row" :can-edit="canEdit" :disabled="selectionDisabled" @saved="emit('saved', $event)" />
              <Tooltip v-else-if="column.value(row)">
                <TooltipTrigger as-child>
                  <button v-if="column.key === 'name'" type="button" class="folder-text-button element-cell-text" :aria-label="`编辑元素 ${row.name}`" data-studio-hint="打开元素编辑器" @click.stop="emit('open', row)">{{ column.value(row) }}</button>
                  <span v-else class="element-cell-text" tabindex="0">{{ column.value(row) }}</span>
                </TooltipTrigger>
                <TooltipContent class="element-cell-tooltip">{{ column.value(row) }}</TooltipContent>
              </Tooltip>
            </TableCell>
            <TableCell class="element-more-cell">
              <DropdownMenu :modal="false" :open="menu ? menu.active.value === row.id : undefined"
                @update:open="setMenu(row.id, $event)">
                <DropdownMenuTrigger as-child>
                  <button type="button" class="element-more-button" :aria-label="`${row.name} 的更多操作`" :disabled="selectionDisabled"><IconDotsVertical :size="16" /></button>
                </DropdownMenuTrigger>
                <DropdownMenuContent :reference="menu?.anchor.value" :align="menu?.anchor.value ? 'start' : 'end'"
                  :collision-padding="8" class="element-row-menu" @close-auto-focus="menu && $event.preventDefault()">
                  <template v-if="menu">
                    <DropdownMenuLabel v-if="menu.count(row) > 1">已选择 {{ menu.count(row) }} 个元素</DropdownMenuLabel>
                    <template v-for="action in menu.items(row)" :key="action.label">
                      <DropdownMenuSeparator v-if="action.divider" />
                      <DropdownMenuItem :disabled="selectionDisabled || action.disabled" :class="{ 'text-destructive': action.danger }"
                        @select="action.run"><component :is="action.icon" :size="16" />{{ action.label }}</DropdownMenuItem>
                    </template>
                  </template>
                  <template v-else>
                  <DropdownMenuItem @select="emit('view', row)"><IconEye :size="16" aria-hidden="true" />查看元素</DropdownMenuItem>
                  <DropdownMenuItem v-if="row.allowedActions ? row.allowedActions.includes('element:edit') : canEdit" @select="emit('open', row)"><IconPencil :size="16" aria-hidden="true" />编辑元素</DropdownMenuItem>
                  <DropdownMenuItem v-if="canRemove && (!row.allowedActions || row.allowedActions.includes('element:remove'))" class="text-destructive" @select="emit('remove', row)"><IconTrash :size="16" aria-hidden="true" />删除元素</DropdownMenuItem>
                  </template>
                </DropdownMenuContent>
              </DropdownMenu>
            </TableCell>
          </TableRow>
          <TableRow v-if="!rows.length"><TableCell :colspan="textColumns.length + 3" class="element-table-empty"><EmptyState>暂无匹配的元素</EmptyState></TableCell></TableRow>
        </TableBody>
      </Table>
    </TooltipProvider>
  </div>
  <template v-else-if="layout === 'board'"
    ><p class="muted">按状态分组展示当前页元素，列内数量为当前页数量。</p>
    <div class="element-board">
      <section v-for="column in columns" :key="column.status" class="element-board-column">
        <h3>
          {{ column.title }} <span class="muted">{{ column.rows.length }}</span>
        </h3>
        <div v-for="element in column.rows" :key="element.id" class="element-select-card">
          <ElCheckbox v-if="selectable" :model-value="selected?.includes(element.id) || false" :aria-label="`选择元素 ${element.name}`" :disabled="selectionDisabled" @change="emit('select', element.id, Boolean($event))">选择</ElCheckbox>
          <button v-if="!showProject && (element.allowedActions ? element.allowedActions.includes('element:edit') : canEdit)"
            type="button" class="element-quick-edit" :disabled="selectionDisabled"
            :aria-label="'编辑元素 ' + element.name" data-studio-hint="编辑元素" @click="emit('open', element)">
            <IconPencil :size="16" />
          </button>
          <button class="element-card"
          @click="showProject ? emit('open', element) : emit('view', element)"
        >
          <strong>{{ element.name }}</strong
          ><small class="muted">@{{ element.alias }}</small
          ><small v-if="showProject" class="muted">{{ element.projectName }}</small>
          <p class="element-card-description">{{ element.description || '未填写描述' }}</p>
          <span class="element-card-meta"
            >{{ categoryNames[element.category] }} · {{ element.label || '无标签' }}</span
          >
        </button></div>
        <EmptyState v-if="!column.rows.length" compact>当前页无此状态元素</EmptyState>
      </section>
    </div></template
  >
  <div v-else class="element-grid">
    <div v-for="element in rows" :key="element.id" class="element-select-card">
          <ElCheckbox v-if="selectable" :model-value="selected?.includes(element.id) || false" :aria-label="`选择元素 ${element.name}`" :disabled="selectionDisabled" @change="emit('select', element.id, Boolean($event))">选择</ElCheckbox>
          <button v-if="!showProject && (element.allowedActions ? element.allowedActions.includes('element:edit') : canEdit)"
            type="button" class="element-quick-edit" :disabled="selectionDisabled"
            :aria-label="'编辑元素 ' + element.name" data-studio-hint="编辑元素" @click="emit('open', element)">
            <IconPencil :size="16" />
          </button>
          <button class="element-card"
      @click="showProject ? emit('open', element) : emit('view', element)"
    >
      <div class="element-card-image"><ElementMediaThumbnail v-if="element.media?.length" :element-revision-id="element.currentRevisionId" :version-id="element.media[0]!.assetVersionId" :kind="element.mediaType" :alt="element.name" /><template v-else><IconPhoto :size="40" /><span>查看元素</span></template></div>
      <strong>{{ element.name }}</strong
      ><small class="muted">@{{ element.alias }}</small
      ><small v-if="showProject" class="muted">{{ element.projectName }}</small>
      <div class="element-card-meta">
        <span>{{ categoryNames[element.category] }}</span
        ><span>{{ statusNames[element.workStatus] }}</span>
      </div>
    </button></div>
    <EmptyState v-if="!rows.length">暂无匹配的元素。</EmptyState>
  </div>
</template>


<style scoped>
.element-index-cell:has(.element-row-select) { cursor:pointer; }
.element-pin { position:absolute; top:34px; left:13px; color:var(--primary); }
.element-category-cell:hover { background:var(--surface-hover); }
.element-category-cell { position:relative; }
.element-table td.element-more-cell { padding:6px 8px; }
.element-more-button { display:grid; place-items:center; width:32px; height:28px; padding:0; border:0; border-radius:6px; background:transparent; color:var(--muted-foreground); cursor:pointer; }
.element-more-button:hover,.element-more-button[data-state=open] { background:var(--surface-hover); color:var(--foreground); }
.element-select-card { min-width: 0; position: relative; }
.element-quick-edit { position:absolute; top:0; right:0; display:grid; place-items:center; width:30px; height:30px; background:var(--surface-raised); color:var(--foreground); border-radius:50%; cursor:pointer; }
.element-quick-edit:hover { background:var(--surface-hover); }
@media (hover:hover) {
  .element-quick-edit { opacity:0; pointer-events:none; }
  .element-select-card:is(:hover,:focus-within) .element-quick-edit { opacity:1; pointer-events:auto; }
}
@media (prefers-reduced-motion:no-preference) {
  .element-quick-edit { transition:opacity .15s ease; }
}
.element-select-card > .element-card { width: 100%; }
</style>
