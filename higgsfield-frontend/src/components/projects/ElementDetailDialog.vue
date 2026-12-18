<script setup lang="ts">
import { ElDialog } from 'element-plus'
import { IconCopy, IconDownload, IconEdit, IconAt, IconMaximize, IconMinimize } from '@tabler/icons-vue'
import VideoPreviewControls from './VideoPreviewControls.vue'
import { usePreviewPlayback } from '@/composables/usePreviewPlayback'
import type { ElementRecord } from '@/api/elements'
import { useElementDetail } from '@/composables/useElementDetail'
import { formatProjectDate } from '@/utils/projects'
import { studioMessage } from '@/utils/studioMessage'
import Button from '@/components/ui/Button.vue'
import ElementMediaThumbnail from './ElementMediaThumbnail.vue'

const props = defineProps<{ nested?: boolean; row: Pick<ElementRecord, 'id' | 'projectId' | 'performerName' | 'projectName'>; initialVersion?: string; actions: string[]; using?: boolean; useError?: string }>()
defineEmits<{ source: [id: string]; close: []; edit: [id: string]; use: [row: ElementRecord] }>()
const { element, revision, version, select, error, load, preview, download } = useElementDetail(props.row, props.initialVersion)
const { url, loading, error: mediaError } = preview
const { player, time, duration, playing, expanded, syncPlayback, seek } = usePreviewPlayback()
const categories = { character: '角色', scene: '场景', prop: '道具', other: '其他' }
const statuses = { none: '无状态', working: '制作中', review: '待审核', approved: '已通过', rejected: '已驳回' }
async function copyAlias() {
  try {
    await navigator.clipboard.writeText('@' + element.value!.alias)
    studioMessage.success('已复制元素 ID')
  } catch { studioMessage.error('复制失败，请手动复制元素 ID') }
}
</script>

