<script setup lang="ts">
import EmptyState from '@/components/shared/EmptyState.vue'
import ElementDescriptionCell from './ElementDescriptionCell.vue'
import ElementAliasCell from './ElementAliasCell.vue'
import ElementCategoryCell from './ElementCategoryCell.vue'
import ElementMediaThumbnail from './ElementMediaThumbnail.vue'
import { computed } from 'vue'
import { IconPhoto, IconDotsVertical, IconEye, IconPencil, IconTrash } from '@tabler/icons-vue'
import { DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem } from '@/components/ui/dropdown-menu'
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
const emit = defineEmits<{ view: [element: ElementRecord]; remove: [element: ElementRecord]; open: [element: ElementRecord]; select: [id: string, checked: boolean]; preview: [versionId: string]; saved: [row: ElementRecord] }>()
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
            <TableHead scope="col">#</TableHead>
            <TableHead scope="col">素材</TableHead>
            <TableHead v-for="column in textColumns" :key="column.key" scope="col">{{ column.title }}</TableHead>
            <TableHead scope="col"><span class="sr-only">操作</span></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          <TableRow v-for="(row, index) in rows" :key="row.id" :data-state="selected?.includes(row.id) ? 'selected' : undefined">
            <TableCell class="element-index-cell">
              <span class="element-row-index">{{ index + 1 }}</span>
              <Checkbox v-if="selectable" class="element-row-select" :model-value="selected?.includes(row.id) || false" :aria-label="`选择元素 ${row.name}`" :disabled="selectionDisabled" @update:model-value="emit('select', row.id, $event === true)" />
            </TableCell>
            <TableCell class="element-media-cell">
              <div class="element-table-media">
                <template v-if="row.media?.length">
                  <button v-for="media in row.media.slice(0, 3)" :key="media.assetVersionId" type="button" class="element-media-preview" :aria-label="`查看素材详情 ${row.name}`" data-studio-hint="查看素材详情" @click.stop="emit('preview', media.assetVersionId)">
                    <ElementMediaThumbnail :version-id="media.assetVersionId" :kind="row.mediaType" :alt="row.name" />
                  </button>
                </template>
                <button v-else type="button" class="element-empty-media" :aria-label="`为 ${row.name} 添加素材`" @click="emit('open', row)"><span>＋</span>添加元素素材</button>
              </div>
            </TableCell>
            <TableCell v-for="column in textColumns" :key="column.key" :class="{ 'cursor-pointer': column.key === 'name', 'element-category-cell': ['category', 'alias', 'description', 'label', 'performer', 'status'].includes(column.key) }" @click="column.key === 'name' && emit('open', row)">
              <ElementCategoryCell :can-review="canReview" v-if="column.key === 'category' || column.key === 'performer' || column.key === 'status'" :field="column.key" :row="row" :can-edit="canEdit" :disabled="selectionDisabled" @saved="emit('saved', $event)" />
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
              <DropdownMenu :modal="false">
                <DropdownMenuTrigger as-child>
                  <button type="button" class="element-more-button" :aria-label="`${row.name} 的更多操作`" :disabled="selectionDisabled"><IconDotsVertical :size="16" /></button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem @select="emit('view', row)"><IconEye :size="16" aria-hidden="true" />查看元素</DropdownMenuItem>
                  <DropdownMenuItem v-if="row.allowedActions ? row.allowedActions.includes('element:edit') : canEdit" @select="emit('open', row)"><IconPencil :size="16" aria-hidden="true" />编辑元素</DropdownMenuItem>
                  <DropdownMenuItem v-if="canRemove && (!row.allowedActions || row.allowedActions.includes('element:remove'))" class="text-destructive" @select="emit('remove', row)"><IconTrash :size="16" aria-hidden="true" />删除元素</DropdownMenuItem>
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
          <button class="element-card"
          @click="emit('open', element)"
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
          <button class="element-card"
      @click="emit('open', element)"
    >
      <div class="element-card-image"><ElementMediaThumbnail v-if="element.media?.length" :version-id="element.media[0]!.assetVersionId" :kind="element.mediaType" :alt="element.name" /><template v-else><IconPhoto :size="40" /><span>查看元素</span></template></div>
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
.element-category-cell { position:relative; }
.element-table td.element-more-cell { padding:6px 8px; }
.element-more-button { display:grid; place-items:center; width:32px; height:28px; padding:0; border:0; border-radius:6px; background:transparent; color:var(--muted-foreground); cursor:pointer; }
.element-more-button:hover,.element-more-button[data-state=open] { background:var(--surface-hover); color:var(--foreground); }
.element-select-card { min-width: 0; }
.element-select-card > .element-card { width: 100%; }
</style>
