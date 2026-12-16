<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElDialog } from 'element-plus'
import { IconDownload, IconMaximize, IconMinimize } from '@tabler/icons-vue'
import type { Asset } from '@/api/assets'
import type { DraftReference } from '@/api/creation'
import Button from '@/components/ui/Button.vue'
import { useElementPreviewDownload } from '@/composables/useElementPreviewDownload'
import VideoPreviewControls from './VideoPreviewControls.vue'
import { usePreviewPlayback } from '@/composables/usePreviewPlayback'

const props = defineProps<{
  item: Pick<DraftReference, 'assetVersionId' | 'elementRevisionId'>
  picker?: boolean
  detail?: Asset
  url: string
  alias?: string
  loading: boolean
  error: string
  label?: string
  summary?: string
  canDownload?: boolean
}>()
defineEmits<{ close: []; retry: [] }>()
const { player, time, duration, playing, expanded, syncPlayback, seek } = usePreviewPlayback()
const playbackFailed = ref(false)
const author = computed(() => props.detail?.author?.displayName)
const download = useElementPreviewDownload(() => !!props.canDownload && !!props.detail)
</script>

<template>
  <ElDialog :model-value="true" append-to-body fullscreen title="参考素材详情"
    class="asset-preview-dialog" modal-class="reference-detail-overlay" :class="{ 'asset-preview-dialog--expanded': expanded, 'asset-preview-dialog--video': detail?.mediaType === 'video' }"
    :close-on-click-modal="false" :lock-scroll="false" :transition="{ name: 'studio-preview', css: false }"
    :close-on-press-escape="!expanded" @keydown.esc="expanded = false" @close="$emit('close')">
    <template #header="{ titleId, titleClass }">
      <div class="asset-preview-author">
        <span class="asset-preview-author-avatar">{{ author?.slice(0, 1) || '作' }}</span>
        <div class="asset-preview-author-text">
          <h2 :id="titleId" :class="titleClass">{{ author || '参考素材详情' }}</h2>
          <span>{{ author ? '作者' : label }}</span>
        </div>
      </div>
    </template>
    <div class="asset-preview-layout">
      <section class="asset-preview-main" :class="{ 'asset-preview-main--image': detail?.mediaType === 'image' }" aria-label="素材预览区">
        <div class="asset-preview-stage">
          <span v-if="loading" role="status">正在加载预览…</span>
          <div v-else-if="error" role="alert">{{ error }} <Button variant="outline" @click="$emit('retry')">重试</Button></div>
          <video v-else-if="url && detail?.mediaType === 'video'" ref="player" :src="url" autoplay playsinline
            @error="playbackFailed = true"
            class="asset-media" aria-label="参考视频预览" @loadedmetadata="syncPlayback" @timeupdate="syncPlayback"
            @play="syncPlayback" @pause="syncPlayback" @ended="syncPlayback" />
          <audio v-else-if="url && detail?.mediaType === 'audio'" :src="url" autoplay controls aria-label="试听参考音频" />
          <img v-else-if="url" :src="url" class="asset-media" :alt="detail?.name || '参考图片预览'" />
        </div>
        <p v-if="playbackFailed" role="alert">浏览器无法播放此视频，请下载原片查看。</p>
        <VideoPreviewControls v-else-if="detail?.mediaType === 'video'" :player="player" @rate-change="player && (player.playbackRate = $event)" @mute-change="player && (player.muted = $event)" :time="time" :duration="duration"
          :comments="[]" :playing="playing" :fullscreen="expanded" @seek="seek">
          <Button variant="ghost" :aria-label="expanded ? '还原预览布局' : '最大化素材预览'" @click="expanded = !expanded">
            <IconMinimize v-if="expanded" /><IconMaximize v-else />
          </Button>
        </VideoPreviewControls>
        <div v-else-if="detail?.mediaType === 'image'" class="asset-preview-tools">
          <Button variant="ghost" :aria-label="expanded ? '还原预览布局' : '最大化素材预览'" @click="expanded = !expanded">
            <IconMinimize v-if="expanded" /><IconMaximize v-else />
          </Button>
        </div>
      </section>
      <aside v-show="!expanded" class="asset-preview-sidebar" aria-label="参考素材详情">
        <section v-if="detail" class="asset-preview-info">
          <h3>详细信息</h3>
          <dl>
            <dt>名称</dt><dd>{{ detail.name }}</dd>
            <dt>来源</dt><dd>{{ detail.uploaded ? '上传素材' : '生成素材' }}</dd>
            <template v-if="alias && item.elementRevisionId"><dt>元素 ID</dt><dd>@{{ alias }}</dd></template>
            <template v-if="label"><dt>用途</dt><dd>{{ label }}</dd></template>
            <dt>类型</dt><dd>{{ detail.file.mimeType }}</dd>
            <dt>大小</dt><dd>{{ (Number(detail.file.byteSize) / 1048576).toFixed(2) }} MB</dd>
            <template v-if="detail.file.width && detail.file.height"><dt>尺寸</dt><dd>{{ detail.file.width }} × {{ detail.file.height }}</dd></template>
            <template v-if="detail.file.seconds"><dt>时长</dt><dd>{{ Number(detail.file.seconds) }} 秒</dd></template>
          </dl>
        </section>
        <div class="asset-preview-actions">
          <small v-if="summary">{{ summary }}</small>
          <p v-if="download.message.value" role="status">{{ download.message.value }}</p>
          <div class="asset-preview-action-row">
            <Button v-if="canDownload && detail" variant="outline" :disabled="download.pending.value || download.resolving.value"
              @click="download.download(item.assetVersionId, item.elementRevisionId || undefined, detail.name)"><IconDownload />下载</Button>
            <slot />
          </div>
          <Button class="return-button" @click="$emit('close')">{{ picker ? '返回选材' : '返回创作' }}</Button>
        </div>
      </aside>
    </div>
  </ElDialog>
</template>

<style scoped>
:global(.reference-detail-overlay .el-overlay-dialog) { overscroll-behavior: contain; }
.asset-preview-action-row { flex-wrap:wrap; }
.asset-preview-action-row :deep(button) { flex:1 0 auto; }
.return-button { width:100%; margin-top:8px; }
small { color:var(--muted-foreground); }
</style>
