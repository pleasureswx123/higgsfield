<script setup lang="ts">
import { studioMessage } from '@/utils/studioMessage'
import EmptyState from '@/components/shared/EmptyState.vue'
import PortraitBadge from './PortraitBadge.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { ElButton, ElDialog, ElPopover, ElTooltip, ElInput, ElOption, ElSelect, ElMessageBox } from 'element-plus'


import { useIntersectionObserver } from '@vueuse/core'
import { computed, nextTick, reactive, ref, shallowRef, watch } from 'vue'
import { IconFolder, IconChevronDown, IconSearch, IconSortDescending, IconCrop, IconPlus, IconCheck, IconMaximize, IconTrash, IconPlayerPlay, IconAdjustments, IconX, IconAt, IconUser, IconMountain, IconBox } from '@tabler/icons-vue'
import { useAssetPortrait } from '@/composables/useAssetPortrait'
import { readAssetVersion, type Asset } from '@/api/assets'
import type { DraftReference, ModelCapability } from '@/api/creation'
import type { ReferenceCandidate } from '@/api/references'
import ElementEditor from './ElementEditor.vue'
import ElementImageLightbox from './ElementImageLightbox.vue'
import { useElementPreviewDownload } from '@/composables/useElementPreviewDownload'
import { useReferenceElementCreate } from '@/composables/useReferenceElementCreate'
import ReferenceDetailDialog from './ReferenceDetailDialog.vue'
import ElementDetailDialog from './ElementDetailDialog.vue'
import ReferenceAudioSample from './ReferenceAudioSample.vue'
import { useReferenceAssetDelete } from '@/composables/useReferenceAssetDelete'
import { useReferencePreview } from '@/composables/useReferencePreview'
import { usePickerElementCopy } from '@/composables/usePickerElementCopy'
import { useReferenceScopeLabel } from '@/composables/useReferenceScopeLabel'
import { useReferencePicker } from '@/composables/useReferencePicker'
import { useReferenceUpdates } from '@/composables/useReferenceUpdates'
import { selectCandidate, moveReference, compatibleReferenceRoles, selectReferenceMedia } from '@/utils/draftReferences'
import ReferenceCropDialog from './ReferenceCropDialog.vue'
import { assetUploadMime } from '@/utils/assetFormats'
import { inspectReferenceFile } from '@/utils/inspectReferenceFile'
import { isGptImage2 } from '@/utils/draftReferences'
import ReferenceUploads from './ReferenceUploads.vue'
import ReferenceThumbnail from './ReferenceThumbnail.vue'
import Button from '@/components/ui/Button.vue'
const props = defineProps<{
  actions?: string[]
  canDownload?: boolean
  chooseSource?: (candidate: ReferenceCandidate) => void
  sourceVersionId?: string
  pickerOnly?: boolean
  elementMedia?: boolean
  requiredMediaType?: 'image' | 'video' | 'audio'
  selectedVersionIds?: string[]
  appendTo?: HTMLElement
  fixedAnchor?: boolean
  linkPrompt?: boolean
  projectId: string
  folderId?: string | null
  disabled: boolean
  protectedKeys: string[]
  model?: ModelCapability | null
}>()
const emit = defineEmits<{ uploaded: []; assetDeleted: [versionIds: string[]]; pickerOpen: [value: boolean]; elementSelect: [candidate: ReferenceCandidate, role: string]; mediaSelect: [candidate: ReferenceCandidate]; mediaDeselect: [versionIds: string[]] }>()
const references = defineModel<DraftReference[]>({ required: true })
const revisionUpdates = useReferenceUpdates(() => props.projectId, references, () => !!props.pickerOnly || props.disabled, () => props.model)
const firstForKey = (index: number) => references.value.findIndex(item => item.referenceKey === references.value[index]?.referenceKey) === index
function upgrade(key: string) {
  void revisionUpdates.upgrade(key, message => ElMessageBox.confirm(message, '确认升级元素引用', {
    confirmButtonText: '替换为新修订图片', cancelButtonText: '保留原引用', type: 'warning',
  }).then(() => true).catch(() => false))
}
const { elementScope, mediaType, category, source, recent, sort, open, q, kind, rows, page, total, loading, error, loadMore, search: searchRows, show: openPicker, close, canSelect, contextRevision } =
  useReferencePicker(() => props.projectId, () => props.disabled, () => props.folderId ?? null)
const scrollArea = shallowRef<HTMLElement>()
let savedScroll = 0
let restoreScroll = 0
let lastEntry: string | undefined
watch(open, visible => {
  if (!visible) {
    savedScroll = scrollArea.value?.scrollTop ?? 0
    restoreScroll = 0
  }
}, { flush: 'sync' })
watch(loading, busy => {
  const area = scrollArea.value
  if (busy || !open.value || !restoreScroll || !area || error.value) return
  area.scrollTop = restoreScroll
  if (area.scrollTop + 1 < restoreScroll && page.value * 12 < total.value) void loadMore()
  else restoreScroll = 0
}, { flush: 'post' })
function search() {
  restoreScroll = 0
  searchRows()
}
const nextPageMarker = shallowRef<HTMLElement>()
useIntersectionObserver(nextPageMarker, ([entry]) => {
  if (entry?.isIntersecting && open.value && !error.value) void loadMore()
}, { root: scrollArea, rootMargin: '0px 0px 100px 0px' })
watch(rows, value => {
  if (!value.length && scrollArea.value) scrollArea.value.scrollTop = 0
}, { flush: 'sync' })
watch(() => props.requiredMediaType, value => {
  mediaType.value = value || ''
  if (open.value) search()
})
const elementCopy = usePickerElementCopy(() => props.projectId)
const scopeLabel = useReferenceScopeLabel(() => props.projectId, () => props.folderId ?? null, () => open.value)
const copiedCandidates = reactive<Record<string, ReferenceCandidate>>({})
watch(contextRevision, () => { for (const key of Object.keys(copiedCandidates)) delete copiedCandidates[key] })
function changeScope(value: 'mine' | 'project') { elementScope.value = value; search() }
const newElement = useReferenceElementCreate(() => props.projectId, () => open.value && !props.disabled)
watch(open, value => emit('pickerOpen', value), { flush: 'sync' })
const preview = useReferencePreview(() => open.value && !props.disabled)
const videoPreview = useReferencePreview(() => open.value && !props.disabled, undefined, true)
const elementPreview = shallowRef<ReferenceCandidate>()
const editing = shallowRef<ReferenceCandidate>()
const listening = ref('')
const previewOpen = computed(() => !!(preview.candidate.value || videoPreview.candidate.value || elementPreview.value || editing.value))
watch([open, kind, mediaType, source, contextRevision, previewOpen], () => { listening.value = '' })
watch([open, contextRevision, () => props.disabled], () => {
  elementPreview.value = editing.value = undefined
})
function openPreview(row: ReferenceCandidate) {
  if (row.kind === 'element') elementPreview.value = row
  else if (row.allowedMediaRoles.includes('reference_video')) void videoPreview.show(row)
  else void preview.show(row)
}
function usePreviewElement() {
  const row = elementPreview.value
  if (!row) return
  elementPreview.value = undefined
  toggleCandidate(row)
}
const previewDownload = useElementPreviewDownload(() => !!props.canDownload)
watch(previewDownload.message, message => { if (message) studioMessage.error(message) })
function downloadPreview() {
  const row = preview.candidate.value
  const version = row?.primaryAssetVersionId || row?.assetVersionIds[0]
  if (row && version) void previewDownload.download(version, row.elementRevisionId, row.displayName)
}
const deletion = useReferenceAssetDelete(props.projectId, () => open.value && !props.disabled, canSelect,
  () => { preview.close(); search(); emit('uploaded') },
  versionIds => emit('assetDeleted', versionIds))
