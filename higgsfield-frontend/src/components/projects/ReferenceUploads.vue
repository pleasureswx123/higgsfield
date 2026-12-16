<script setup lang="ts">
import { studioMessage } from '@/utils/studioMessage'
import { assetUploadMime } from '@/utils/assetFormats'
import { computed, ref } from 'vue'
import { ElTooltip } from 'element-plus'
import { IconCloudUpload, IconPlayerPause } from '@tabler/icons-vue'
import Button from '@/components/ui/Button.vue'
import { useReferenceUploads } from '@/composables/useReferenceUploads'
import type { Asset } from '@/api/assets'
import { imageFileIssue } from '@/utils/draftReferences'
const props = defineProps<{ projectId: string; folderId: string | null; disabled: boolean; compact?: boolean; useAs?: string; single?: boolean; imageSlots?: number; atCapacity?: boolean; validateFiles?: (files: File[]) => Promise<string>; allowAudio?: boolean; requiredMediaType?: 'image' | 'video' | 'audio' }>()
const emit = defineEmits<{ uploaded: [asset?: Asset] }>()
const input = ref<HTMLInputElement>()
const { items, running, checking, error, enqueue, pause, retry } = useReferenceUploads(
  props.projectId, () => props.folderId, () => props.disabled, asset => emit('uploaded', asset),
)
const capacityHint = computed(() => props.imageSlots !== undefined && props.imageSlots <= 0
  ? '参考图数量已达上限，请先移除一张图片' : props.atCapacity ? '当前创作方式可添加的素材已达上限' : '')
const visibleItems = computed(() => props.compact ? items.filter(item => item.stage !== 'done') : items)
async function choose(event: Event) {
  const control = event.target as HTMLInputElement
  const files = Array.from(control.files ?? [])
  const selectionIssue = await props.validateFiles?.(files)
  if (!input.value || props.disabled) return
  if (selectionIssue) {
    studioMessage.warning(selectionIssue)
    control.value = ''
    return
  }
  if (props.imageSlots !== undefined) {
    const issue = files.map(file => imageFileIssue(assetUploadMime(file), file.size)).find(Boolean)
    if (issue || files.length > props.imageSlots) {
      studioMessage.warning(issue || `本次还可添加 ${props.imageSlots} 张图片`)
      control.value = ''
      return
    }
  }
  if (files.some(file => assetUploadMime(file).startsWith('audio/') && (!props.allowAudio || file.size > 15_000_000))) {
    studioMessage.warning(props.allowAudio ? '每段参考音频最多 15 MB' : '当前模式不支持参考音频')
    control.value = ''
    return
  }
  if (props.requiredMediaType && files.some(file => !assetUploadMime(file).startsWith(props.requiredMediaType + '/'))) {
    studioMessage.warning(props.requiredMediaType === 'image' ? '图片元素只能添加图片' : props.requiredMediaType === 'audio' ? '请选择 MP3 或 WAV 音频' : '视频元素只能添加视频')
    control.value = ''
    return
  }
  void enqueue(files)
  control.value = ''
}
const stages = { queued: '等待上传', hashing: '计算校验值', uploading: '上传中', verifying: '校验并归档', binding: '绑定素材', done: '已保存到项目', paused: '已暂停', failed: '上传失败' }
defineExpose({ pause })
</script>
<template>
  <section :class="['reference-upload', { 'reference-upload--compact': compact, 'has-status': visibleItems.length || error }]" aria-label="上传参考素材">
    <div class="reference-upload-heading">
      <ElTooltip popper-class="studio-hint" :content="capacityHint" :disabled="!capacityHint" placement="top">
        <span class="upload-trigger" :tabindex="capacityHint ? 0 : undefined" :aria-label="capacityHint || undefined"><Button class="reference-upload-card" variant="outline" :disabled="disabled || atCapacity || checking || running || (imageSlots !== undefined && imageSlots <= 0)" :aria-label="useAs || '上传素材'" @click="input?.click()"><IconCloudUpload :size="28" /><span>{{ checking ? '核验权限…' : useAs || '上传素材' }}</span></Button></span>
      </ElTooltip>
      <span v-if="!compact" class="muted">保存到{{ folderId ? `当前草稿目录 #${folderId}` : '项目根目录' }}</span>
      <Button v-if="running" class="reference-upload-pause" variant="ghost" aria-label="暂停上传" @click="pause"><IconPlayerPause v-if="compact" :size="16" /><template v-else>暂停上传</template></Button>
      <input ref="input" type="file" :accept="imageSlots !== undefined ? 'image/png,image/jpeg,image/webp' : requiredMediaType === 'audio' ? '.mp3,.wav' : requiredMediaType === 'image' ? 'image/*,.heic,.heif' : requiredMediaType === 'video' ? 'video/*,.mov' : allowAudio ? 'image/*,.heic,.heif,video/*,.mov,.mp3,.wav' : 'image/*,.heic,.heif,video/*,.mov'" :multiple="!single" hidden aria-label="上传参考素材" @change="choose" />
    </div>
    <div v-if="error || visibleItems.length" class="reference-upload-status">
      <p v-if="error" class="project-error" role="alert">{{ error }}</p>
      <ul v-if="visibleItems.length" class="reference-upload-list">
        <li v-for="item in visibleItems" :key="item.id">
          <span class="upload-filename" :data-studio-hint="item.name">{{ item.name }}</span>
          <span class="upload-stage">{{ stages[item.stage] }}<span v-if="compact && item.stage === 'uploading'">{{ item.progress }}%</span></span>
          <progress :value="item.progress" max="100" :aria-label="`${item.name} 上传进度`" />
          <Button v-if="['failed','paused'].includes(item.stage)" variant="ghost" :disabled="disabled" @click="retry(item)">{{ item.stage === 'paused' ? '继续上传' : '重试' }}</Button>
          <p v-if="item.error" class="project-error">{{ item.error }}</p>
        </li>
      </ul>
    </div>
  </section>
