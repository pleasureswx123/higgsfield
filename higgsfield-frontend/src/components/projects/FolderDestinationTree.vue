<script setup lang="ts">
import EmptyState from '@/components/shared/EmptyState.vue'
import { computed, watch, ref, nextTick, onBeforeUnmount } from 'vue'
import 'element-plus/theme-chalk/el-tree.css'
import { ElTree, ElInput } from 'element-plus'
import type { Folder, FolderKind } from '@/api/folders'
import { useDestinationTree } from '@/composables/useDestinationTree'
import FolderIcon from './FolderIcon.vue'
import Button from '@/components/ui/Button.vue'
import { IconSearch, IconArrowsSort, IconCheck } from '@tabler/icons-vue'
import { DropdownMenu, DropdownMenuTrigger, DropdownMenuContent, DropdownMenuItem } from '@/components/ui/dropdown-menu'

const sorts = [
  ['nameAsc', '名称升序'], ['nameDesc', '名称降序'], ['updatedDesc', '最近更新'],
  ['createdDesc', '最新创建'], ['createdAsc', '最早创建'],
] as const
const props = withDefaults(defineProps<{ projectId: string; kind?: FolderKind; path: Folder[]; checkingPermissions?: boolean; disabled?: boolean; excludeId?: string; operation?: 'move' | 'copy' }>(), { kind: 'media', operation: 'move' })
const emit = defineEmits<{ select: [path: Folder[]]; busy: [value: boolean] }>()
const { query, sort, searching, busy, error, results, treeKey, load, search, choose, reload, reveal, expanded } = useDestinationTree(props.projectId, props.kind, () => props.excludeId, () => !!props.disabled, path => emit('select', path))
watch(busy, value => emit('busy', value))
onBeforeUnmount(() => emit('busy', false))
const selected = computed(() => props.path.at(-1)?.id || 'root')
const tree = ref<InstanceType<typeof ElTree>>()
const searchTree = ref<InstanceType<typeof ElTree>>()
const scrollArea = ref<HTMLElement>()
function changeSort(key: typeof sort.value) {
  if (sort.value === key) return
  sort.value = key
  // 搜索结果和普通目录树分别缓存，清除搜索后也应沿用新顺序。
  if (searching.value || query.value.trim()) treeKey.value++
  void reload()
}
function scrollSelected() {
  const area = scrollArea.value
  // 搜索时普通树仍保留在 DOM 中，只定位当前可见树，避免隐藏节点干扰滚动。
  const activeTree = searching.value ? searchTree.value : tree.value
  const row = (activeTree?.$el as HTMLElement | undefined)?.querySelector<HTMLElement>('.el-tree-node.is-current > .el-tree-node__content')
  if (!area || !row) return
  const bounds = area.getBoundingClientRect(), item = row.getBoundingClientRect()
  if (item.bottom > bounds.bottom) area.scrollTop += item.bottom - bounds.bottom + 8
  else if (item.top < bounds.top) area.scrollTop -= bounds.top - item.top + 8
}
const loadBranch: typeof load = async (node, resolve, reject) => {
  await load(node, resolve, reject)
  await nextTick()
  tree.value?.setCurrentKey(selected.value)
  scrollSelected()
}
async function selectNode(value: Parameters<typeof choose>[0]) {
  await choose(value)
  await nextTick()
  tree.value?.setCurrentKey(selected.value)
  searchTree.value?.setCurrentKey(selected.value)
  scrollSelected()
}
watch(() => props.path, async path => {
  await nextTick()
  if (!tree.value?.getNode(selected.value)) {
    reveal(path)
    return
  }
  tree.value?.setCurrentKey(selected.value)
  scrollSelected()
}, { deep: true })
const treeProps = { label: 'name', children: 'children', isLeaf: 'leaf', disabled: 'disabled' }
</script>
<template>
  <div class="destination-picker">
    <div class="destination-tools">
      <ElInput v-model="query" placeholder="查找项目内文件夹" aria-label="搜索目标目录" clearable :disabled="disabled || busy" @keyup.enter="search" @clear="search">
        <template #prefix><button class="tree-action" type="button" aria-label="搜索文件夹" :disabled="disabled || busy" @click="search"><IconSearch :size="16" /></button></template>
      </ElInput>
      <DropdownMenu :modal="false">
        <DropdownMenuTrigger as-child>
          <button class="tree-action" type="button" aria-label="文件夹排序" data-studio-hint="文件夹排序" :disabled="disabled || busy"><IconArrowsSort :size="16" /></button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem v-for="[key,label] in sorts" :key="key" @select="changeSort(key)">
            {{ label }}<IconCheck v-if="sort === key" class="ml-auto" :size="15" />
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
    <p class="destination-help" role="status">
      <template v-if="checkingPermissions">正在检查文件夹权限…</template>
      <template v-else-if="busy">正在读取目录…</template>
      <template v-else-if="searching">结果保留完整层级，清空搜索恢复目录树。</template>
      <template v-else>箭头展开目录，点击名称选择目标。</template>
    </p>
    <div v-if="error" role="alert" class="project-error">{{ error }} <Button variant="ghost" :disabled="disabled || busy" @click="reload">重新加载</Button></div>
    <div ref="scrollArea" class="destination-tree" :class="{ locked: disabled || busy }" :inert="disabled || busy">
      <ElTree ref="tree" v-show="!searching" :key="treeKey" :props="treeProps" node-key="id" lazy :load="loadBranch" :default-expanded-keys="expanded" :current-node-key="selected" highlight-current :expand-on-click-node="false" @node-click="selectNode">
        <template #default="{ data }"><span class="destination-node" :class="{ unavailable: data.disabled }"><FolderIcon :size="18" /><span>{{ data.name }}</span><small v-if="data.disabled">不能移入自身或子目录</small></span></template>
      </ElTree>
      <ElTree ref="searchTree" v-if="searching" :data="results" :props="treeProps" node-key="id" default-expand-all :current-node-key="selected" highlight-current :expand-on-click-node="false" @node-click="selectNode">
        <template #empty><EmptyState compact>没有匹配目录</EmptyState></template>
        <template #default="{ data }"><span class="destination-node" :class="{ unavailable: data.disabled }"><FolderIcon :size="18" /><span>{{ data.name }}</span><small v-if="data.disabled">不可选择</small></span></template>
      </ElTree>
    </div>
    <div class="destination-selected" role="status" aria-live="polite">
      <div class="destination-caption">{{ operation === 'copy' ? '复制到' : '移动到' }}</div>
      <div class="destination-path"><span :class="{ 'destination-final': !path.length }">项目根目录</span><template v-for="(folder, index) in path" :key="folder.id"><span class="destination-separator" aria-hidden="true">/</span><span :class="{ 'destination-final': index === path.length - 1 }">{{ folder.name }}</span></template></div>
    </div>
  </div>
