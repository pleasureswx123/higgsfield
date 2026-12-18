<script setup lang="ts">
import { ElDialog } from 'element-plus'
import { IconArrowBackUp, IconFileText, IconFolder, IconTrash } from '@tabler/icons-vue'
import Button from '@/components/ui/Button.vue'
import type { TrashEntry } from '@/api/projectTrash'
import { useTrashPreview } from '@/composables/useTrashPreview'
import { formatProjectDate } from '@/utils/projects'

const props = defineProps<{ canPurge: boolean; projectId: string; item: TrashEntry }>()
defineEmits<{ close: []; restore: [item: TrashEntry]; purge: [item: TrashEntry] }>()
const { detail, url, loading, error, load } = useTrashPreview(props.projectId, props.item)
const source = props.item.kind === 'asset' ? (props.item.generated ? '生成素材' : '上传素材') :
  props.item.kind === 'folder' ? '文件夹' : '元素'
</script>

<template>
  <ElDialog :model-value="true" title="回收站详情" append-to-body fullscreen class="asset-preview-dialog"
    :close-on-click-modal="false" :transition="{ name: 'dialog-fade', css: false }" @close="$emit('close')">
    <template #header="{ titleId, titleClass }">
      <div class="asset-preview-author">
        <span class="asset-preview-author-avatar">{{ detail?.author?.slice(0, 1) || source.slice(0, 1) }}</span>
        <div class="asset-preview-author-text">
          <h2 :id="titleId" :class="titleClass">{{ detail?.author || source }}</h2>
          <span>{{ detail?.author ? '作者' : '回收站' }}</span>
        </div>
      </div>
    </template>
    <div class="asset-preview-layout">
      <section class="asset-preview-main" aria-label="回收站预览区">
        <div class="asset-preview-stage">
          <span v-if="loading" role="status">正在加载预览…</span>
          <div v-else-if="error" role="alert">{{ error }} <Button variant="outline" @click="load">重试</Button></div>
          <template v-else-if="!url">
            <component :is="item.kind === 'folder' ? IconFolder : IconFileText" :size="56" />
            <p>{{ item.name }}</p>
          </template>
          <video v-else-if="item.mediaType === 'video' || detail?.mimeType?.startsWith('video/')" class="asset-media" :src="url" controls playsinline autoplay
            @error="error = '视频无法播放。'" />
          <audio v-else-if="item.mediaType === 'audio' || detail?.mimeType?.startsWith('audio/')" :src="url" controls @error="error = '音频无法播放。'" />
          <img v-else class="asset-media" :src="url" :alt="item.name" @error="error = '图片无法显示。'" />
        </div>
      </section>
      <aside class="asset-preview-sidebar" aria-label="回收站详情">
        <section class="asset-preview-info">
          <h3>详细信息</h3>
          <dl>
            <dt>名称</dt><dd>{{ item.name }}</dd>
            <dt>来源</dt><dd>{{ source }}</dd>
            <template v-if="item.alias"><dt>元素 ID</dt><dd>@{{ item.alias }}</dd></template>
            <template v-if="detail?.mimeType"><dt>类型</dt><dd>{{ detail.mimeType }}</dd></template>
            <template v-if="detail?.byteSize"><dt>大小</dt><dd>{{ (Number(detail.byteSize) / 1048576).toFixed(1) }} MB</dd></template>
            <template v-if="detail?.width && detail.height"><dt>尺寸</dt><dd>{{ detail.width }} × {{ detail.height }}</dd></template>
            <template v-if="detail?.seconds"><dt>时长</dt><dd>{{ detail.seconds }} 秒</dd></template>
            <template v-if="detail?.createdTime"><dt>添加时间</dt><dd>{{ formatProjectDate(detail.createdTime) }}</dd></template>
          </dl>
          <section class="asset-preview-location">
            <h3>回收信息</h3>
            <dl>
              <template v-if="detail?.folder"><dt>原文件夹</dt><dd>{{ detail.folder }}</dd></template>
              <dt>删除时间</dt><dd>{{ formatProjectDate(item.deletedTime) }}</dd>
              <dt>恢复期限</dt><dd>{{ formatProjectDate(item.restoreUntil) }}</dd>
            </dl>
          </section>
        </section>
        <div class="asset-preview-actions">
          <div class="asset-preview-action-row">
            <Button :disabled="!item.canRestore" @click="$emit('restore', item)"><IconArrowBackUp />恢复</Button>
            <Button v-if="canPurge" variant="outline" class="asset-preview-delete" @click="$emit('purge', item)"><IconTrash />永久删除</Button>
          </div>
        </div>
      </aside>
    </div>
  </ElDialog>
</template>