</template>
<style scoped>
.reference-upload { margin-bottom:16px; }
.reference-upload-card { width:144px; height:144px; display:flex; flex-direction:column; justify-content:center; gap:12px; border:1px dashed var(--border); border-radius:12px; background:var(--surface-raised); }
.reference-upload-heading { display:flex; align-items:center; flex-wrap:wrap; gap:10px; }
.upload-trigger { display:inline-flex; }
.upload-trigger > :disabled { pointer-events:none; }
.reference-upload--compact .upload-trigger { display:flex; }
.reference-upload-heading .muted { font-size:12px; }
.reference-upload-list { list-style:none; padding:0; }
.reference-upload-list li { display:flex; flex-wrap:wrap; align-items:center; gap:10px; margin-top:8px; font-size:12px; }
.reference-upload--compact { margin: 0; }
.reference-upload--compact .reference-upload-card { width: 100%; height: auto; aspect-ratio: 1; }
.reference-upload--compact .reference-upload-card { gap:12px; border-radius:11px; border-color:var(--picker-line,var(--border)); background:var(--picker-tile,var(--surface-raised)); font-size:12px; font-weight:600; }
.reference-upload--compact .reference-upload-card :deep(svg) { width:42px; height:42px; padding:11px; border:1px solid color-mix(in srgb,var(--foreground) 24%,transparent); border-radius:50%; background:radial-gradient(circle,color-mix(in srgb,var(--foreground) 14%,transparent),transparent); box-shadow:inset 0 0 4px color-mix(in srgb,var(--foreground) 20%,transparent); }
.reference-upload--compact .reference-upload-heading { display: block; }
.reference-upload--compact.has-status { aspect-ratio: 1; display: grid; grid-template-rows: auto minmax(0, 1fr); overflow: hidden; padding: 6px; border-radius: 11px; background: var(--picker-tile); }
.reference-upload--compact.has-status .reference-upload-heading { display: flex; flex-wrap: nowrap; justify-content: space-between; }
.reference-upload--compact.has-status .reference-upload-card,
.reference-upload--compact .reference-upload-pause { width: 28px; height: 28px; min-height: 0; aspect-ratio: auto; padding: 0; border: 0; }
.reference-upload--compact.has-status .reference-upload-card :deep(svg) { width: 18px; height: 18px; padding: 0; border: 0; background: none; box-shadow: none; }
.reference-upload--compact.has-status .reference-upload-card span { display: none; }
.reference-upload--compact .reference-upload-status { min-height: 0; overflow: auto; overscroll-behavior: contain; overflow-wrap: anywhere; align-self: center; max-height: 100%; width: 100%; }
.reference-upload--compact .reference-upload-list { margin: 0; }
.reference-upload--compact .reference-upload-list li { display: grid; grid-template-columns: minmax(0, 1fr); gap: 5px; margin: 0; padding: 4px; line-height: 16px; }
.reference-upload--compact .upload-filename { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-weight: 600; }
.reference-upload--compact .upload-stage { display: flex; justify-content: space-between; color: var(--muted-foreground); }
.reference-upload--compact progress { width: 100%; height: 4px; appearance: none; border: 0; border-radius: 2px; overflow: hidden; accent-color: var(--primary); }
.reference-upload--compact progress::-webkit-progress-bar { background: var(--border); }
.reference-upload--compact progress::-webkit-progress-value { background: var(--primary); }
</style>