const deleteNoticeOpen = shallowRef(false)
watch([deletion.error, deletion.actions.error, deletion.actions.pending, deletion.actions.lifecycleUncertain, open], ([permissionError, actionError, pending, uncertain, visible]) => {
  if (!visible) { deleteNoticeOpen.value = false; return }
  if (!pending) deleteNoticeOpen.value = Boolean(permissionError || actionError || uncertain)
})
function closeDeleteNotice() {
  if (deletion.actions.pending.value || deletion.actions.lifecycleUncertain.value) return
  deleteNoticeOpen.value = false
  deletion.error.value = ''
  deletion.actions.error.value = ''
}
const cropSource = shallowRef<ReferenceCandidate | null>(null)
function showCrop(row: ReferenceCandidate) {
  if (canSelect(row) && row.kind === 'asset' && row.allowedMediaRoles.includes('reference_image')) cropSource.value = row
}
function cropped() {
  cropSource.value = null
  kind.value = 'asset'; source.value = ''; mediaType.value = pickerMediaType.value || ''; recent.value = false; sort.value = 'newest'; q.value = ''
  search(); emit('uploaded')
}
watch(contextRevision, () => { cropSource.value = null })
const roles = reactive<Record<string, string>>({})
const mediaSelections = reactive<Record<string, string[]>>({})
watch(contextRevision, () => {
  for (const key of Object.keys(roles)) delete roles[key]
  for (const key of Object.keys(mediaSelections)) delete mediaSelections[key]
}, { flush: 'sync' })
const mediaIdentity = (row: ReferenceCandidate) => `${identity(row)}:${row.elementRevisionId}`
const selectedMedia = (row: ReferenceCandidate) => mediaSelections[mediaIdentity(row)] ?? [row.primaryAssetVersionId || row.assetVersionIds[0]!]
function elementMediaIssue(row: ReferenceCandidate, id: string) {
  if (!props.model || selectedMedia(row).includes(id)) return ''
  const role = selectedRole(row) || compatibleReferenceRoles(row, props.model)[0]
  if (!role) return '当前创作方式不支持此素材'
  try {
    const next = selectReferenceMedia(row, [...selectedMedia(row), id])
    selectCandidate(selectionBase(), next, role, props.model, props.protectedKeys)
    return ''
  } catch (cause) { return cause instanceof Error ? cause.message : '无法添加此素材' }
}
function toggleMedia(row: ReferenceCandidate, id: string, checked: boolean) {
  if (props.disabled) return
  if (checked && elementMediaIssue(row, id)) return
  const chosen = selectedMedia(row).filter(value => value !== id)
  mediaSelections[mediaIdentity(row)] = checked ? [...chosen, id] : chosen
}
const labels: Record<string, string> = {
  reference_image: '参考图',
  reference_person: '虚拟人物',
  first_frame: '首帧',
  last_frame: '尾帧',
  reference_video: '参考视频',
  reference_audio: '参考音频',
}
const roleHints: Record<string, string> = {
  reference_image: '借鉴画面中的构图、色彩或服装。',
  reference_person: '让图中的虚构角色出镜。首次使用时会先在供应商人物库注册。',
}
const identity = (row: ReferenceCandidate) => `${row.kind}:${row.id}`
const frameRole = shallowRef<'first_frame' | 'last_frame' | 'reference_video' | 'reference_image'>()
const selectingSource = ref(false)
const pickerMediaType = computed(() => frameRole.value === 'reference_video' ? 'video' : frameRole.value ? 'image' : props.requiredMediaType)
const sourceLabel = computed(() => frameRole.value === 'reference_image' ? '原图' : '原片')
const pickerRoleLabel = computed(() => selectingSource.value ? sourceLabel.value : labels[frameRole.value || ''])
const gptImage = computed(() => isGptImage2(props.model))
const remainingImages = computed(() => Math.min(16, props.model?.referenceRules.maxTotal ?? 16,
  props.model?.referenceRules.roles.reference_image?.maxCount ?? 16) - new Set(selectionBase().map(item => item.assetVersionId)).size)
function selectionBase() {
  return selectingSource.value ? references.value.filter(item => item.assetVersionId !== props.sourceVersionId) : references.value
}
function selectionIssue(row: ReferenceCandidate, role: string) {
  if (!props.model || props.elementMedia || isSelected(row)) return ''
  if (selectingSource.value && references.value.some(r => r.mediaRole === role && row.assetVersionIds.includes(r.assetVersionId))) return ''
  try {
    selectCandidate(selectionBase(), selectReferenceMedia(row, selectedMedia(row)), role, props.model, props.protectedKeys)
    return ''
  } catch (cause) { return cause instanceof Error ? cause.message : '当前模式不能添加此素材' }
}
const canUpload = computed(() => {
  if (!props.model || props.elementMedia) return true
  const roles = frameRole.value ? [frameRole.value] : ['reference_image', 'reference_video', 'reference_audio']
  return roles.some(role => {
    if (pickerMediaType.value && !role.endsWith(pickerMediaType.value)) return false
    const candidate: ReferenceCandidate = { kind: 'asset', id: 'new', projectId: props.projectId, displayName: '',
      allowedMediaRoles: [role], assetVersionIds: ['new'],
      files: {
        new: { mimeType: role === 'reference_video' ? 'video/mp4' : role === 'reference_audio' ? 'audio/mpeg' : 'image/png', byteSize: '1',
          width: 1280, height: 720, frameRate: 30, videoCodec: 'h264', audioCodecs: [],
          seconds: role === 'reference_video' && props.model?.inputMethod === 'edit' ? 4 : 2 },
      } }
    return !selectionIssue(candidate, role)
  })
})
async function validateUpload(files: File[]) {
  if (!props.model || props.elementMedia) return ''
  let pending = selectionBase()
  try {
    for (const [i, file] of files.entries()) {
      const mime = assetUploadMime(file)
      const role = frameRole.value || ({ image: 'reference_image', audio: 'reference_audio', video: 'reference_video' } as Record<string, string>)[mime.split('/')[0]!]
      if (!role) return '当前模型不支持该素材格式'
      const id = 'upload-' + i
      const fileInfo = props.model.kind === 'video' ? await inspectReferenceFile(file) : { mimeType: mime, byteSize: String(file.size) }
      pending = selectCandidate(pending, { kind: 'asset', id, projectId: props.projectId, displayName: file.name,
        assetVersionIds: [id], allowedMediaRoles: [role], files: { [id]: fileInfo } },
        role, props.model, props.protectedKeys, true)
    }
    return ''
  } catch (cause) { return cause instanceof Error ? cause.message : '当前模式不能添加这些素材' }
}
const options = (row: ReferenceCandidate) => compatibleReferenceRoles(row, props.model).filter(role =>
  !selectionIssue(row, role) &&
  (!frameRole.value || role === frameRole.value) &&
  (role !== 'last_frame' || !props.model?.videoReferenceMode?.adaptiveFrameRatio || references.value.some(item => item.mediaRole === 'first_frame')))