</template>
<style scoped>
.destination-picker { padding:10px; background:var(--studio-inset); border-radius:12px; }
.destination-tools { display:flex; align-items:center; gap:6px; }
.tree-action { display:grid; place-items:center; padding:0; width:28px; height:28px; border:0; border-radius:7px; background:transparent; color:var(--muted-foreground); }
.tree-action:hover:enabled { background:var(--studio-highlight); color:var(--foreground); }
.destination-tools :deep(.el-input__prefix-inner > :last-child) { margin:0; }
.destination-tools > .el-input { flex:1; min-width:180px; }
.destination-help { margin:6px 0; font-size:12px; line-height:18px; color:var(--muted-foreground); }
.destination-tools :deep(.el-input__wrapper) { background:var(--studio-flyout); padding-left:4px; border-radius:8px; }
.destination-tools .ui-button { height:34px; min-height:34px; font-size:13px; }
.destination-tree :deep(.el-tree) { background:transparent; --el-tree-node-hover-bg-color:var(--studio-highlight); }
.destination-tree :deep(.el-tree-node.is-current > .el-tree-node__content) { background:var(--studio-highlight); }
.destination-tree :deep(.el-tree-node.is-current > .el-tree-node__content)::after { content:'✓'; margin-left:auto; padding:0 10px; }
.destination-tree { height:clamp(100px, calc(100dvh - 390px), 300px); min-height:100px; overflow:auto; overscroll-behavior:contain; scrollbar-gutter:stable; padding:2px; }
.destination-tree :deep(.el-tree-node__content) { height:34px; border-radius:7px; font-size:13px; }
.destination-node { display:flex; align-items:center; gap:8px; min-width:0; }
.destination-node :deep(svg) { flex:none; color:var(--primary); }
.destination-node > span { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.unavailable { opacity:.55; }
.destination-selected { display:flex; align-items:baseline; gap:10px; padding:8px 4px 0; font-size:12px; border-top:1px solid var(--studio-edge); }
.destination-caption { flex:none; font-size:12px; color:var(--el-text-color-secondary); }
.destination-path { display:flex; flex-wrap:wrap; gap:4px 8px; line-height:1.6; color:var(--el-text-color-regular); }
.destination-path > span { min-width:0; overflow-wrap:anywhere; }
.destination-final { font-weight:600; color:var(--el-text-color-primary); }
.destination-separator { color:var(--el-text-color-placeholder); }
small { color:var(--el-text-color-secondary); }
</style>
