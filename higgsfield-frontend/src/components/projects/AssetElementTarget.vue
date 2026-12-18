<script setup lang="ts">
import { ref } from 'vue'
import { ElCheckbox, ElDialog, ElInput, ElOption, ElPagination, ElSelect } from 'element-plus'
import { IconSearch, IconPhotoPlus, IconCheck } from '@tabler/icons-vue'
import type { Asset } from '@/api/assets'
import type { ElementRecord, ElementDetail } from '@/api/elements'
import { useAssetElementTargets } from '@/composables/useAssetTargets'
import ElementMediaThumbnail from './ElementMediaThumbnail.vue'
import AssetProjectTarget from './AssetProjectTarget.vue'
import Button from '@/components/ui/Button.vue'

const props = defineProps<{ projectId: string; asset: Asset; canCross?: boolean }>()
const emit = defineEmits<{ assigned: [detail: Pick<ElementDetail, 'element' | 'currentRevision'>]; close: [] }>()
const { q, rows, page, total, busy, error, retry, project, category, emptyOnly, selected, saving, failure, submit } =
  useAssetElementTargets(props.projectId, props.asset)
const browsing = ref(false)
const categories = { character: '角色', scene: '场景', prop: '道具', other: '其他' }
const kind = { image: '图片', video: '视频', audio: '音频', document: '素材' }[props.asset.mediaType]
function reason(row: ElementRecord) {
  if (!row.allowedActions?.includes('element:edit')) return '无编辑权限'
  if (row.mediaType && row.mediaType !== props.asset.mediaType) return '媒体类型不同'
  if (row.alreadyAssigned || row.media?.some(item => item.assetVersionId === props.asset.currentVersionId)) return '已分配'
  return ''
}
function cover(row: ElementRecord) {
  return row.media?.find(item => item.isPrimary)?.assetVersionId || row.media?.[0]?.assetVersionId
}
async function confirm() {
  if (browsing.value || !selected.value || reason(selected.value)) return
  const detail = await submit()
  if (detail) emit('assigned', detail)
}
</script>

<template>
  <ElDialog :model-value="true" :title="`选择要分配${kind}的元素`" :transition="{ name: 'asset-transfer' }"
    width="min(740px,94vw)" align-center append-to-body class="assignment-dialog" :show-close="!saving"
    :close-on-click-modal="!saving && !browsing" :close-on-press-escape="!saving && !browsing" @close="emit('close')">
    <div class="picker">
      <div class="filters">
        <div class="project">
          <AssetProjectTarget :source="projectId" :target="project" :disabled="saving" :allow-transfer="!!canCross"
            @choose="project = $event" @browsing="browsing = $event" />
        </div>
        <ElCheckbox v-model="emptyOnly" :disabled="saving">仅显示空元素</ElCheckbox>
        <ElSelect v-model="category" placeholder="全部分类" aria-label="按分类筛选" clearable :disabled="saving">
          <ElOption v-for="(label, value) in categories" :key="value" :value="value" :label="label" />
        </ElSelect>
        <ElInput v-model="q" aria-label="搜索已有元素" placeholder="搜索名称或 ID" maxlength="200" clearable :disabled="saving">
          <template #prefix><IconSearch :size="15" /></template>
        </ElInput>
      </div>
      <div class="results" :aria-busy="busy" :key="page + ':' + project.id + ':' + q + ':' + category + ':' + emptyOnly">
        <div v-if="busy" role="status">正在加载元素…</div>
        <div v-else-if="error" role="alert">{{ error }} <Button variant="ghost" @click="retry">重试</Button></div>
        <div v-else-if="!rows.length" role="status">{{ emptyOnly ? '没有匹配的空元素' : '没有匹配的元素' }}</div>
        <button v-for="row in rows" :key="row.id" type="button" :aria-pressed="selected === row" :disabled="saving || !!reason(row)"
          :data-studio-hint="reason(row) || row.name + ' · @' + row.alias" @click="selected = row; failure = ''">
          <span class="cover">
            <ElementMediaThumbnail v-if="cover(row)" :version-id="cover(row)!" :element-revision-id="row.currentRevisionId" :kind="row.mediaType" compact />
            <IconPhotoPlus v-else :size="26" />
            <small v-if="reason(row)">{{ reason(row) }}</small>
            <i v-if="selected === row"><IconCheck :size="14" /></i>
          </span>
          <span class="caption">{{ categories[row.category] }} · {{ row.name }}</span>
          <strong>@{{ row.alias }}</strong>
        </button>
      </div>
      <div class="pages">
        <ElPagination v-if="total > 20" v-model:current-page="page" :total="total" :page-size="20" :pager-count="5"
          :disabled="saving" size="small" layout="prev,pager,next" />
      </div>
    </div>
    <div class="actions">
      <span v-if="failure" role="alert">{{ failure }}</span>
      <span v-else>{{ project.id !== projectId ? '将在目标项目根目录创建副本。' : '' }}{{ selected && !selected.media?.length ? '此素材将作为主素材。' : '追加素材，保留原主素材。' }}</span>
      <Button variant="ghost" :disabled="saving" @click="emit('close')">取消</Button>
      <Button :disabled="!selected || busy || saving || browsing" @click="confirm">{{ saving ? '分配中…' : '分配' }}</Button>
    </div>
  </ElDialog>