function blockedReason(row: ReferenceCandidate) {
  if (isSelected(row) || options(row).length) return ''
  if (!row.assetVersionIds.length) return '该元素还没有素材'
  const role = compatibleReferenceRoles(row, props.model).find(role => !frameRole.value || role === frameRole.value)
  return (role && selectionIssue(row, role)) || '当前创作方式不支持此素材'
}

const blockedReasons = computed(() => new Map(rows.value.map(row => [identity(row), blockedReason(row)])))

function selectedRole(row: ReferenceCandidate) {
  const available = options(row)
  return available.includes(roles[identity(row)] || '') ? roles[identity(row)] : available[0]
}
function portraitShortcut(row: ReferenceCandidate) {
  if (row.kind !== 'asset' || props.elementMedia || !props.model) return false
  if (row.allowedMediaRoles.includes('reference_video'))
    return !!props.model.referenceRules.roles.reference_video?.maxCount &&
      props.model.menuMeta.aliases.some(alias => ['mm-eva-sd-2.5', 'mm-nova-sd-2.5'].includes(alias))
  return !!props.model.referenceRules.roles.reference_person?.maxCount && row.allowedMediaRoles.includes('reference_person')
}
const portraitSetting = useAssetPortrait(updated => {
  rows.value = rows.value.map(item => item.kind === 'asset' && item.id === updated.id
    ? { ...item, isFictionalPerson: updated.isFictionalPerson, revision: updated.revision } : item)
})
async function applyPortrait(row: ReferenceCandidate, portrait: boolean) {
  if (!canSelect(row)) return
  const project = props.projectId
  try {
    const data = await portraitSetting.save(row, portrait)
    if (!data || props.projectId !== project) return
    delete copiedCandidates[mediaIdentity(row)]
    // 视频标记不改变引用角色、原片位置和提示词中的引用键。
    if (row.allowedMediaRoles.includes('reference_video')) {
      error.value = ''
      return
    }
    const role = portrait && options({ ...row, isFictionalPerson: true }).includes('reference_person') ? 'reference_person' : 'reference_image'
    const existing = references.value.find(item => !item.elementRevisionId && row.assetVersionIds.includes(item.assetVersionId)
      && ['reference_image', 'reference_person'].includes(item.mediaRole))
    if (existing && existing.mediaRole !== role) {
      selectCandidate(references.value.filter(item => item !== existing), { ...row, isFictionalPerson: portrait }, role, props.model)
      references.value = references.value.map(item => item === existing ? { ...item, mediaRole: role } : item)
    }
    error.value = ''
  } catch (cause) {
    studioMessage.error(cause instanceof Error ? cause.message : '设置虚拟人物失败')

  }
}
async function uploaded(asset?: Asset) {
  emit('uploaded')
  if (!open.value || props.disabled) return
  if (asset?.currentVersionId && props.linkPrompt && !props.elementMedia && props.model && asset.mediaType !== 'document') {
    const role = frameRole.value || (asset.mediaType === 'audio' ? 'reference_audio' : asset.mediaType === 'video' ? 'reference_video' : 'reference_image')
    const candidate: ReferenceCandidate = { kind: 'asset', projectId: props.projectId, id: asset.id,
      displayName: asset.name, files: { [asset.currentVersionId]: asset.file }, assetVersionIds: [asset.currentVersionId], allowedMediaRoles: [role] }
    try {
      if (asset.mediaType === 'video') {
        const revision = contextRevision.value
        const { data } = await readAssetVersion(asset.currentVersionId, new AbortController().signal)
        if (!open.value || props.disabled || revision !== contextRevision.value) return
        candidate.files = { [asset.currentVersionId]: data.file }
      }
      if (selectingSource.value) props.chooseSource?.(candidate)
      else references.value = selectCandidate(references.value, candidate, role, props.model, props.protectedKeys)
      if (frameRole.value) { close(); return }
    } catch (cause) {
      studioMessage.warning(cause instanceof Error ? cause.message : '素材已保存，当前模式无法引用')
      return
    }
  }
  kind.value = 'asset'
  q.value = ''
  search()
}
async function add(row: ReferenceCandidate) {
  if (!canSelect(row) || elementCopy.pending.value) return
  if (props.requiredMediaType && !row.allowedMediaRoles.includes('reference_' + props.requiredMediaType)) return
  const role = selectedRole(row)
  if (!role || !options(row).includes(role)) return
  try {
    const snapshot = JSON.stringify(references.value), revision = contextRevision.value
    const resolved = row.kind === 'asset' ? row : copiedCandidates[mediaIdentity(row)] || await elementCopy.resolve(row)
    if (!resolved || !canSelect(row) || contextRevision.value !== revision || JSON.stringify(references.value) !== snapshot) return
    copiedCandidates[mediaIdentity(row)] = resolved
    const media = selectedMedia(row).map(id => resolved.assetVersionIds[row.assetVersionIds.indexOf(id)]).filter((id): id is string => !!id)
    const candidate = ['reference_image', 'reference_person'].includes(role) ? selectReferenceMedia(resolved, media) : resolved
    if (props.elementMedia) emit('mediaSelect', candidate)
    else {
      if (selectingSource.value) props.chooseSource?.(candidate)
      else if (props.linkPrompt && candidate.kind === 'element') emit('elementSelect', candidate, role)
      else references.value = selectCandidate(references.value, candidate, role, props.model, props.protectedKeys)
      if (frameRole.value) close()
    }
    error.value = ''
  } catch (cause) {
    studioMessage.warning(cause instanceof Error ? cause.message : '添加引用失败')
  }
}
function remove(index: number) {
  const item = references.value[index]
  if (!item || props.disabled || props.protectedKeys.includes(item.referenceKey)) return
  references.value = references.value
    .filter((_, position) => position !== index)
    .map((value, ordinal) => ({ ...value, ordinal }))
}
function move(index: number, offset: number) {
  if (!props.disabled) references.value = moveReference(references.value, index, offset)
}
const anchor = shallowRef<HTMLElement>()
const popover = shallowRef<InstanceType<typeof ElPopover>>()
const availableHeight = ref<number>()
// 吸底创作栏相对视口定位，避免浮层先跟随页面滚动、再由 Popper 校正位置。
const pickerOptions = computed(() => ({
  strategy: props.fixedAnchor ? 'fixed' as const : 'absolute' as const,
  modifiers: [
    { name: 'flip', options: { fallbackPlacements: ['bottom-start', 'top-end'] } },
    { name: 'eventListeners', options: { scroll: !props.fixedAnchor } },
  ],
}))
watch([anchor, open, () => props.fixedAnchor], ([target, visible, fixed], _, onCleanup) => {
  if (!target || !visible) return
  const update = () => {
    const rect = target.getBoundingClientRect()
    // 为弹层与触发点、视口边缘各留出间距。
    availableHeight.value = Math.max(0, Math.floor(Math.max(rect.top, window.innerHeight - rect.bottom) - 24))
    void nextTick(() => popover.value?.popperRef?.popperInstanceRef?.update())
  }
  update()
  const observer = new ResizeObserver(update)
  observer.observe(target)
  window.addEventListener('resize', update)
  const onScroll = (event: Event) => {
    if (event.target instanceof Node && event.target.contains(target)) update()
  }
  if (!fixed) window.addEventListener('scroll', onScroll, true)
  onCleanup(() => {
    observer.disconnect()
    window.removeEventListener('resize', update)
    window.removeEventListener('scroll', onScroll, true)
  })
}, { flush: 'post' })
function show(tabKind?: 'asset' | 'element', target?: HTMLElement, frame?: 'first_frame' | 'last_frame' | 'reference_video' | 'reference_image', sourceSlot = false) {
  if (props.elementMedia) tabKind = 'asset'
  if (target) anchor.value = target
  if (open.value && kind.value === tabKind && frameRole.value === frame) { close(); return }
  const entry = JSON.stringify([contextRevision.value, props.folderId, props.model?.versionId, props.requiredMediaType, tabKind, frame])
  const resume = !open.value && entry === lastEntry
  lastEntry = entry
  selectingSource.value = sourceSlot
  frameRole.value = frame
  if (resume) {
    restoreScroll = savedScroll
    openPicker()
    return
  }
  restoreScroll = 0
  mediaType.value = pickerMediaType.value || ''; recent.value = false
  if (tabKind === 'asset') source.value = ''
  openPicker(tabKind)
}
function switchTab(tab: 'asset' | 'element' | 'generated') {
  if (props.elementMedia && tab === 'element') return
  kind.value = tab === 'element' ? 'element' : 'asset'
  source.value = tab === 'generated' ? 'generated' : ''
  mediaType.value = pickerMediaType.value || ''; recent.value = false
  search()
}
function filterMedia(value: '' | 'image' | 'video' | 'audio' | 'recent') {
  recent.value = value === 'recent'
  mediaType.value = pickerMediaType.value || (value === 'recent' ? '' : value)
  search()
}
function isSelected(row: ReferenceCandidate) {
  row = copiedCandidates[mediaIdentity(row)] || row
  if (selectingSource.value) return !!props.sourceVersionId && row.assetVersionIds.includes(props.sourceVersionId)
  if (props.elementMedia) return row.assetVersionIds.some(id => props.selectedVersionIds?.includes(id))
  return references.value.some(item => (!frameRole.value || item.mediaRole === frameRole.value) && item.elementRevisionId === (row.elementRevisionId || null) && row.assetVersionIds.includes(item.assetVersionId))
}
function toggleCandidate(row: ReferenceCandidate) {
  if (!canSelect(row) || elementCopy.pending.value) return
  if (props.requiredMediaType && !row.allowedMediaRoles.includes('reference_' + props.requiredMediaType)) return
  if (props.elementMedia) {
    if (isSelected(row)) {
      const resolved = copiedCandidates[mediaIdentity(row)] || row
      emit('mediaDeselect', resolved.assetVersionIds.filter(id => props.selectedVersionIds?.includes(id)))
    } else void add(row)
    return
  }
  if (frameRole.value) { void add(row); return }
  if (props.linkPrompt && row.kind === 'element') { void add(row); return }
  if (!isSelected(row)) { add(row); return }
  row = copiedCandidates[mediaIdentity(row)] || row
  const matches = references.value.filter(item => item.elementRevisionId === (row.elementRevisionId || null) && row.assetVersionIds.includes(item.assetVersionId))
  if (matches.some(item => item.mediaRole === 'reference_video' && item.assetVersionId === props.sourceVersionId)) {
    studioMessage.warning('这是当前原片，请在创作栏的原片缩略图上更换或移除')
    return
  }
  if (matches.some(item => props.protectedKeys.includes(item.referenceKey))) {
    studioMessage.warning('提示词仍提及此引用，请先编辑提示词')
    return
  }
  references.value = references.value.filter(item => !matches.includes(item)).map((item, ordinal) => ({ ...item, ordinal }))
}
const categories = [
  { value: '', label: '全部', icon: IconAt },
  { value: 'character', label: '角色', icon: IconUser },
  { value: 'scene', label: '场景', icon: IconMountain },
  { value: 'prop', label: '道具', icon: IconBox },
  { value: 'other', label: '其他', icon: IconBox },
] as const
defineExpose({ show, close })
</script>

