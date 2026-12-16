<script setup lang="ts">
import { pinLeavingCard } from '@/utils/galleryMotion'
import { computed, ref, watch } from 'vue'
import LoadFailure from '@/components/shared/LoadFailure.vue'
import { useRoute, useRouter } from 'vue-router'
import type { TrashEntry } from '@/api/projectTrash'
import { useRefreshFeedback } from '@/composables/useStudioFeedback'
import { studioMessage } from '@/utils/studioMessage'
import { useIntervalFn, useResizeObserver } from '@vueuse/core'
import { IconArrowBackUp, IconCheck, IconLayoutColumns, IconLayoutGrid, IconRefresh, IconTrash, IconX } from '@tabler/icons-vue'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Slider } from '@/components/ui/slider'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import StudioPopover from '@/components/ui/StudioPopover.vue'
import Button from '@/components/ui/Button.vue'
import LoadingState from '@/components/shared/LoadingState.vue'
import { useProjectTrash } from '@/composables/useProjectTrash'
import { useTrashPurge } from '@/composables/useTrashPurge'
import TrashCard from './TrashCard.vue'
import TrashPreview from './TrashPreview.vue'
import { contentCardWidth, galleryCardWidths } from '@/utils/contentView'

const props = defineProps<{ projectId: string; actions: string[]; visible: boolean; refreshRelated: () => Promise<void> }>()
const { category, kinds, shownKinds, rows, allTotal, hasMore, errors, loading, batch, load, refresh, restore, snapshot } =
  useProjectTrash(props.projectId, () => props.actions, () => props.visible, () => props.refreshRelated())
const { selected, pending, message, uncertainCount } = batch
const previewId = ref('')
const preview = computed(() => rows.value.find(item => item.id === previewId.value))
const { open, intent, pending: deleting, error, result, ask, confirm, cancel } = useTrashPurge(
  props.projectId, () => props.visible && kinds.value.length > 0, snapshot, async () => {
    selected.value = []
    message.value = ''
    await load()
  },
)
const singleTarget = computed(() => {
  const request = intent.value
  return request && !request.clear && request.ids.length === 1 ? rows.value.find(row => row.id === request.ids[0]) : undefined
})
const busy = computed(() => pending.value || loading.value || deleting.value)
const labels = { asset: '素材', element: '元素', folder: '文件夹', generated: '生成记录', upload: '上传', all: '全部' }
const loadError = computed(() => [...new Set(shownKinds.value.map(kind => errors[kind]).filter(Boolean))].join('。'))
useRefreshFeedback(loadError, () => rows.value.length > 0)
const route = useRoute(), router = useRouter()
let restoring: TrashEntry | undefined
watch(pending, active => {
  if (active) {
    restoring = selected.value.length === 1 ? rows.value.find(row => row.id === selected.value[0]) : undefined
    return
  }
  const item = restoring
  restoring = undefined
  if (!message.value || !props.visible) return
  if (batch.hasFailures.value) return studioMessage.warning(message.value)
  if (!item || item.kind === 'folder') return studioMessage.success(message.value)
  const isElement = item.kind === 'element'
  studioMessage.success(labels[item.kind] + '已恢复', { label: isElement ? '查看元素' : '查看素材', run: async () => {
    if (!props.visible || route.params.id !== props.projectId) return
    await router.push({ query: { ...route.query, folderView: undefined, folder: undefined, assetVersion: undefined,
      previewFrom: undefined, tab: isElement ? 'elements' : 'folders', element: undefined,
      elementDetail: isElement ? item.targetId : undefined, asset: isElement ? undefined : item.targetId } })
  } })
})
watch(result, value => { if (value) studioMessage.success(value) })
watch(error, value => { if (value && !open.value) studioMessage.error(value) })
const filters = computed(() => (['all', 'generated', 'element', 'upload', 'folder'] as const).filter(key =>
  key === 'all' || kinds.value.includes(key === 'generated' || key === 'upload' ? 'asset' : key)))
const layouts = { square: '方形网格', masonry: '瀑布流' }
const layout = ref<keyof typeof layouts>('masonry')
const cardSize = defineModel<number>('cardSize', { required: true })
const squareSize = ref(4)
const activeSize = computed({
  get: () => layout.value === 'masonry' ? cardSize.value : squareSize.value,
  set: (value: number) => {
    if (layout.value === 'masonry') cardSize.value = value
    else squareSize.value = value
  },
})
const galleryHost = ref<HTMLElement>()
const galleryWidth = ref(0)
useResizeObserver(galleryHost, entries => {
  const width = entries[0]?.contentRect.width
  // 标签页隐藏时保留最后一次有效宽度，重新显示时直接沿用原来的分行。
  if (width) galleryWidth.value = width
})
const rowHeight = computed(() => contentCardWidth(cardSize.value) + 60)
const ratios = computed(() => rows.value.map(item => item.width && item.height ? item.width / item.height : 0.8))
const widths = computed(() => layout.value === 'masonry'
  ? galleryCardWidths(ratios.value, galleryWidth.value, rowHeight.value) : [])