<template>
  <ElDialog :model-value="true" append-to-body fullscreen title="元素详情" class="asset-preview-dialog" transition="studio-preview"
    :class="{ 'asset-preview-dialog--expanded': expanded, 'asset-preview-dialog--video': revision?.mediaType === 'video' }"
    :close-on-press-escape="!expanded" @keydown.esc="expanded = false" :close-on-click-modal="false" @close="$emit('close')">
    <template #header="{ titleId, titleClass }">
      <div class="asset-preview-author">
        <span class="asset-preview-author-avatar">{{ element?.authorName?.slice(0, 1) || '元' }}</span>
        <div class="asset-preview-author-text">
          <h2 :id="titleId" :class="titleClass">{{ element?.authorName || element?.name }}</h2>
          <span>{{ element?.authorName ? '作者' : '元素详情' }}</span>
        </div>
      </div>
    </template>
    <div class="asset-preview-layout">
      <section class="asset-preview-main" aria-label="元素预览区">
        <div class="asset-preview-stage">
          <div v-if="error || mediaError" role="alert">{{ error || mediaError }}
            <Button variant="outline" @click="load">重试</Button>
          </div>
          <span v-else-if="!revision || loading" role="status">正在加载预览…</span>
          <span v-else-if="!url">暂无关联素材</span>
          <video v-else-if="revision.mediaType === 'video'" ref="player" class="asset-media" :src="url" autoplay playsinline
            aria-label="元素视频预览" @loadedmetadata="syncPlayback" @timeupdate="syncPlayback"
            @play="syncPlayback" @pause="syncPlayback" @ended="syncPlayback"
            @error="mediaError = '浏览器无法播放此视频，请下载原片查看。'" />
          <audio v-else-if="revision.mediaType === 'audio'" :src="url" controls />
          <img v-else class="asset-media" :src="url" :alt="element?.name" @error="mediaError = '图片无法显示'" />
        </div>
        <VideoPreviewControls v-if="player" :key="version" :player="player" :time="time" :duration="duration"
          :comments="[]" :playing="playing" :fullscreen="expanded" @seek="seek">
          <Button variant="ghost" :aria-label="expanded ? '还原预览布局' : '最大化素材预览'" @click="expanded = !expanded">
            <IconMinimize v-if="expanded" /><IconMaximize v-else />
          </Button>
        </VideoPreviewControls>
        <div v-if="revision?.media.length && !expanded" class="element-strip">
          <button v-for="(media, index) in revision.media" :key="media.assetVersionId"
            :aria-label="'查看第 ' + (index + 1) + ' 个素材'" :aria-pressed="version === media.assetVersionId"
            @click="select(media.assetVersionId)">
            <ElementMediaThumbnail :version-id="media.assetVersionId" :element-revision-id="revision.id" :kind="revision.mediaType" compact />
          </button>
        </div>
      </section>
      <aside v-show="!expanded" class="asset-preview-sidebar" aria-label="元素详情">
        <section v-if="element" class="asset-preview-info">
          <div class="preview-links">
            <h3>元素 ID</h3>
            <button type="button" aria-label="复制元素 ID" @click="copyAlias">
              <span class="element-alias">@{{ element.alias }}</span><IconCopy :size="15" />
            </button>
          </div>
          <div v-if="!nested && revision?.sourceAssets?.[version]" class="preview-links">
            <h3>来源素材</h3>
            <button type="button" :aria-label="'查看来源素材 ' + revision.sourceAssets[version]!.name"
              @click="$emit('source', revision.sourceAssets[version]!.id)">
              <span>{{ revision.sourceAssets[version]!.name }}</span><span aria-hidden="true">›</span>
            </button>
          </div>
          <h3>详细信息</h3>
          <dl>
            <dt>名称</dt><dd>{{ element.name }}</dd>
            <dt>分类</dt><dd>{{ categories[element.category] }}</dd>
            <dt>版本</dt><dd>{{ revision?.label || (revision ? 'v' + revision.revisionNo : '—') }}</dd>
            <dt>负责人</dt><dd>{{ row.performerName || (element.performerId ? '已分配' : '未分配') }}</dd>
            <dt>状态</dt><dd>{{ statuses[element.workStatus] }}</dd>
            <dt>创建时间</dt><dd>{{ formatProjectDate(element.createTime) }}</dd>
            <dt>所属项目</dt><dd>{{ element.projectName || row.projectName }}</dd>
            <template v-if="revision?.description"><dt>描述</dt><dd>{{ revision.description }}</dd></template>
            <template v-for="prop in revision?.propertySnapshot" :key="prop.definitionId">
              <dt>{{ prop.name }}</dt><dd>{{ Array.isArray(prop.value) ? prop.value.join('、') : prop.value || '—' }}</dd>
            </template>
          </dl>
        </section>
        <div v-if="revision && element" class="asset-preview-actions">
          <p v-if="useError" role="alert">{{ useError }}</p>
          <div v-if="actions.includes('generation:create') && actions.includes('asset:reference')" class="asset-preview-action-row">
            <Button :disabled="using || !version || !!mediaError" @click="$emit('use', element)"><IconAt />引用元素进行创作</Button>
          </div>
          <div class="asset-preview-action-row">
            <Button v-if="element.allowedActions?.includes('asset:download')" variant="outline"
              :disabled="!version || download.resolving.value || download.pending.value"
              @click="download.download(version, revision.id, revision.sourceAssets?.[version]?.name || element.name)"><IconDownload />下载</Button>
            <Button v-if="element.allowedActions?.includes('element:edit')" variant="outline" :disabled="using"
              @click="$emit('edit', element.id)"><IconEdit />编辑</Button>
          </div>
        </div>
      </aside>
    </div>
  </ElDialog>
</template>

<style scoped>
.element-strip { display:flex; gap:8px; max-width:100%; align-self:center; overflow-x:auto; padding:12px; }
.element-strip button { width:66px; height:50px; flex:none; border-radius:8px; border:2px solid transparent; overflow:hidden; cursor:pointer; }
.element-strip button[aria-pressed=true] { border-color:var(--primary); }
.preview-links button .element-alias { white-space:normal; overflow-wrap:anywhere; }
</style>