<template>
  <section class="draft-references" :class="{ 'picker-only': pickerOnly }">
    <template v-if="!pickerOnly">
    <div class="reference-heading">
      <h3>
        参考素材 <span>{{ references.length }}/200</span>
      </h3>
      <Button type="button" variant="outline" :disabled="disabled" @click="show('asset', $event.currentTarget as HTMLElement)"
        >添加素材 / 元素</Button
      >
    </div>
    <p v-if="!references.length" class="muted">
      可选择项目内有引用权限的素材或元素；保存后固定为当前版本。
    </p>
    <p v-if="revisionUpdates.error.value" role="alert">{{ revisionUpdates.error.value }}</p>
    <Button v-if="references.some(item => item.elementRevisionId)" variant="ghost" :aria-busy="revisionUpdates.loading.value" :disabled="disabled || revisionUpdates.loading.value" @click="revisionUpdates.check">{{ revisionUpdates.loading.value ? '正在检查更新' : '检查元素更新' }}</Button>
    <ul>
      <li
        v-for="(item, index) in references"
        :key="`${item.referenceKey}:${item.assetVersionId}:${item.mediaRole}`"
      >
        <ReferenceThumbnail
          v-if="['reference_image', 'reference_person', 'first_frame', 'last_frame'].includes(item.mediaRole)"
          :element-revision-id="item.elementRevisionId" :version-id="item.assetVersionId"
        />
        <span
          >{{ index + 1 }} · {{ labels[item.mediaRole] || item.mediaRole }} · 素材版本
          {{ item.assetVersionId
          }}<small v-if="item.elementRevisionId">
            · 元素修订 {{ item.elementRevisionId }}</small
          ></span
        >
        <div v-if="item.elementRevisionId && firstForKey(index) && revisionUpdates.updates.value[item.elementRevisionId]?.state === 'updated'" class="reference-upgrade">
          <p>元素已有新修订 {{ revisionUpdates.updates.value[item.elementRevisionId]?.candidate?.elementRevisionId }}，当前仍使用旧修订。</p>
          <ReferenceThumbnail v-for="id in revisionUpdates.updates.value[item.elementRevisionId]?.candidate?.assetVersionIds" :key="id" :element-revision-id="revisionUpdates.updates.value[item.elementRevisionId]?.candidate?.elementRevisionId" :version-id="id" />
          <Button variant="ghost" :disabled="disabled" @click="upgrade(item.referenceKey)">检查并升级此引用</Button>
        </div>
        <p v-if="item.elementRevisionId && firstForKey(index) && revisionUpdates.updates.value[item.elementRevisionId]?.state === 'unavailable'" class="muted">无法确认此元素的新修订是否可用，旧引用保留；保存及提交时仍会重新校验权限。</p>
        <div>
          <el-button text :disabled="disabled || index === 0" @click="move(index, -1)"
            >上移</el-button
          ><el-button
            text
            :disabled="disabled || index === references.length - 1"
            @click="move(index, 1)"
            >下移</el-button
          ><el-button
            text
            :disabled="disabled || protectedKeys.includes(item.referenceKey)"
            :data-studio-hint="
              protectedKeys.includes(item.referenceKey)
                ? '提示词仍提及此引用，请先编辑提示词'
                : '移除引用'
            "
            @click="remove(index)"
            >移除</el-button
          >
        </div>
      </li>
    </ul>
    </template>
    <!-- 触发点隐藏时跳过退场残影，避免面板在动画期间被重新定位到左上角。 -->
    <ElPopover ref="popover" :visible="open" :popper-style="disabled || previewOpen ? { visibility: 'hidden' } : {}" :virtual-ref="anchor" :append-to="appendTo" virtual-triggering placement="top-start" :width="800" :show-arrow="false" popper-class="creation-reference-popover" :popper-options="pickerOptions">
      <section class="reference-picker-panel" :style="{ maxHeight: availableHeight === undefined ? undefined : availableHeight + 'px' }" role="dialog" :aria-label="frameRole ? '选择' + pickerRoleLabel : '选择参考素材'" @keydown.esc.stop="close">
      <header class="reference-picker-tabs">
        <strong v-if="frameRole">选择{{ pickerRoleLabel }}</strong>
        <button type="button" :aria-pressed="kind !== 'element' && source !== 'generated'" @click="switchTab('asset')">项目素材</button>
        <button v-if="!elementMedia && pickerMediaType !== 'video'" type="button" :aria-pressed="kind === 'element'" @click="switchTab('element')">元素</button>
        <button type="button" :aria-pressed="kind !== 'element' && source === 'generated'" data-studio-hint="已归档到项目素材库的生成结果" @click="switchTab('generated')">生成素材</button>
        <button type="button" class="reference-picker-close" aria-label="关闭素材面板" @click="close"><IconX :size="18" /></button>
      </header>
      <div class="reference-picker-surface">
        <div class="reference-picker-filters">
          <template v-if="kind !== 'element'">
            <button :aria-pressed="recent" data-studio-hint="最近七天添加的素材" @click="filterMedia('recent')">最近</button>
            <button v-if="!pickerMediaType" :aria-pressed="!recent && !mediaType" @click="filterMedia('')">全部</button>
            <button v-if="!pickerMediaType || pickerMediaType === 'image'" :aria-pressed="mediaType === 'image'" @click="filterMedia('image')">图片</button>
            <button v-if="!pickerMediaType || pickerMediaType === 'video'" :aria-pressed="mediaType === 'video'" @click="filterMedia('video')">视频</button>
            <button v-if="source !== 'generated' && (!pickerMediaType || pickerMediaType === 'audio') && (elementMedia || model?.referenceRules.roles.reference_audio)" :aria-pressed="mediaType === 'audio'" @click="filterMedia('audio')">音频</button>
          </template>
          <ElPopover v-else trigger="click" placement="bottom-start" :width="260">
            <template #reference><button class="reference-scope-trigger" aria-label="选择元素范围"><IconAt v-if="elementScope === 'mine'" :size="20" /><IconFolder v-else :size="20" /><span>{{ elementScope === 'mine' ? '我的元素' : scopeLabel.projectName.value }}</span><IconChevronDown :size="12" /></button></template>
            <div class="reference-scope-menu"><button :aria-pressed="elementScope === 'mine'" @click="changeScope('mine')"><IconAt :size="20" />我的元素</button><button :aria-pressed="elementScope === 'project'" @click="changeScope('project')"><IconFolder :size="20" />{{ scopeLabel.projectName.value }}</button></div>
          </ElPopover>
          <ElPopover trigger="click" placement="bottom-end" :width="224" popper-class="reference-query-popover">
            <template #reference><button class="reference-sort-trigger" type="button" aria-label="排序与搜索"><IconSortDescending :size="16" />{{ kind === 'element' ? '筛选' : '排序' }}</button></template>
            <div class="reference-sort-menu">
              <ElSelect v-if="elementScope !== 'mine' || kind !== 'element'" v-model="sort" size="small" popper-class="reference-sort-options" aria-label="素材排序" @change="search"><ElOption label="最新优先" value="newest" /><ElOption label="最早优先" value="oldest" /><ElOption label="名称排序" value="name" /></ElSelect>
              <ElInput size="small" v-model="q" placeholder="搜索名称" aria-label="搜索素材或元素名称" clearable @keyup.enter="search" @clear="search" />
              <Button variant="ghost" :disabled="loading" @click="search">搜索</Button>
            </div>
          </ElPopover>
          <ElPopover v-if="kind === 'element'" trigger="click" placement="bottom-end" :width="224" popper-class="reference-query-popover"><template #reference><button aria-label="搜索元素"><IconSearch :size="17" /></button></template><ElInput size="small" v-model="q" placeholder="搜索元素名称" clearable @keyup.enter="search" @clear="search" /></ElPopover>
        </div>
        <div class="reference-picker-body" :class="{ 'has-categories': kind === 'element' }">
          <nav v-if="kind === 'element'" class="reference-categories" aria-label="元素分类">
            <button v-for="item in categories" :key="item.value" :aria-pressed="category === item.value" @click="category = item.value; search()"><component :is="item.icon" :size="17" />{{ item.label }}</button>
          </nav>
      <div ref="scrollArea" class="reference-picker-content" :class="{ 'is-empty': !loading && !error && !rows.length }" tabindex="0" aria-label="参考素材列表">
      <span v-if="elementCopy.pending.value" class="sr-only" role="status">正在复制元素到当前项目…</span>
      <p v-if="elementCopy.error.value" class="project-error" role="alert">{{ elementCopy.error.value }}</p>
      <span v-if="loading && !rows.length" class="sr-only" role="status">正在读取可引用内容…</span>
      <p v-if="newElement.error.value" class="project-error" role="alert">{{ newElement.error.value }}</p>
      <ul class="reference-candidates" :aria-busy="loading || elementCopy.pending.value">
        <li v-if="kind === 'element'"><button class="reference-new-element" :disabled="disabled || newElement.loading.value" @click="newElement.show"><span class="reference-new-element-icon"><IconPlus :size="24" /></span>新建元素</button></li>
        <li v-show="kind !== 'element' && source !== 'generated'" class="reference-upload-cell"><ReferenceUploads :key="[projectId, folderId, model?.versionId, frameRole, contextRevision].join(':')" :validate-files="validateUpload" :image-slots="gptImage ? remainingImages : undefined" :single="!!frameRole" :use-as="linkPrompt ? ('上传并用作' + (selectingSource ? sourceLabel : labels[frameRole || ''] || '参考')) : undefined" :allow-audio="!!model?.referenceRules.roles.reference_audio && !pickerMediaType" :required-media-type="mediaType === 'audio' ? 'audio' : pickerMediaType" :project-id="projectId" :folder-id="folderId ?? null" :at-capacity="!canUpload" :disabled="disabled || !open" compact @uploaded="uploaded" /></li>
        <template v-if="loading && !rows.length">
          <li v-for="slot in (kind === 'element' ? 7 : source === 'generated' ? 10 : 9)" :key="slot" aria-hidden="true">
            <Skeleton class="reference-placeholder motion-reduce:animate-none" />
          </li>
        </template>
        <li v-for="row in rows" :key="identity(row)" class="reference-candidate" :class="{ selected: isSelected(row), 'empty-element': !row.assetVersionIds.length }">
          <div class="reference-candidate-media">
            <ElTooltip popper-class="studio-hint" :content="blockedReasons.get(identity(row))" :disabled="!blockedReasons.get(identity(row))" placement="top">
            <span class="reference-choice" :tabindex="blockedReasons.get(identity(row)) ? 0 : undefined" :aria-label="blockedReasons.get(identity(row)) || undefined">
            <button type="button" class="reference-candidate-select" :aria-label="`选择引用 ${row.displayName}`" :aria-pressed="isSelected(row)" :disabled="disabled || elementCopy.pending.value || Boolean(blockedReasons.get(identity(row)))" @click="toggleCandidate(row)">
              <span v-if="row.allowedMediaRoles.includes('reference_audio')" class="reference-audio-label">
                <span class="reference-audio-name" :data-studio-hint="blockedReasons.get(identity(row)) ? undefined : row.displayName">{{ row.displayName }}</span>
              </span>
              <ReferenceThumbnail :element-revision-id="row.elementRevisionId" v-else-if="row.primaryAssetVersionId || row.assetVersionIds[0]" :version-id="row.primaryAssetVersionId || row.assetVersionIds[0]!" :alt="row.displayName" :allow-original="row.allowedMediaRoles.includes('reference_image') && Number(row.byteSize || 0) > 0 && Number(row.byteSize) <= 20 * 1024 * 1024" fill passive />
              <span v-if="!row.assetVersionIds.length" class="reference-no-image">暂无元素素材</span>
              <PortraitBadge v-if="row.kind === 'asset' ? (portraitSetting.pending.get(row.id) ?? row.isFictionalPerson) : row.isFictionalPerson" />
              <span class="reference-candidate-check"><IconCheck v-if="isSelected(row)" :size="16" /></span>
            </button>
            </span>
            </ElTooltip>
            <ReferenceAudioSample v-if="row.allowedMediaRoles.includes('reference_audio') && row.assetVersionIds.length"
              v-model="listening" :row="row" :key="row.assetVersionIds[0]" />
            <button v-if="row.allowedMediaRoles.includes('reference_video')" type="button" class="reference-video-mark"
              :aria-label="'播放预览 ' + row.displayName" @click="openPreview(row)"><IconPlayerPlay :size="28" /></button>
            <div v-if="row.assetVersionIds.length" class="reference-candidate-tools">
              <button v-if="row.kind === 'element' || !row.allowedMediaRoles.includes('reference_audio')" type="button" :aria-label="`预览 ${row.displayName}`" data-studio-hint="预览" @click="openPreview(row)"><IconMaximize :size="16" /></button>
              <button v-if="row.kind === 'asset' && row.allowedMediaRoles.includes('reference_image')" type="button" :aria-label="`裁剪 ${row.displayName}`" data-studio-hint="裁剪后新增素材" :disabled="disabled" @click="showCrop(row)"><IconCrop :size="16" /></button>
              <button v-if="portraitShortcut(row)" type="button" class="portrait-toggle"
                :aria-label="`虚拟人物 ${row.displayName}`" :aria-pressed="!!row.isFictionalPerson"
                :data-studio-hint="row.isFictionalPerson ? '取消虚拟人物标记' : '标记为虚拟人物（仅限虚构角色，真人实拍请勿标记）'"
                :disabled="disabled || !row.allowedActions?.includes('asset:edit') || portraitSetting.pending.has(row.id)"
                @click="applyPortrait(row, !row.isFictionalPerson)"><IconUser :size="16" /></button>
              <ElPopover v-else-if="row.kind === 'element' || (!elementMedia && model && options(row).length > 1)" trigger="click" placement="right" :width="260" :show-arrow="false">
                <template #reference><button type="button" :aria-label="`引用设置 ${row.displayName}`" data-studio-hint="选择引用用途"><IconAdjustments :size="16" /></button></template>
                <div class="reference-purpose">
                <strong class="reference-purpose-title" :data-studio-hint="row.displayName">{{ row.displayName }}</strong>
                <span v-if="row.kind === 'element'" class="reference-candidate-alias" :data-studio-hint="row.alias || ''">@{{ row.alias }}</span>
                <fieldset>
                  <legend>引用用途</legend>
                  <label v-for="role in options(row)" :key="role">
                    <input type="radio" :name="`purpose-${identity(row)}`" :checked="selectedRole(row) === role" :disabled="disabled" @change="roles[identity(row)] = role" />
                    <span>{{ labels[role] || role }}<small v-if="roleHints[role]">{{ roleHints[role] }}</small></span>
                  </label>
                </fieldset>
                <div v-if="row.kind === 'element' && ['reference_image', 'reference_person'].includes(selectedRole(row) || compatibleReferenceRoles(row, model)[0] || '')" class="reference-media-options">
                  <ElTooltip popper-class="studio-hint" v-for="id in row.assetVersionIds" :key="id" :content="elementMediaIssue(row, id)" :disabled="!elementMediaIssue(row, id)">
                    <label :tabindex="elementMediaIssue(row, id) ? 0 : undefined"><input type="checkbox" :checked="selectedMedia(row).includes(id)" :disabled="disabled || Boolean(elementMediaIssue(row, id))" :aria-label="`选择素材版本 ${id}`" @change="toggleMedia(row, id, ($event.target as HTMLInputElement).checked)" /><ReferenceThumbnail :element-revision-id="row.elementRevisionId" :version-id="id" /><span>{{ id === row.primaryAssetVersionId ? '主图' : '附图' }}</span></label>
                  </ElTooltip>
                </div>
                <Button :disabled="disabled || !options(row).length" @click="add(row)">加入引用</Button>
                </div>
              </ElPopover>
              <button v-if="row.kind === 'asset' && row.allowedActions?.includes('asset:remove')" type="button" :aria-label="`删除素材 ${row.displayName}`" data-studio-hint="将原素材移入回收站" :disabled="disabled || deletion.checking.value || deletion.actions.actionsLocked.value" @click="deletion.remove(row)"><IconTrash :size="16" /></button>
            </div>
          </div>
          <ElTooltip popper-class="studio-hint" v-if="row.kind === 'element'" placement="top" trigger="focus">
            <template #content>
              <div class="reference-element-details">
                <span>{{ categories.find(item => item.value === row.category)?.label || '元素' }} · {{ row.displayName }}</span>
                <span v-if="row.alias">@{{ row.alias }}</span>
              </div>
            </template>
            <span class="reference-candidate-name" tabindex="0">{{ row.displayName }}</span>
          </ElTooltip>
        </li>
      </ul>
      <p v-if="error && !rows.length" class="project-error" role="alert">{{ error }} <button type="button" @click="search()">重试</button></p>
      <EmptyState v-if="!loading && !error && !rows.length" compact>暂无可引用的匹配内容。</EmptyState>
      <span v-if="loading && rows.length" class="sr-only" role="status">正在加载更多素材…</span>
      <p v-else-if="error && rows.length" class="project-error" role="alert">{{ error }} <button type="button" @click="loadMore()">重试</button></p>
      <div v-else-if="open && page * 12 < total" ref="nextPageMarker" class="next-page-marker" aria-hidden="true" />
      </div>
        </div>
      </div>
      </section>
    </ElPopover>
    <ElDialog :model-value="deleteNoticeOpen" :title="deletion.actions.lifecycleUncertain.value ? '删除结果待确认' : '无法删除素材'" width="min(400px, 92vw)" class="reference-delete-notice" append-to-body :close-on-click-modal="false" :close-on-press-escape="!deletion.actions.lifecycleUncertain.value" :show-close="!deletion.actions.lifecycleUncertain.value" :before-close="closeDeleteNotice">
      <p role="alert">{{ deletion.error.value || deletion.actions.error.value || '请求已发送，正在确认删除结果。' }}</p>
      <template #footer>
        <Button v-if="deletion.actions.lifecycleUncertain.value" :disabled="deletion.actions.pending.value" @click="deletion.actions.retryLifecycle">{{ deletion.actions.pending.value ? '确认中…' : '重试确认' }}</Button>
        <Button v-else variant="outline" @click="closeDeleteNotice">知道了</Button>
      </template>
    </ElDialog>
    <ReferenceCropDialog v-if="cropSource" :candidate="cropSource" :project-id="projectId" :folder-id="folderId ?? null" :visible="open && !disabled" @close="cropSource = null" @saved="cropped" />
    <Teleport to="body"><ElementEditor v-if="newElement.open.value" :project-id="projectId" :element-id="null" :actions="newElement.actions.value" :visible="open" @close="newElement.open.value = false" @saved="newElement.open.value = false; search(); emit('uploaded')" /></Teleport>
    <ElementImageLightbox v-if="preview.candidate.value" picker :url="preview.url.value" :error="preview.error.value"
      :download-disabled="!canDownload || previewDownload.pending.value || previewDownload.resolving.value"
      @download="downloadPreview" @close="preview.close" />
    <ReferenceDetailDialog v-if="videoPreview.candidate.value" picker :can-download="canDownload"
      :item="{ assetVersionId: videoPreview.candidate.value.assetVersionIds[0]!, elementRevisionId: null }"
      :detail="videoPreview.detail.value" :url="videoPreview.url.value" :loading="videoPreview.loading.value"
      :error="videoPreview.error.value" @close="videoPreview.close" @retry="videoPreview.show(videoPreview.candidate.value!)" />
    <ElementDetailDialog v-if="elementPreview" nested :row="elementPreview" :initial-version="elementPreview.primaryAssetVersionId ?? undefined"
      :actions="!elementMedia && !isSelected(elementPreview) && !blockedReasons.get(identity(elementPreview)) ? actions ?? [] : []"
      @close="elementPreview = undefined" @use="usePreviewElement" @edit="editing = elementPreview; elementPreview = undefined" />
    <Teleport to="body"><ElementEditor v-if="editing" visible :project-id="editing.projectId" :element-id="editing.id"
      :actions="editing.projectId === projectId ? actions ?? [] : []"
      @close="editing = undefined" @saved="editing = undefined; search(); emit('uploaded')" /></Teleport>
  </section>