const now = ref(Date.now())
useIntervalFn(() => { now.value = Date.now() }, 60000)
const actionLabel = computed(() => intent.value?.clear ? '清空回收站' : '永久删除')
function restoreSelected() {
  result.value = ''
  void batch.restore()
}
</script>

<template>
  <section class="project-trash" aria-label="项目回收站">
    <header>
      <h2>回收站</h2>
      <span>条目可在 30 天内恢复到此项目。</span>
      <Button class="clear" :disabled="busy || !allTotal || !!uncertainCount" @click="ask()">清空回收站</Button>
    </header>
    <div class="toolbar">
      <Tabs v-model="category">
        <TabsList class="studio-tabs studio-pill-tabs" aria-label="回收内容分类">
          <TabsTrigger v-for="key in filters" :key="key" :value="key" :disabled="pending || deleting">{{ labels[key] }}</TabsTrigger>
        </TabsList>
      </Tabs>
      <Button variant="ghost" class="refresh" aria-label="刷新回收站" data-studio-hint="刷新" :disabled="busy" @click="refresh()"><IconRefresh :size="15" /></Button>
      <StudioPopover placement="bottom-end" :width="224">
        <template #reference><Button variant="ghost" aria-label="查看" class="view"><IconLayoutGrid :size="15" />查看</Button></template>
        <div class="trash-view">
          <span>布局</span>
          <button v-for="(text, key) in layouts" :key="key" type="button" :aria-pressed="layout === key" @click="layout = key">
            <component :is="key === 'square' ? IconLayoutGrid : IconLayoutColumns" :size="17" />{{ text }}
            <IconCheck v-if="layout === key" :size="15" />
          </button>
          <span>卡片大小</span>
          <Slider :model-value="[activeSize]" :min="1" :max="layout === 'masonry' ? 8 : 6" :step="1"
            aria-label="卡片大小" @update:model-value="value => { if (value?.[0]) activeSize = value[0] }" />
        </div>
      </StudioPopover>
    </div>
    <div v-if="uncertainCount" role="status">有 {{ uncertainCount }} 项恢复结果尚未确认。
      <Button variant="outline" :disabled="busy" @click="batch.retryUncertain">重试确认原请求</Button>
    </div>
    <div v-if="rows.length" ref="galleryHost" class="trash-cards" :class="layout === 'masonry' ? 'asset-filmstrip' : 'square'"
      :style="{ '--asset-card-width': (120 + squareSize * 40) + 'px', '--asset-row-height': rowHeight + 'px' }">
      <TransitionGroup name="gallery-change" @before-leave="pinLeavingCard">
      <TrashCard v-for="(item, index) in rows" :key="item.id" :item="item" :project-id="projectId" :now="now"
        :style="{ '--media-ratio': ratios[index], width: widths[index] ? widths[index] - 0.05 + 'px' : undefined }"
        :selected="selected.includes(item.id)" :busy="busy" @select="batch.toggle(item.id, $event)"
        @preview="previewId = item.id" @restore="result = ''; restore(item)" @purge="ask([item.id])" />
      </TransitionGroup>
    </div>
    <LoadingState v-else-if="loading">正在加载回收站…</LoadingState>
    <LoadFailure v-else-if="loadError" title="回收站加载失败" :message="loadError" @retry="refresh" />
    <div v-else-if="!hasMore" class="empty">
      <span><IconTrash :size="23" /></span>
      <h3>{{ !kinds.length ? '暂无查看回收站的权限' : allTotal ? '该分类暂无内容' : '回收站为空' }}</h3>
      <p v-if="kinds.length">从此项目中移除的文件夹、生成素材、上传素材和元素会显示在这里。</p>
    </div>
    <Button v-if="hasMore" class="more" variant="outline" :disabled="busy" @click="load(true)">{{ loading ? '加载中…' : '加载更多' }}</Button>
    <div v-if="selected.length" class="batch" role="group" aria-label="回收站批量操作">
      <strong>已选择 {{ selected.length }} 项</strong>
      <Button variant="ghost" :disabled="busy" @click="batch.selectAll(!batch.allSelected.value)">{{ batch.allSelected.value ? '取消全选' : '全选' }}</Button>
      <Button variant="outline" :disabled="busy" @click="restoreSelected"><IconArrowBackUp />{{ pending ? '恢复中…' : '恢复' }}</Button>
      <Button variant="outline" aria-label="永久删除所选" data-studio-hint="永久删除" :disabled="busy || !!uncertainCount" @click="ask(selected)"><IconTrash /></Button>
      <Button variant="ghost" :disabled="busy" aria-label="取消选择" @click="batch.selectAll(false)"><IconX /></Button>
    </div>
    <TrashPreview v-if="visible && preview" :key="preview.id" :item="preview" :project-id="projectId"
      @close="previewId = ''" @restore="item => { previewId = ''; result = ''; restore(item) }"
      @purge="item => { previewId = ''; ask([item.id]) }" />
    <Dialog :open="open" @update:open="value => { if (!value) cancel() }">
      <DialogContent class="studio-dialog trash-confirm">
        <DialogHeader>
          <DialogTitle>{{ singleTarget ? '要永久删除「' + singleTarget.name + '」吗？' : '要' + actionLabel + '吗？' }}</DialogTitle>
          <DialogDescription v-if="singleTarget">删除后无法恢复此{{ labels[singleTarget.kind] }}。{{ singleTarget.kind === 'element' ? '原始素材和已有生成结果不受影响。' : singleTarget.kind === 'asset' ? '已创建的元素和已有生成结果不受影响。' : '其他项目中的副本不受影响。' }}</DialogDescription>
          <DialogDescription v-else>{{ intent?.clear ? '此项目回收站所有分类中你可管理的' : '选中的' }} {{ intent?.ids.length }} 项内容将无法再恢复。其他项目中的副本不受影响。</DialogDescription>
        </DialogHeader>
        <p v-if="error" role="alert">{{ error }}</p>
        <DialogFooter>
          <Button variant="outline" :disabled="deleting" @click="cancel">取消</Button>
          <Button class="danger" :disabled="deleting" @click="confirm">{{ deleting ? '处理中…' : actionLabel }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </section>
</template>

<style scoped>
.project-trash { display:flex; flex-direction:column; min-height:calc(100dvh - 48px); padding:6px 0 16px; font-size:12px; color:var(--foreground); }
header,.toolbar,.batch { display:flex; align-items:center; gap:8px; }
header { flex-wrap:wrap; color:var(--muted-foreground); }
h2 { margin:0 auto 0 0; font-size:14px; font-weight:650; color:var(--foreground); }
.project-trash .ui-button { height:32px; min-height:32px; border-radius:9px; padding:0 11px; font-size:12px; font-weight:500; }
.project-trash .clear { background:var(--foreground); color:var(--background); }
.project-trash .clear:hover:enabled { background:color-mix(in srgb,var(--foreground) 90%,var(--background)); }
.toolbar { margin:12px 0; padding-bottom:12px; border-bottom:1px solid var(--border); flex-wrap:wrap; }
.toolbar .refresh { margin-left:auto; padding:0 8px; }
.toolbar .view,.toolbar .refresh { color:var(--muted-foreground); }
.asset-filmstrip > article { flex:1 0 auto; min-width:0; max-width:100%; width:calc(var(--asset-row-height) * var(--media-ratio) + 2px); border:1px solid var(--border); }
.square { display:grid; gap:12px; grid-template-columns:repeat(auto-fill,minmax(min(100%, var(--asset-card-width)),1fr)); --trash-aspect:1; }
.more { display:flex; margin:20px auto; }
.trash-view { display:grid; gap:4px; font-size:13px; padding-bottom:8px; }
.trash-view span { font-size:12px; color:var(--muted-foreground); padding:6px 5px; }
.trash-view button { display:flex; gap:8px; align-items:center; min-height:32px; padding:6px 9px; border:0; border-radius:7px; background:transparent; color:var(--foreground); cursor:pointer; }
.trash-view button:is(:hover,:focus-visible,[aria-pressed=true]) { background:var(--studio-highlight); }
.trash-view button svg + svg { margin-left:auto; }
.trash-view button + span { border-top:1px solid var(--border); margin:4px 0 8px; padding-top:12px; }
.batch { position:sticky; z-index:18; bottom:24px; margin:16px auto 0; width:fit-content; max-width:100%; flex-wrap:wrap; padding:10px 12px; background:var(--surface); border:1px solid var(--border); border-radius:16px; box-shadow:0 8px 28px #0003; }
.batch { margin-top:auto; }
.batch strong { padding:0 5px; white-space:nowrap; }
.empty { display:grid; min-height:calc(100dvh - 210px); place-content:center; justify-items:center; text-align:center; color:var(--muted-foreground); }
.empty span { padding:12px; border-radius:14px; border:1px solid var(--border); background:linear-gradient(var(--surface-raised),var(--surface)); box-shadow:inset 0 1px 1px #ffffff40,0 3px 8px #0002; }
.empty h3 { margin:17px 0 6px; font-size:18px; color:var(--foreground); }
.empty p { margin:0; font-size:13px; }
:global(.studio-dialog.trash-confirm) { width:min(402px,calc(100vw - 32px)); padding:18px; border-radius:22px; }
.trash-confirm .danger { background:#d5222a; color:white; }
.trash-confirm .danger:hover:enabled { background:#bd1923; }
[role=alert] { color:var(--destructive); }
</style>