</template>

<style scoped>
.picker { background:var(--studio-inset); border-radius:16px; }
.filters,.actions,.pages { display:flex; align-items:center; gap:12px; }
.filters { padding:10px 12px; border-bottom:1px solid var(--border); }
.project { flex:1; min-width:0; }
.project :deep(.target-project) { margin:0; padding:0 4px; }
.filters > .el-select { width:110px; }
.filters > .el-input { width:168px; }
.filters :deep(.el-checkbox__label) { font-size:12px; }
.results { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); align-content:start; gap:12px 8px; padding:12px; overflow:auto; scrollbar-gutter:stable; height:clamp(140px,calc(90dvh - 240px),406px); overscroll-behavior:contain; }
.results > div { grid-column:1/-1; text-align:center; margin:auto; padding:42px 0; color:var(--muted-foreground); }
.results button { display:grid; grid-template-columns:minmax(0,1fr); min-width:0; text-align:left; padding:4px 4px 8px; gap:4px; background:transparent; border:0; border-radius:12px; color:var(--foreground); transition:background .12s,box-shadow .12s; }
.results button:enabled:hover { background:var(--studio-highlight); }
.results button[aria-pressed=true],.results button:focus-visible { box-shadow:inset 0 0 0 2px var(--primary); }
.results button:disabled { cursor:not-allowed; }
.results button:disabled:not([aria-pressed=true]) { opacity:.56; }
.cover { display:grid; place-items:center; position:relative; aspect-ratio:1; width:100%; overflow:hidden; background:var(--surface-raised); border-radius:9px; color:var(--muted-foreground); }
.cover small,.cover i { position:absolute; padding:3px 6px; border-radius:6px; }
.cover small { background:rgb(0 0 0 / 75%); color:white; bottom:6px; font-size:11px; }
.cover i { display:flex; top:6px; right:6px; background:var(--primary); color:var(--primary-foreground); padding:3px; }
.caption,strong { margin:0 3px; white-space:nowrap; text-overflow:ellipsis; overflow:hidden; font-size:12px; line-height:17px; }
.caption { color:var(--muted-foreground); margin-top:4px; }
strong { font-weight:500; }
.pages { justify-content:center; height:32px; }
.actions { padding-top:12px; gap:8px; min-height:52px; }
.actions button:last-child { min-width:84px; }
.actions span { flex:1; font-size:12px; color:var(--muted-foreground); max-height:40px; overflow:auto; }
.actions [role=alert] { color:var(--destructive); }
@media(max-width:700px) {
  .filters { flex-wrap:wrap; gap:6px; }
  .project,.filters > .el-input { flex:1 1 46%; }
  .results { grid-template-columns:repeat(3,minmax(0,1fr)); height:clamp(120px,calc(90dvh - 280px),400px); }
}
</style>