</template>
<style>
.reference-query-popover.el-popover.el-popper { padding:8px; font-size:12px; }
.reference-query-popover :is(.el-input__wrapper, .el-select__wrapper, .ui-button) { height:28px; min-height:28px; padding:0 8px; font-size:12px; }
.reference-query-popover :is(.el-input__inner, .el-select__placeholder) { font-size:12px; }
.reference-sort-options .el-select-dropdown__item { height:28px; line-height:28px; font-size:12px; }
.reference-delete-confirm.el-message-box, .reference-delete-notice.el-dialog { padding: 20px; border: 1px solid var(--border); border-radius: 20px; background: var(--surface); color: var(--foreground); }
.reference-delete-confirm .el-message-box__title, .reference-delete-notice .el-dialog__title { color: var(--foreground); font-size: 18px; font-weight: 600; }
.reference-delete-confirm .el-message-box__message, .reference-delete-notice p { color: var(--muted-foreground); font-size: 14px; line-height: 1.6; }
.reference-delete-notice p { margin: 8px 0; }
.reference-delete-confirm .el-message-box__btns { padding-top: 16px; gap: 8px; }
.reference-delete-confirm .el-button, .reference-delete-notice .ui-button { height: 36px; padding: 0 18px; border-radius: 10px; }
.reference-delete-confirm .reference-delete-danger { background: var(--el-color-danger); border-color: var(--el-color-danger); color: #fff; }
.creation-reference-popover.el-popover { --picker-shell:#f0f1ef; --picker-surface:#fafaf9; --picker-tile:#e8e9e7; --picker-line:#dedfdd; --picker-muted:#777b76; padding:0; max-width:calc(100vw - 24px); border-radius:24px 24px 20px 20px; background:var(--picker-shell); color:var(--foreground); border:0; box-shadow:0 3px 0 var(--picker-shell),0 16px 48px #0003; }
.dark .creation-reference-popover.el-popover { --picker-shell:#1d1f20; --picker-surface:#262829; --picker-tile:#303233; --picker-line:#363839; --picker-muted:#909192; }
</style>
<style scoped>
.reference-purpose { display: grid; gap: 8px; font-size: 12px; }
.reference-purpose-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px; }
.reference-purpose fieldset { display: grid; gap: 2px; min-width: 0; margin: 0; padding: 0; border: 0; }
.reference-purpose legend, .reference-purpose small { color: var(--muted-foreground); font-size: 12px; }
.reference-purpose label { display: flex; align-items: baseline; gap: 8px; padding: 6px; border-radius: 6px; cursor: pointer; }
.reference-purpose label:hover, .reference-purpose label:focus-within { background: var(--surface-hover); }
.reference-purpose input[type=radio] { accent-color: var(--primary); }
.reference-purpose small { display: block; line-height: 1.5; }
.reference-new-element { font-weight:600; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; width: 100%; aspect-ratio: 1; border: 1px dashed var(--border); border-radius: 12px; color: var(--foreground); background: var(--picker-tile); cursor: pointer; }
.reference-new-element-icon { display:grid; place-items:center; width:44px; height:44px; border-radius:50%; border:1px solid var(--picker-muted); background:radial-gradient(circle at 50% 25%, var(--picker-muted), var(--picker-tile)); box-shadow:inset 0 0 5px #fff3; }
.reference-scope-trigger { display:flex; align-items:center; gap:8px; max-width:70%; }
.reference-scope-trigger span { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.reference-scope-menu { display:grid; gap:2px; }
.reference-scope-menu button { display:flex; align-items:center; gap:8px; padding:6px 9px; min-height:32px; font-size:13px; border:0; border-radius:7px; text-align:left; color:var(--foreground); background:transparent; cursor:pointer; }
.reference-scope-menu button:is(:hover,:focus-visible,[aria-pressed="true"]) { background:var(--studio-highlight); }
.reference-candidate-alias { display:block; margin:4px 8px 0; font-size:12px; font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.reference-no-image { color:var(--picker-muted); font-size:12px; }
.reference-audio-label { position:absolute; inset:10px 34px auto 9px; text-align:left; }
.reference-candidate-media:has(.reference-audio-label) .reference-candidate-check { top:auto; bottom:10px; }
.reference-audio-name { display:block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--foreground); font-size:12px; }
.empty-element .reference-candidate-name, .empty-element .reference-candidate-alias { opacity:.4; }
.reference-picker-panel { overflow: auto; overscroll-behavior: contain; height: min(598px, 70dvh); display: flex; flex-direction: column; font-size:12px; }
.reference-picker-tabs { display: flex; align-items: center; gap: 4px; padding: 12px; flex-shrink: 0; }
.reference-picker-tabs button { height:32px; padding: 0 13px; border: 0; border-radius: 999px; background: transparent; color: var(--picker-muted); cursor: pointer; font-size:12px; font-weight: 600; }
.reference-picker-tabs button[aria-pressed="true"] { color: var(--background); background: var(--foreground); }
.reference-picker-tabs .reference-picker-close { display: grid; place-items: center; margin-left: auto; width:32px; padding: 8px; background: var(--picker-surface); color:var(--foreground); }
.reference-picker-surface { display: flex; flex: 1; flex-direction: column; min-height: 0; margin: 0 4px 4px; background: var(--picker-surface); border-radius: 18px; overflow: hidden; }
.reference-picker-filters { display: flex; align-items: center; gap: 4px; height:49px; padding: 8px 10px; border-bottom: 1px solid var(--picker-shell); flex-shrink: 0; }
.reference-picker-filters > button { height:32px; border: 0; border-radius: 999px; padding: 7px 12px; background: transparent; color: var(--picker-muted); cursor: pointer; font-size:12px; font-weight:600; }
.reference-picker-filters > button[aria-pressed="true"] { background: var(--picker-tile); color: var(--foreground); box-shadow: inset 0 0 0 1px var(--picker-line); }
.reference-picker-filters .reference-sort-trigger { margin-left:auto; display:flex; align-items:center; gap:7px; font-size:12px; }
.reference-sort-menu { display:grid; gap:6px; }
.reference-sort { width: 120px; margin-left: auto; }
.reference-query { width: 140px; }
.reference-picker-body { display: grid; grid-template-columns: minmax(0, 1fr); min-height: 0; flex: 1; }
.reference-picker-body.has-categories { grid-template-columns: 160px minmax(0, 1fr); }
.reference-categories { padding: 12px 8px; }
.reference-categories button { display: flex; width: 100%; align-items: center; gap: 10px; padding: 7px 8px; border: 0; border-radius: 8px; color: var(--foreground); background: transparent; cursor: pointer; text-align: left; }
.reference-categories button[aria-pressed="true"] { background: var(--picker-tile); }
.next-page-marker { height: 1px; }
.reference-placeholder { aspect-ratio: 1; border-radius: 11px; background: var(--picker-tile); }
.reference-picker-content { overflow: auto; scrollbar-gutter: stable; overscroll-behavior: contain; padding: 14px; min-height: 0; }
.reference-candidates { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 16px 12px; margin: 0; }
.has-categories .reference-candidates { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.reference-candidates li { display: block; min-width: 0; padding: 0; border: 0; }
.reference-candidate-media { position: relative; aspect-ratio: 1; border-radius: 11px; background: var(--picker-tile); }
.reference-candidate-media :deep(.reference-thumbnail) { background:var(--picker-tile); }
.reference-choice { display:block; width:100%; height:100%; border-radius:inherit; }
.reference-choice > :disabled { pointer-events:none; }
.reference-candidate-select { display: block; width: 100%; height: 100%; padding: 0; border: 1px solid transparent; border-radius: inherit; background: transparent; color: var(--foreground); cursor: pointer; overflow: hidden; }
.reference-candidate.selected .reference-candidate-media { outline:1.5px solid var(--primary); outline-offset:2px; }
.reference-candidate.selected :deep(.reference-thumbnail img) { filter:brightness(.65); }
.reference-candidate-check { position: absolute; top: 10px; left: 10px; display: grid; place-items: center; width: 20px; height: 20px; border: 1px solid var(--border); border-radius: 6px; opacity: 0; background: var(--surface); }
.reference-candidate.selected .reference-candidate-check { opacity: 1; background: var(--primary); color: var(--primary-foreground); border-color: var(--primary); }
.reference-candidate:hover .reference-candidate-check, .reference-candidate:focus-within .reference-candidate-check { opacity: 1; }
.reference-candidate-tools { position: absolute; top: 8px; right: 8px; display: flex; flex-direction: column; gap: 4px; opacity: 0; }
.reference-candidate:hover .reference-candidate-tools, .reference-candidate:focus-within .reference-candidate-tools { opacity: 1; }
.reference-candidate-tools > button.portrait-toggle[aria-pressed="true"] { background: var(--primary); color: var(--primary-foreground); }
.reference-candidate-tools > :deep(button) { display: grid; place-items: center; box-sizing: border-box; width: 24px; height: 24px; padding: 0; border: 0; border-radius: 50%; background: var(--picker-surface); color: var(--foreground); cursor: pointer; }
.reference-element-details { display:grid; gap:2px; max-width:min(260px, 80vw); overflow-wrap:anywhere; }
.reference-candidate-name:focus-visible { outline:2px solid var(--primary); outline-offset:1px; border-radius:3px; }
.reference-candidate-name { display: block; margin: 4px 6px 0; font-size: 12px; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--muted-foreground); }
.reference-video-mark { position:absolute; left:50%; top:50%; transform:translate(-50%,-50%); color:white; filter:drop-shadow(0 1px 3px #000); cursor:pointer; display:grid; place-items:center; width:38px; height:38px; border:0; border-radius:50%; background:transparent; }
.reference-video-mark:is(:hover,:focus-visible) { background:#0006; }
.reference-picker-content > .project-error { padding: 8px; margin: 0 0 8px; }
.reference-picker-content.is-empty { display: flex; flex-direction: column; }
.reference-picker-panel button:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
.reference-picker-panel button:disabled { cursor: not-allowed; opacity: .45; }
@media (max-width: 640px) {
  .reference-candidates, .has-categories .reference-candidates { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .reference-picker-body.has-categories { grid-template-columns: 100px minmax(0, 1fr); }
  .reference-picker-filters { flex-wrap: wrap; }
  .reference-query { flex: 1; }
}

.draft-references {
  margin: 16px 0;
  border-top: 1px solid var(--border);
  padding-top: 16px;
}
.draft-references.picker-only { margin:0; padding:0; border:0; }
.reference-heading,
.reference-search {
  display: flex;
  align-items: center;
  gap: 12px;
  justify-content: space-between;
}
.reference-heading h3 {
  font-size: 14px;
}
.reference-upgrade {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--muted);
}
.reference-media-options {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.reference-media-options label {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 12px;
  overflow-wrap: anywhere;
}
.reference-media-options input { accent-color: var(--primary); }
.reference-upgrade p {
  width: 100%;
  margin: 0;
  overflow-wrap: anywhere;
}
.reference-heading span {
  color: var(--muted-foreground);
}
ul {
  list-style: none;
  padding: 0;
}
li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border);
}
.reference-search .el-select {
  width: 120px;
  flex-shrink: 0;
}
.reference-search > button {
  flex-shrink: 0;
  white-space: nowrap;
}
.reference-candidates .el-select {
  width: 130px;
  flex-shrink: 0;
}
.reference-candidates li > div:first-child {
  flex: 1 0 100%;
  min-width: 0;
  overflow-wrap: anywhere;
}
@media (max-width: 600px) {
  li {
    flex-wrap: wrap;
  }
  .reference-search {
    flex-wrap: wrap;
  }
}
</style>
