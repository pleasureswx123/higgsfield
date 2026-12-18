<script setup lang="ts">
import { pinLeavingCard } from '@/utils/galleryMotion'
import { studioMessage } from '@/utils/studioMessage'
import LoadFailure from '@/components/shared/LoadFailure.vue'
import { useBatchFeedback, useRefreshFeedback } from '@/composables/useStudioFeedback'
import PortraitBadge from './PortraitBadge.vue'
import LoadingState from '@/components/shared/LoadingState.vue'
import { useAssetQuickActions } from '@/composables/useAssetQuickActions'
import { IconMusic, IconClipboard, IconLink, IconPlayerSkipBack, IconPlayerSkipForward } from '@tabler/icons-vue'
import type { GenerationSummary } from '@/api/generations'
import { galleryGenerations } from '@/utils/generationFeedback'
import GalleryGenerationCard from './GalleryGenerationCard.vue'
import GenerationDetail from './GenerationDetail.vue'
import SampleFinalControls from './SampleFinalControls.vue'
import AssetGenerationInfo from './AssetGenerationInfo.vue'
import AssetLibraryControls, { type AssetFilterValues } from './AssetLibraryControls.vue'
import { useIntersectionObserver, useResizeObserver, refDebounced } from '@vueuse/core'
import { useRoute, useRouter } from 'vue-router'
import FolderIcon from './FolderIcon.vue'
import { useAssetLocation } from '@/composables/useAssetLocation'
import { useAssetBatchStatus } from '@/composables/useAssetBatchStatus'
import { assetStatuses, assetStatus } from '@/utils/assetStatus'
import AssetHoverVideo from './AssetHoverVideo.vue'
import ElementEditor from './ElementEditor.vue'
import AssetElementTarget from './AssetElementTarget.vue'
import ElementDetailDialog from './ElementDetailDialog.vue'
import type { ElementRecord, ElementDetail } from '@/api/elements'
import { DropdownMenuItem } from '@/components/ui/dropdown-menu'
import AssetCardMenu from './AssetCardMenu.vue'
import DialogHeading from '@/components/shared/DialogHeading.vue'
import { ref, toRef, watch, computed } from 'vue'
import {
  ElDialog,
  ElPopover,
  ElInput,
  ElForm,
  ElFormItem,
  ElCheckbox,
} from 'element-plus'
import { IconArrowBackUp, IconUser, IconZoomIn, IconZoomOut, IconLoader2, IconInfoCircle, IconMessageCircle, IconMinimize, IconX, IconChevronRight, IconCircleDotted, IconMaximize, IconCheckbox, IconAt, IconPencil, IconFolderSymlink, IconFolderPlus, IconTrash, IconDownload, IconCloud, IconSparkles, IconEye, IconPhoto, IconMovie, IconUpload, IconFileText, IconDots, IconSearch } from '@tabler/icons-vue'
import { assetAccept, fileTypeLabel } from '@/utils/assetFormats'
import { useCardGenerationCopy } from '@/composables/useAssetGenerationCopy'
import { useVideoAssetMenu, type UsePreviewAsset } from '@/composables/useVideoAssetMenu'
import { useAssetPortrait } from '@/composables/useAssetPortrait'
import { readAssetVersion, type Asset, type VideoOrigin } from '@/api/assets'
import Button from '@/components/ui/Button.vue'
import { useAssetPreviewRoute } from '@/composables/useAssetPreviewRoute'
import { useAssetLibrary } from '@/composables/useAssetLibrary'
import { useAssetArrivalHighlights } from '@/composables/useAssetArrivalHighlights'
import { useAssetUploads } from '@/composables/useAssetUploads'
import { useAssetActions } from '@/composables/useAssetActions'
import { useContentSelection } from '@/composables/useContentSelection'
import { useAssetBatchDownload } from '@/composables/useAssetBatchDownload'
import { useAssetBatchDelete } from '@/composables/useAssetBatchDelete'
import AssetUploadPanel from './AssetUploadPanel.vue'
import ReferenceThumbnail from './ReferenceThumbnail.vue'
import MediaComments from './MediaComments.vue'
import VideoPreviewControls from './VideoPreviewControls.vue'
import { usePreviewFullscreen } from '@/composables/usePreviewFullscreen'
import type { MediaComment } from '@/api/comments'
import LibraryViewPreference from './LibraryViewPreference.vue'
import AssetPdfPreview from './AssetPdfPreview.vue'
import DirectoryMoveDialog from './DirectoryMoveDialog.vue'
const mover = ref<InstanceType<typeof DirectoryMoveDialog>>()
const copier = ref<InstanceType<typeof DirectoryMoveDialog>>()
const elementSource = ref<Asset | null>(null)
const assignSource = ref<Asset>()
function assigned(detail: Pick<ElementDetail, 'element' | 'currentRevision'>) {
  const asset = assignSource.value
  assignSource.value = undefined
  if (!asset) return
  if (detail.element.projectId === props.projectId) {
    updateLink(detail)
    void refreshContents()
  }
  const kind = { image: '图片', video: '视频', audio: '音频', document: '素材' }[asset.mediaType]
  studioMessage.success(kind + '已分配给元素 @' + detail.element.alias)
}
type LinkedElement = NonNullable<Asset['linkedElements']>[number]
const linked = ref<LinkedElement>()
const editingLink = ref<string>()
function showLink(link: LinkedElement) {
  previewPlayer.value?.pause()
  linked.value = link
}
function updateLink(detail: Pick<ElementDetail, 'element' | 'currentRevision'>) {
  const asset = selected.value
  if (!asset) return
  const links = (asset.linkedElements || []).filter(item => item.id !== detail.element.id)
  const media = detail.currentRevision.media.find(item => item.assetVersionId === asset.currentVersionId)
  if (media) {
    const { id, name, alias } = detail.element
    links.unshift({ id, name, alias, versionId: media.assetVersionId })
  }
  asset.linkedElements = links
}
function savedLink(detail?: ElementDetail) {
  editingLink.value = undefined
  if (detail) {
    updateLink(detail)
    studioMessage.success('元素已保存')
  }
}
async function useLinked(item: ElementRecord) {
  if (comments.value && !(await comments.value.confirmLeave())) return
  emit('useElements', [item], () => { linked.value = undefined; void closePreview() })
}
function createdElement(detail?: ElementDetail) {
  elementSource.value = null
  if (!detail) return
  updateLink(detail)
  const origin = locationRoute.fullPath
  studioMessage.success('元素已创建', { label: '查看元素', run: async () => {
    if (locationRoute.fullPath !== origin || props.visible === false || elementSource.value || editingLink.value) return
    const { id, name, alias } = detail.element
    const media = detail.currentRevision.media
    showLink({ id, name, alias, versionId: (media.find(item => item.isPrimary) ?? media[0])?.assetVersionId ?? '' })
  } })
}
const canCreateElement = computed(() => props.projectActions?.includes('element:create') && props.projectActions?.includes('asset:reference'))
const canMoveSelection = computed(() => props.canMove && selection.selected.value.every(id =>
  rows.value.some(entry => entry.asset.id === id && entry.asset.allowedActions?.includes('asset:edit'))))
const canCopy = computed(() => props.canMove &&
  ['asset:read', 'asset:create', 'asset:reference'].every(code => props.projectActions?.includes(code)))
import type { LibraryViewSettings, FolderViewSettings } from '@/api/viewPreferences'
import { groupContentByDate, contentCardWidth, galleryCardWidths } from '@/utils/contentView'
const commentCanvasHost = ref<HTMLElement>()
const previewPlayer = ref<HTMLVideoElement>()
const previewTimecode = ref(false)
const playbackTime = ref(0), playbackDuration = ref(0), playbackPlaying = ref(false)
const videoComments = ref<MediaComment[]>([])
function syncPlayback() {
  const player = previewPlayer.value
  playbackTime.value = player?.currentTime || 0
  playbackDuration.value = Number.isFinite(player?.duration) ? player!.duration : 0
  playbackPlaying.value = !!player && !player.paused
}
function seekPlayback(time: number) {
  if (!previewPlayer.value) return
  previewPlayer.value.pause()
  previewPlayer.value.currentTime = Math.min(playbackDuration.value, Math.max(0, time))
  syncPlayback()
}
function selectVideoComment(id: string) {
  previewTab.value = 'comments'
  comments.value?.selectVideoComment(id)
}
const comments = ref<InstanceType<typeof MediaComments>>()
async function closeMediaPreview() {
  if (comments.value && !(await comments.value.confirmLeave())) return
  await restorePreviewFullscreen()
  closePreview()
}
import { formatProjectDate } from '@/utils/projects'
import '@/styles/assets.css'
const props = defineProps<{
  projectActions?: string[]
  compact?: boolean
  projectId: string
  visible?: boolean
  folderId: string | null
  canUpload: boolean
  canDownload: boolean
  canMove: boolean
  canGenerate?: boolean
  useAsset?: UsePreviewAsset
  refreshKey: number
  generations: GenerationSummary[]
  folderSettings: FolderViewSettings
}>()
const emit = defineEmits<{ useElements: [items: ElementRecord[], completed: () => void]; restoreFolders: [settings: FolderViewSettings]; create: []; selectionChange: [count: number]; contentsChanged: []; emptyChange: [state: { folderId: string | null; empty: boolean }] }>()
const {
  rows,
  total,
  page,
  hasMore,
  loadMore,
  loadingMore,
  moreError,
  search,
  creatorId,
  creators,
  fileType,
  dates,
  includeDescendants,
  activity,
  loading,
  error,
  refresh,
  filter,
  clearFilter,
  lastViewedId,
  selected,
  mediaUrl,
  documentSections,
  pdfBlob,
  mediaError,
  mediaLoading,
  openMedia: loadMedia,
  closePreview: clearPreview,
} = useAssetLibrary(props.projectId, toRef(props, 'folderId'), () => props.visible !== false)
const arrivals = useAssetArrivalHighlights(() => rows.value,
  () => JSON.stringify([props.projectId, props.folderId, props.visible, page.value, search.value, fileType.value, dates.value, includeDescendants.value, activity.value]), refresh, () => !loading.value && !error.value)
const { openPreview: openMedia, closePreview } = useAssetPreviewRoute(
  props.projectId, () => props.visible !== false, loadMedia, clearPreview,
  message => { error.value = message }, () => props.folderId,
)
function stageLabel(origin?: VideoOrigin | null) {
  const label = origin?.videoStage === 'sample' ? '样片' : origin?.videoStage === 'final' ? '成片' : ''
  return label && [label, origin?.resolution === '4k' ? '4K' : origin?.resolution].filter(Boolean).join(' · ')
}
const progressJob = ref<string>()
async function openVersion(id: string) {
  if (comments.value && !(await comments.value.confirmLeave())) return
  await locationRouter.push({ query: { ...locationRoute.query, asset: undefined, assetVersion: id } })
}
async function openProgress(id: string) {
  if (comments.value && !(await comments.value.confirmLeave())) return
  await closePreview()
  progressJob.value = id
}
const previewDownloadIds = ref<string[]>([])
const delayedMediaLoading = refDebounced(mediaLoading, 300)
const previewDownload = useAssetBatchDownload(() => selected.value ? [selected.value] : [], previewDownloadIds, () => props.visible !== false && props.canDownload && !!selected.value)
function downloadPreview() {
  if (!selected.value) return
  previewDownloadIds.value = [selected.value.id]
  void previewDownload.download()
}
const videoMenuOpen = ref(false)
const canReference = computed(() => Boolean(props.visible !== false && props.canGenerate && props.useAsset &&
  props.projectActions?.includes('asset:reference')))
const imageMenu = useVideoAssetMenu(() => props.projectId, () => canReference.value &&
  rows.value.some(entry => entry.asset.mediaType === 'image'), 'image')
const videoMenu = useVideoAssetMenu(() => props.projectId, () => canReference.value &&
  (rows.value.some(entry => entry.asset.mediaType !== 'document') || videoMenuOpen.value))
const cardCopy = useCardGenerationCopy(() => JSON.stringify([props.projectId, props.folderId, props.visible]))
async function reopenGeneration(asset: Asset) {
  try {
    await cardCopy.load(asset.currentVersionId)
  } catch (cause) {
    studioMessage.error(cause instanceof Error ? cause.message : '原任务载入失败，请重试。')
  }
}
function creationActions(asset: Asset) {
  if (!canReference.value) return []
  const actions: { label: string; kind: 'image' | 'video'; action?: 'edit' | 'extend' }[] = []
  if (videoMenu.referenceFor(asset)) {
    const label = asset.mediaType === 'audio' ? '用作参考音频' : asset.mediaType === 'video' ? '用作参考视频' : '用于视频创作'
    actions.push({ label, kind: 'video' })
  }
  if (asset.mediaType === 'image') {
    if (imageMenu.referenceFor(asset)) actions.push({ label: '用于图片创作', kind: 'image' })
    if (imageMenu.modelFor()) actions.push({ label: '编辑此图片', kind: 'image', action: 'edit' })
  }
  if (asset.mediaType === 'video') {
    if (videoMenu.modelFor('edit')) actions.push({ label: '编辑此视频', kind: 'video', action: 'edit' })
    if (videoMenu.modelFor('extend')) actions.push({ label: '延长此视频', kind: 'video', action: 'extend' })
  }
  return actions
}
async function sendAssetToComposer(asset: Asset, kind: 'image' | 'video', action?: 'edit' | 'extend') {
  try {
    if (!props.useAsset) throw new Error('创作栏尚未就绪，请稍后再试。')
    const source = asset.mediaType === 'video' ? (await readAssetVersion(asset.currentVersionId, new AbortController().signal)).data : asset
    const menu = kind === 'image' ? imageMenu : videoMenu
    props.useAsset(source, kind, action, action ? menu.modelFor(action) : menu.referenceFor(source))
    return true
  } catch (cause) {
    studioMessage.error(cause instanceof Error ? cause.message : '素材带入失败，请重试。')
    return false
  }
}
async function usePreview(kind: 'image' | 'video', action?: 'edit' | 'extend') {
  const asset = selected.value
  if (!asset || !props.canGenerate || !props.projectActions?.includes('asset:reference')) return
  if (comments.value && !(await comments.value.confirmLeave())) return
  if (selected.value !== asset) return
  if (!await sendAssetToComposer(asset, kind, action)) return
  videoMenuOpen.value = false
  await restorePreviewFullscreen()
  await closePreview()
}
async function deletePreview() {
  if (!selected.value || (comments.value && !(await comments.value.confirmLeave()))) return
  await removeAsset(selected.value)
}
const previewTab = ref<'info' | 'comments'>('info')
const { expanded: previewExpanded, toggle: togglePreviewFullscreen, restore: restorePreviewFullscreen } = usePreviewFullscreen(() => commentCanvasHost.value?.closest<HTMLElement>('.asset-preview-dialog'))
// 按钮、Esc 或浏览器退出全屏均保留未提交标注的可见入口。
watch(previewExpanded, (expanded, wasExpanded) => {
  if (wasExpanded && !expanded && comments.value?.hasAnnotationDraft) previewTab.value = 'comments'
})
const fullscreenImageScale = ref(1)
const imageFitScale = ref(1)
const imageScaleMax = computed(() => Math.max(3, 1 / imageFitScale.value))
const imageScaleMin = computed(() => Math.min(0.4, 1 / imageFitScale.value))
const imageScaleLabel = computed(() => `${Math.round(fullscreenImageScale.value * imageFitScale.value * 100)}%`)
function measureImageFit() {
  const stage = commentCanvasHost.value
  const img = stage?.querySelector<HTMLImageElement>('img.asset-media')
  if (!stage || !img?.naturalWidth || !img.naturalHeight) return
  imageFitScale.value = Math.min(stage.clientWidth / img.naturalWidth, stage.clientHeight / img.naturalHeight) || 1
  setImageOffset(imageOffset.value.x, imageOffset.value.y)
}
useResizeObserver(commentCanvasHost, measureImageFit)
const imageDragging = ref(false)
const imageOffset = ref({ x: 0, y: 0 })
let imageDrag: { pointerId: number; x: number; y: number; left: number; top: number; target: HTMLElement } | undefined
function stopImageDrag() {
  if (imageDrag?.target.hasPointerCapture(imageDrag.pointerId)) imageDrag.target.releasePointerCapture(imageDrag.pointerId)
  imageDrag = undefined
  imageDragging.value = false
}
function startImageDrag(event: PointerEvent) {
  if (!previewExpanded.value || fullscreenImageScale.value <= 1 || event.button !== 0) return
  const target = commentCanvasHost.value
  if (!target) return
  event.preventDefault()
  target.setPointerCapture(event.pointerId)
  imageDrag = { pointerId: event.pointerId, x: event.clientX, y: event.clientY, left: imageOffset.value.x, top: imageOffset.value.y, target }
  imageDragging.value = true
}
function moveImageDrag(event: PointerEvent) {
  if (!imageDrag || event.pointerId !== imageDrag.pointerId) return
  setImageOffset(imageDrag.left + event.clientX - imageDrag.x, imageDrag.top + event.clientY - imageDrag.y)
}
function setImageOffset(x: number, y: number) {
  const stage = commentCanvasHost.value
  const img = stage?.querySelector<HTMLImageElement>('img.asset-media')
  if (!stage || !img?.naturalWidth || !img.naturalHeight) { imageOffset.value = { x: 0, y: 0 }; return }
  const fit = Math.min(stage.clientWidth / img.naturalWidth, stage.clientHeight / img.naturalHeight)
  const limitX = Math.max(0, (img.naturalWidth * fit * fullscreenImageScale.value - stage.clientWidth) / 2)
  const limitY = Math.max(0, (img.naturalHeight * fit * fullscreenImageScale.value - stage.clientHeight) / 2)
  imageOffset.value = { x: Math.max(-limitX, Math.min(limitX, x)), y: Math.max(-limitY, Math.min(limitY, y)) }
}
watch(fullscreenImageScale, () => {
  stopImageDrag()
  setImageOffset(imageOffset.value.x, imageOffset.value.y)
})

function resetImageView() {
  fullscreenImageScale.value = 1
  imageOffset.value = { x: 0, y: 0 }
  stopImageDrag()
}
function applyImageZoom(value: number, clientX?: number, clientY?: number) {
  const previous = fullscreenImageScale.value
  const next = Math.min(imageScaleMax.value, Math.max(imageScaleMin.value, value))
  const bounds = commentCanvasHost.value?.getBoundingClientRect()
  const x = bounds && clientX !== undefined ? clientX - bounds.left - bounds.width / 2 : 0
  const y = bounds && clientY !== undefined ? clientY - bounds.top - bounds.height / 2 : 0
  const ratio = next / previous
  const offset = imageOffset.value
  fullscreenImageScale.value = next
  setImageOffset(x - (x - offset.x) * ratio, y - (y - offset.y) * ratio)
}
function zoomFullscreenImage(direction: number) {
  applyImageZoom(Math.round((fullscreenImageScale.value + direction * 0.2) * 100) / 100)
}
function wheelImageZoom(event: WheelEvent) {
  if (!previewExpanded.value || selected.value?.mediaType !== 'image') return
  event.preventDefault()
  applyImageZoom(fullscreenImageScale.value * Math.exp(-Math.max(-100, Math.min(100, event.deltaY)) * 0.002), event.clientX, event.clientY)
}
function toggleImageActualSize() {
  if (!previewExpanded.value) return
  measureImageFit()
  if (Math.abs(fullscreenImageScale.value - 1) > 0.001) resetImageView()
  else { applyImageZoom(1 / imageFitScale.value); imageOffset.value = { x: 0, y: 0 } }
}
watch([previewExpanded, () => selected.value?.currentVersionId], () => { fullscreenImageScale.value = 1; imageOffset.value = { x: 0, y: 0 }; stopImageDrag() })
const fullscreenImageStyle = computed(() => {
  if (!previewExpanded.value) return undefined
  const scale = fullscreenImageScale.value
  return { transform: `translate(${imageOffset.value.x}px, ${imageOffset.value.y}px) scale(${scale})`, transformOrigin: 'center center' }
})
function updateCommentCount(count: number) {
  const versionId = selected.value?.currentVersionId
  rows.value = rows.value.map(entry => entry.asset.currentVersionId === versionId
    ? { ...entry, asset: { ...entry.asset, commentCount: count } } : entry)
}
const previewEntry = computed(() => rows.value.find(entry => entry.asset.id === selected.value?.id))
const previewLocation = useAssetLocation(() => previewEntry.value?.folderId)
const locationRoute = useRoute(), locationRouter = useRouter()
async function openAssetFolder(folderId: string | null) {
  if (!previewLocation.ready.value || !previewEntry.value) return
  if (comments.value && !(await comments.value.confirmLeave())) return
  await locationRouter.push({ query: { ...locationRoute.query, tab: 'folders', folder: folderId || undefined, folderView: undefined, asset: undefined, assetVersion: undefined, previewFrom: undefined } })
}
watch(() => [locationRoute.query.tab, props.visible, selected.value?.currentVersionId], () => {
  linked.value = undefined
  editingLink.value = undefined
  assignSource.value = undefined
})
watch(() => selected.value?.currentVersionId, () => {
  previewTab.value = 'info'
  void restorePreviewFullscreen()
})
function showPreviewComments() {
  void restorePreviewFullscreen()
  previewTab.value = 'comments'
}
function applyFilters(value: AssetFilterValues) {
  creatorId.value = value.creatorId
  search.value = value.search; fileType.value = value.fileType; activity.value = value.activity
  dates.value = value.dates; includeDescendants.value = value.includeDescendants
  filter()
}
const layout = defineModel<LibraryViewSettings['layout']>('layout', { required: true })
const splitByDate = ref(false)
const cardSize = defineModel<number>('cardSize', { required: true })
const viewSettings = computed<LibraryViewSettings>(() => ({ ...props.folderSettings, layout: layout.value, cardSize: cardSize.value, splitByDate: splitByDate.value, fileType: fileType.value || null, activity: activity.value || null, dates: dates.value?.length ? [...dates.value] : null, includeDescendants: includeDescendants.value }))
const galleryHost = ref<HTMLElement>()
const galleryWidth = ref(0)
useResizeObserver(galleryHost, entries => {
  const width = entries[0]?.contentRect.width
  // 标签页隐藏时保留最后一次有效宽度，重新显示时直接沿用原来的分行。
  if (width) galleryWidth.value = width
})
const activeFilters = computed(() => {
  const values: { key: 'creatorId' | 'search' | 'fileType' | 'activity' | 'dates' | 'includeDescendants'; label: string }[] = []
  if (creatorId.value) values.push({ key: 'creatorId', label: `创建人：${creators.value[creatorId.value] || '已删除用户'}` })
  if (search.value.trim()) values.push({ key: 'search', label: `名称：${search.value.trim()}` })
  if (fileType.value) values.push({ key: 'fileType', label: `类型：${fileTypeLabel(fileType.value)}` })
  const activityNames = { generated: '生成来源', uploaded: '上传来源', liked: '本人收藏', downloaded: '本人获准下载' }
  if (activity.value) values.push({ key: 'activity', label: activityNames[activity.value] })
  if (dates.value?.length) values.push({ key: 'dates', label: `创建日期：${dates.value.join(' 至 ')}` })
  if (props.folderId && !includeDescendants.value) values.push({ key: 'includeDescendants', label: '仅当前文件夹素材' })
  return values
})
// 后台刷新时维持已确认的空布局，切换目录和请求失败时不沿用旧结论。
const galleryTasks = computed(() => {
  if (!props.compact || !props.visible || error.value || (loading.value && !rows.value.length)
    || creatorId.value || dates.value?.length || (activity.value && activity.value !== 'generated')) return []
  const query = search.value.trim().toLowerCase()
  return galleryGenerations(props.generations, props.projectId, props.folderId).filter(row =>
    (!fileType.value || row.kind === fileType.value) && (!query || row.promptExcerpt?.toLowerCase().includes(query)))
})
const galleryTaskIds = computed(() => galleryTasks.value.map(row => row.id))
// 占位卡只参与画廊分行，不进入素材选择、批量操作和分页计数。
const dateGroups = computed(() => {
  const groups = groupContentByDate(rows.value, splitByDate.value)
  const tasks = groupContentByDate(galleryTasks.value, splitByDate.value)
  const byDate = new Map(tasks.map(group => [group.key, group.rows]))
  for (const group of tasks) {
    if (!groups.some(item => item.key === group.key)) groups.push({ ...group, rows: [] })
  }
  if (tasks.length && splitByDate.value) groups.sort((a, b) => b.key.localeCompare(a.key))
  return groups.map(group => {
    const pending = byDate.get(group.key) ?? []
    const ratios = group.rows.map(({ asset: { file } }) => file.width && file.height ? file.width / file.height : 0.8)
    const widths = galleryCardWidths([...pending.map(() => 4 / 3), ...ratios], galleryWidth.value, contentCardWidth(cardSize.value) + 60)
    return { ...group, pending, taskWidths: widths.slice(0, pending.length), widths: widths.slice(pending.length) }
  })
})
const loadedFolder = ref<string | null | undefined>(undefined)
watch([loading, error, () => props.folderId], ([busy, failure, folderId]) => {
  if (failure) loadedFolder.value = undefined
  else if (!busy) loadedFolder.value = folderId
})
const menuAction = computed(() => props.compact ? 'select' : 'click')
const emptyForCreation = computed(() => Boolean(props.compact && props.canGenerate && loadedFolder.value === props.folderId && !error.value && !galleryTasks.value.length && total.value === 0 && !rows.value.length && !activeFilters.value.length))
watch([emptyForCreation, () => props.folderId], ([empty, folderId]) => emit('emptyChange', { folderId, empty }), { immediate: true })
function restoreView(value: LibraryViewSettings) {
  layout.value = value.layout; cardSize.value = value.cardSize; splitByDate.value = value.splitByDate
  fileType.value = value.fileType || ''
  dates.value = value.dates ? [...value.dates] : null
  includeDescendants.value = props.folderId ? value.includeDescendants ?? true : true
  activity.value = value.activity || ''; filter()
  emit('restoreFolders', value)
}
const {
  active: actionsActive,
  editing,
  form,
  draft,
  pending,
  renameLocked,
  actionsLocked,
  lifecycleUncertain,
  lifecycleLabel,
  retryLifecycle,
  renameUncertain,
  cancelEdit,
  error: actionError,
  edit,
  save,
  lifecycle,
} = useAssetActions(props.projectId, () => {
  closePreview()
  void refreshContents()
}, () => props.visible !== false, undefined, undo => {
  studioMessage.success('素材已移入回收站', { label: '撤销', run: async () => {
    await undo()
    studioMessage.success('素材已恢复')
  } })
})
const portraitSetting = useAssetPortrait(updated => {
  rows.value = rows.value.map(entry => entry.asset.id === updated.id
    ? { ...entry, asset: { ...entry.asset, revision: updated.revision, isFictionalPerson: updated.isFictionalPerson } }
    : entry)
})
async function togglePortrait(asset: Asset) {
  if (actionsLocked.value) return
  try {
    await portraitSetting.save(asset, !asset.isFictionalPerson)
  } catch (cause) {
    studioMessage.error(cause instanceof Error ? cause.message : '标记更新失败，请重试')
  }
}
function removeAsset(asset: Asset) {
  return lifecycle(asset, false, () => {
    const index = rows.value.findIndex(item => item.asset.id === asset.id)
    if (index < 0) return
    rows.value.splice(index, 1)
    total.value = Math.max(0, total.value - 1)
    selection.selected.value = selection.selected.value.filter(id => id !== asset.id)
  })
}
async function refreshContents() {
  await refresh()
  emit('contentsChanged')
}
const deletable = computed(() => rows.value.some(entry => entry.asset.allowedActions?.includes('asset:remove')))
const selection = useContentSelection(() => rows.value.map(entry => entry.asset), () => actionsLocked.value || loading.value || batchBusy.value)
const batchDelete = useAssetBatchDelete(() => rows.value.map(entry => entry.asset), () => props.visible !== false && deletable.value && !actionsLocked.value && !loading.value && !editing.value && !selected.value && !batchDownload.pending.value && !mover.value?.locked, refreshContents, selection.selected)
const batchDownload = useAssetBatchDownload(() => rows.value.map(entry => entry.asset), selection.selected, () => props.visible !== false && props.canDownload && !actionsLocked.value && !loading.value && !editing.value && !selected.value && !batchDelete.pending.value && !mover.value?.locked)
// 下载失败使用浮动提示，不向素材列表插入状态段落。
for (const downloadMessage of [batchDownload.message, previewDownload.message]) {
  watch(downloadMessage, message => {
    if (message && props.visible !== false) studioMessage.error(message)
  })
}
const cardMenus = new Map<string, InstanceType<typeof AssetCardMenu>>()
watch(() => selection.selected.value.length, count => emit('selectionChange', count), { immediate: true })
watch(() => props.folderId, () => { selection.selected.value = [] })
const statusMoreOpen = ref(false), statusOptionsOpen = ref(false)
watch(statusMoreOpen, open => { if (!open) statusOptionsOpen.value = false })
const batchStatus = useAssetBatchStatus(() => rows.value.map(entry => entry.asset), () => props.visible !== false && !actionsLocked.value && !loading.value && !batchDelete.pending.value && !batchDownload.pending.value && !mover.value?.locked && !copier.value?.locked, refresh, selection.selected)
const canChangeStatus = computed(() => rows.value.some(entry => selection.selected.value.includes(entry.asset.id) && entry.asset.allowedActions?.includes('content:review')))
const firstSelected = computed(() => rows.value.find(entry => selection.selected.value.includes(entry.asset.id))?.asset)
watch(() => selection.selected.value.length, count => { if (!count) { statusMoreOpen.value = false; statusOptionsOpen.value = false } })
const batchBusy = computed(() => batchStatus.pending.value || batchDelete.pending.value || batchDownload.pending.value || Boolean(mover.value?.locked) || Boolean(copier.value?.locked))
const loadTrigger = ref<HTMLElement>()
useIntersectionObserver(loadTrigger, ([entry]) => {
  if (entry?.isIntersecting && entry.target === loadTrigger.value) void loadMore()
}, { rootMargin: '0px 0px 400px 0px' })
useRefreshFeedback(error, () => rows.value.length > 0 && props.visible !== false)
useBatchFeedback(batchStatus)
useBatchFeedback(batchDelete)
watch(actionError, value => {
  if (value && !editing.value && props.visible !== false) studioMessage.error(value)
})
function moved(ids: string[], summary: string) {
  const assets = new Set(rows.value.filter(entry => ids.includes(entry.id)).map(entry => entry.asset.id))
  selection.selected.value = selection.selected.value.filter(id => !assets.has(id))
  studioMessage.info(summary)
  void refreshContents()
}
const deleteCount = computed(() => new Set(rows.value.filter(entry => selection.selected.value.includes(entry.asset.id) && entry.asset.allowedActions?.includes('asset:remove')).map(entry => entry.asset.id)).size)
const { items, running, enqueue, pause, pauseItem, retry, clearFinished } = useAssetUploads(
  props.projectId,
  () => {
    void refreshContents()
  },
)
const { frame, manualLink, copying, extract, copyImage, copyLink, reset: closeQuickAction } = useAssetQuickActions(
  () => JSON.stringify([props.projectId, props.folderId, props.visible]),
  () => props.canDownload && props.visible !== false,
)
function saveFrame() {
  if (!props.canUpload || !props.canDownload || !frame.value?.file) return
  enqueue([frame.value.file], props.folderId)
  closeQuickAction()
}
const input = ref<HTMLInputElement>()
const versionInput = ref<HTMLInputElement>(), versionTarget = ref<Asset | null>(null)
function chooseVersionTarget(asset: Asset) {
  if (!props.canUpload || !asset.allowedActions?.includes('asset:edit')) return
  versionTarget.value = { ...asset }; versionInput.value?.click()
}
function chooseVersion(event: Event) {
  const control = event.target as HTMLInputElement, file = control.files?.[0], asset = versionTarget.value
  if (file && asset && props.canUpload && asset.allowedActions?.includes('asset:edit')) enqueue([file], props.folderId, asset)
  control.value = ''; versionTarget.value = null
}
const uploadsOpen = ref(false)
watch(() => items.length, (count, previous) => { if (count > previous) uploadsOpen.value = true })
function choose(event: Event) {
  const target = event.target as HTMLInputElement
  if (props.canUpload) enqueue(Array.from(target.files || []), props.folderId)
  target.value = ''
}
function size(bytes: number | string) {
  return `${(Number(bytes) / 1024 / 1024).toFixed(1)} MB`
}
watch(
  () => props.refreshKey,
  () => {
    void arrivals.refreshGenerated()
  },
)
watch(
  () => props.canUpload,
  (allowed) => {
    if (!allowed) pause()
  },
)
defineExpose({ includeDescendants, galleryTaskIds })
</script>
<template>
  <section class="asset-library" :class="{ 'asset-workspace': compact }" aria-label="项目素材">
    <ElDialog :model-value="Boolean(frame)" :title="frame?.title" width="min(560px,94vw)" append-to-body
      align-center destroy-on-close @close="closeQuickAction">
      <div class="asset-frame-preview">
        <img v-if="frame?.url" :src="frame.url" :alt="frame.file?.name" />
        <span v-else-if="frame?.error" role="alert">{{ frame.error }}</span>
        <span v-else role="status">正在读取视频画面…</span>
      </div>
      <template #footer>
        <Button variant="ghost" @click="closeQuickAction">取消</Button>
        <Button v-if="frame?.url" as-child variant="outline"><a :href="frame.url" :download="frame.file?.name">下载 PNG</a></Button>
        <Button v-if="canUpload" :disabled="!frame?.file" @click="saveFrame">{{ folderId ? '保存到当前文件夹' : '保存到项目根目录' }}</Button>
      </template>
    </ElDialog>
    <ElDialog :model-value="Boolean(manualLink)" title="复制素材链接" width="min(440px,94vw)" append-to-body align-center @close="manualLink = ''">
      <p>请手动复制下方链接，有项目权限的成员可打开。</p>
      <input class="studio-input asset-link-input" aria-label="素材链接" readonly :value="manualLink" @focus="($event.target as HTMLInputElement).select()" />
    </ElDialog>
    <DirectoryMoveDialog ref="mover" :can-cross="projectActions?.includes('transfer:move') && projectActions.includes('asset:reference')" :visible="visible !== false" :project-id="projectId" :can-create-folder="canMove" :allowed="canMove && !batchDelete.pending.value && !batchDownload.pending.value" @changed="moved" />
    <DirectoryMoveDialog ref="copier" :can-cross="projectActions?.includes('transfer:copy')" operation="copy" :visible="visible !== false" :project-id="projectId" :can-create-folder="canMove" :allowed="Boolean(canCopy) && !batchDelete.pending.value && !batchDownload.pending.value && !mover?.locked" @changed="(_, summary) => { studioMessage.info(summary); refreshContents() }" />
    <ElementDetailDialog v-if="linked && visible !== false" nested :row="{ id: linked.id, projectId }"
      :initial-version="linked.versionId" :actions="projectActions || []" @close="linked = undefined"
      @edit="id => { linked = undefined; editingLink = id }" @use="useLinked" />
    <ElementEditor v-if="editingLink" :element-id="editingLink" :project-id="projectId"
      :actions="projectActions || []" :visible="visible !== false" @close="editingLink = undefined" @saved="savedLink" />
    <AssetElementTarget :can-cross="projectActions?.includes('transfer:copy')" v-if="assignSource && visible !== false" :project-id="projectId"
      :asset="assignSource" @assigned="assigned" @close="assignSource = undefined" />
    <ElementEditor v-if="elementSource" :initial-asset="elementSource" :element-id="null" :project-id="projectId" :actions="projectActions || []" :visible="visible !== false" @close="elementSource = null" @saved="createdElement" />
    <header class="asset-toolbar asset-workspace-toolbar" :inert="batchBusy">
      <div class="asset-workspace-path"><slot name="breadcrumb"><h3>素材 <small class="muted">{{ total }}</small></h3></slot></div>
      <AssetLibraryControls
        v-model:layout="layout" v-model:card-size="cardSize" v-model:split-by-date="splitByDate"
        :creators="creators" :filters="{ search, creatorId, fileType, activity, dates, includeDescendants }" :conditions="activeFilters.map(condition => condition.label)"
        :folder="Boolean(folderId)" :loading="loading" :item-count="rows.length"
        @apply="applyFilters" @refresh="refresh" @select-all="selection.selectAll(true)"
      ><template #preference><LibraryViewPreference :key="projectId" :project-id="projectId" :settings="viewSettings" @restore="restoreView" /></template></AssetLibraryControls>
      <button v-if="items.length" type="button" class="folder-text-button" @click="uploadsOpen = !uploadsOpen">上传记录（{{ items.length }}）</button>
      <Button v-if="canUpload" @click="input?.click()"><IconUpload :size="16" />上传素材</Button>
      <input
        ref="input"
        class="asset-file-input"
        type="file"
        multiple
        :accept="assetAccept"
        aria-label="选择上传素材"
        @change="choose"
      />
      <input ref="versionInput" class="asset-file-input" type="file" :accept="assetAccept" aria-label="选择素材新版本" @change="chooseVersion" />
    </header>
    <AssetUploadPanel v-if="items.length" v-model:open="uploadsOpen" :items="items" :running="running" :can-upload="canUpload" @pause="pause" @pause-item="pauseItem" @retry="retry" @clear="clearFinished" />

    <div v-if="selection.selected.value.length || batchDelete.pending.value || batchStatus.pending.value" class="asset-toolbar asset-selection-toolbar" :class="{ 'asset-selection-dock': compact }">
      <span class="asset-selection-count"><span v-if="firstSelected" class="asset-selection-thumbnail"><ReferenceThumbnail :version-id="firstSelected.currentVersionId" :alt="firstSelected.name" fill passive /></span><strong>已选 {{ selection.selected.value.length }} 项</strong></span>
      <Button variant="ghost" :disabled="!canDownload || loading || actionsLocked || batchBusy" :data-studio-hint="canDownload ? '下载所选' : '暂无下载权限'" @click="batchDownload.download"><IconDownload :size="18" />下载</Button>
      <Button variant="ghost" :disabled="!canMoveSelection || loading || actionsLocked || batchBusy" @click="mover?.openMany(rows.filter(entry => selection.selected.value.includes(entry.asset.id)))"><IconFolderSymlink :size="18" />移动到</Button>
      <Button variant="ghost" :disabled="!canCopy || loading || actionsLocked || batchBusy" @click="copier?.openMany(rows.filter(entry => selection.selected.value.includes(entry.asset.id)))"><IconFolderPlus :size="18" />复制到</Button>
      <Button variant="ghost" class="asset-selection-icon" aria-label="删除所选" :data-studio-hint="deleteCount ? '删除所选' : '暂无删除权限'" :disabled="loading || actionsLocked || batchBusy || !deleteCount" @click="batchDelete.execute"><IconTrash :size="18" /></Button>
      <ElPopover v-model:visible="statusMoreOpen" placement="top-end" trigger="click" :width="220" popper-class="asset-controls-popover asset-batch-more">
        <template #reference><Button variant="ghost" class="asset-selection-icon" aria-label="更多批量操作" :disabled="batchBusy"><IconDots :size="18" /></Button></template>
        <ElPopover v-model:visible="statusOptionsOpen" placement="right-end" trigger="click" :width="210" popper-class="asset-controls-popover asset-batch-status">
          <template #reference><button class="asset-menu-item" :disabled="batchBusy" :data-studio-hint="canChangeStatus ? '设置所选素材状态' : '暂无素材审核权限'"><IconCircleDotted :size="18" />状态<IconChevronRight :size="16" class="status-menu-arrow" /></button></template>
          <header><span>状态</span><button :disabled="batchBusy || !canChangeStatus" @click="batchStatus.change('none'); statusMoreOpen = false; statusOptionsOpen = false">清除</button></header>
          <button v-for="option in assetStatuses" :key="option.value" class="asset-menu-item" :disabled="batchBusy || !canChangeStatus" @click="batchStatus.change(option.value); statusMoreOpen = false; statusOptionsOpen = false"><span class="asset-status-dot" :style="{ background: option.color }" />{{ option.label }}</button>
        </ElPopover>
      </ElPopover>
      <Button variant="ghost" class="asset-selection-close" aria-label="取消选择" :disabled="batchBusy" @click="selection.selectAll(false)"><IconX :size="20" /></Button>
      <Button v-if="batchDownload.pending.value" variant="ghost" @click="batchDownload.stop">停止下载</Button>
    </div>
    <p v-if="splitByDate" class="muted">按上海日期分组。</p>
    <LoadFailure v-if="error && !rows.length" title="素材加载失败" :message="error" @retry="refresh" />
    <LoadingState v-else-if="loading && !rows.length">正在加载素材…</LoadingState>
    <div v-else ref="galleryHost" :style="{ '--asset-card-width': `${contentCardWidth(cardSize)}px`, '--asset-row-height': `${contentCardWidth(cardSize) + 60}px` }">
    <section v-for="dateGroup in dateGroups" :key="dateGroup.key" class="asset-date-group">
      <h4 v-if="splitByDate">{{ dateGroup.label }} · {{ dateGroup.rows.length + dateGroup.pending.length }} 项</h4>
      <TransitionGroup tag="div" name="gallery-change" @before-leave="pinLeavingCard" :class="layout === 'masonry' ? 'asset-masonry' : compact ? 'asset-filmstrip' : 'asset-grid'">
      <GalleryGenerationCard
        v-for="(task, index) in dateGroup.pending" :key="'task-' + task.id" :row="task"
        :width="layout === 'square' ? dateGroup.taskWidths[index] : undefined"
        @detail="progressJob = task.id"
      />
      <article v-for="(entry, entryIndex) in dateGroup.rows" :key="entry.id" class="asset-card"
        @contextmenu="cardMenus.get(entry.id)?.openAt($event)"
        :class="{ 'is-selected': selection.selected.value.includes(entry.asset.id), 'is-new-result': arrivals.highlighted.value.includes(entry.asset.id) }" :inert="batchBusy" :style="compact && layout === 'square' ? { width: dateGroup.widths[entryIndex] ? `${dateGroup.widths[entryIndex] - 0.05}px` : undefined, '--media-ratio': entry.asset.file.width && entry.asset.file.height ? entry.asset.file.width / entry.asset.file.height : 0.8 } : undefined">
        <span v-if="arrivals.highlighted.value.includes(entry.asset.id)" class="asset-new-result">新增素材</span>
        <ElCheckbox :model-value="selection.selected.value.includes(entry.asset.id)" :aria-label="`选择素材 ${entry.name}`" :disabled="actionsLocked || batchBusy" @change="selection.toggle(entry.asset.id, Boolean($event))" />
        <button
          class="asset-preview-button"
          :style="layout === 'masonry' && (entry.asset.file.width || 0) > 0 && (entry.asset.file.height || 0) > 0 ? { aspectRatio: `${entry.asset.file.width} / ${entry.asset.file.height}` } : undefined"
          :aria-label="'预览 ' + entry.name"
          @click="openMedia(entry.asset)"
        >
          <AssetHoverVideo v-if="entry.asset.mediaType === 'video'" :version-id="entry.asset.currentVersionId" :name="entry.name" :enabled="visible !== false && !selected && !selection.selected.value.length" />
          <ReferenceThumbnail v-else-if="entry.asset.mediaType === 'image'" :version-id="entry.asset.currentVersionId" :alt="entry.name" :allow-original="entry.asset.mediaType === 'image' && Number(entry.asset.file.byteSize) <= 20 * 1024 * 1024" fill passive />
          <span v-else-if="entry.asset.mediaType === 'audio'" aria-label="音频素材">♫ {{ entry.name.split('.').pop()?.toUpperCase() }}</span>
          <template v-else><IconFileText :size="44" /><span>{{ entry.name.split('.').pop()?.toUpperCase() }}</span></template>
          <span class="asset-media-badges">
            <PortraitBadge v-if="portraitSetting.pending.get(entry.asset.id) ?? entry.asset.isFictionalPerson" />
            <span v-if="entry.asset.commentCount" class="asset-comment-count" :aria-label="`${entry.asset.commentCount} 条评论`" :data-studio-hint="`${entry.asset.commentCount} 条评论`">{{ entry.asset.commentCount }}</span>
        <span class="asset-hover-status" :class="{ 'has-status': assetStatus(entry.asset.workStatus) }" :data-studio-hint="assetStatus(entry.asset.workStatus)?.label || '无状态'">
          <span v-if="assetStatus(entry.asset.workStatus)" class="asset-status-dot" :style="{ background: assetStatus(entry.asset.workStatus)?.color }" /><IconCircleDotted v-else :size="13" />
          <span class="asset-status-label">{{ assetStatus(entry.asset.workStatus)?.label || '无状态' }}</span>
        </span>
          </span>
          <span v-if="lastViewedId === entry.asset.id && !selected" class="asset-last-viewed"><IconEye :size="14" />最近查看</span>
        </button>
        <div class="asset-hover-shortcuts">
          <button v-if="compact && canCreateElement && ['image', 'video', 'audio'].includes(entry.asset.mediaType)"
            type="button" class="asset-round-action quick-element" :aria-label="'创建元素 ' + entry.asset.name"
            data-studio-hint="创建元素" :disabled="actionsLocked || batchBusy" @click="elementSource = entry.asset">
            <IconAt :size="18" />
          </button>
          <button type="button" class="asset-round-action" aria-label="下载素材" :disabled="!canDownload || mediaLoading || batchBusy" :data-studio-hint="batchDownload.pending.value && batchDownload.currentId.value === entry.asset.id ? '下载中…' : canDownload ? '下载' : '暂无下载权限'" @click="canDownload && batchDownload.downloadOne(entry.asset)"><IconLoader2 v-if="batchDownload.pending.value && batchDownload.currentId.value === entry.asset.id" :size="19" class="animate-spin" /><IconDownload v-else :size="19" /></button>
        </div>
        <button type="button" class="asset-name" tabindex="-1" @click="openMedia(entry.asset)" :data-studio-hint="entry.asset.generated ? undefined : entry.name">
          <span v-if="stageLabel(entry.asset.videoOrigin)" class="asset-stage">{{ stageLabel(entry.asset.videoOrigin) }}</span>
          <span v-if="!entry.asset.generated" class="asset-file-label">{{ entry.name }}</span>
          <span v-if="entry.asset.generated" class="asset-origin" role="img" data-studio-hint="AI 生成" aria-label="AI 生成"><IconSparkles :size="15" /></span>
          <span v-else-if="entry.asset.uploaded" class="asset-origin" role="img" data-studio-hint="上传来源" aria-label="上传来源"><IconCloud :size="15" /></span>
        </button>
        <AssetCardMenu
          :ref="el => { if (el) cardMenus.set(entry.id, el as InstanceType<typeof AssetCardMenu>); else cardMenus.delete(entry.id) }"
          :compact="compact" :name="entry.name">
          <component :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item" @[menuAction]="openMedia(entry.asset)"><IconMaximize :size="18" />打开</component>
          <template v-if="compact && entry.asset.mediaType === 'video' && canDownload">
            <DropdownMenuItem class="asset-menu-item" :disabled="copying || actionsLocked" @select="extract(entry.asset, '首帧')"><IconPlayerSkipBack />提取首帧</DropdownMenuItem>
            <DropdownMenuItem class="asset-menu-item" :disabled="copying || actionsLocked" @select="extract(entry.asset, '尾帧')"><IconPlayerSkipForward />提取尾帧</DropdownMenuItem>
          </template>
          <component v-if="entry.asset.generated && canGenerate && projectActions?.includes('generation:read')"
            :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item" :disabled="actionsLocked || cardCopy.pending.value"
            data-studio-hint="载入创作栏，点击「生成」后才会提交" @[menuAction]="reopenGeneration(entry.asset)"><IconArrowBackUp :size="18" />重新编辑</component>
          <component v-for="item in creationActions(entry.asset)" :key="item.label"
            :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item" :disabled="actionsLocked || cardCopy.pending.value"
            @[menuAction]="sendAssetToComposer(entry.asset, item.kind, item.action)">
            <IconMusic v-if="entry.asset.mediaType === 'audio'" :size="18" />
            <IconMovie v-else-if="item.kind === 'video'" :size="18" />
            <IconPhoto v-else :size="18" />{{ item.label }}
          </component>
          <span class="asset-menu-divider" />
          <component :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item" @[menuAction]="selection.toggle(entry.asset.id, !selection.selected.value.includes(entry.asset.id))"><IconCheckbox :size="18" />{{ selection.selected.value.includes(entry.asset.id) ? '取消选择' : '选择' }}</component>
          <component :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item" :disabled="!canCreateElement || !['image', 'video', 'audio'].includes(entry.asset.mediaType)" :data-studio-hint="!['image', 'video', 'audio'].includes(entry.asset.mediaType) ? '元素支持图片、视频和音频素材' : !canCreateElement ? '暂无创建元素权限' : '从当前素材创建元素'" @[menuAction]="elementSource = entry.asset"><IconAt :size="18" />创建元素</component>
          <component v-if="entry.asset.mediaType !== 'document'" :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item"
            :disabled="actionsLocked || !projectActions?.includes('asset:reference')"
            @[menuAction]="assignSource = entry.asset"><IconAt :size="18" />分配给元素</component>
          <component :is="compact ? DropdownMenuItem : 'button'" v-if="['image', 'video'].includes(entry.asset.mediaType) && entry.asset.allowedActions?.includes('asset:edit')" class="asset-menu-item" :disabled="actionsLocked || portraitSetting.pending.has(entry.asset.id)" @[menuAction]="togglePortrait(entry.asset)"><IconUser :size="18" />{{ entry.asset.isFictionalPerson ? '取消虚拟人物标记' : '标记为虚拟人物' }}</component>
          <span class="asset-menu-divider" />
          <component :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item" :disabled="actionsLocked || !entry.asset.allowedActions?.includes('asset:edit')" :data-studio-hint="!entry.asset.allowedActions?.includes('asset:edit') ? '暂无重命名权限' : ''" @[menuAction]="edit(entry.asset)"><IconPencil :size="18" />重命名</component>
          <component :is="compact ? DropdownMenuItem : 'button'" v-if="canUpload && entry.asset.allowedActions?.includes('asset:edit')" class="asset-menu-item" :disabled="actionsLocked || batchBusy" @[menuAction]="chooseVersionTarget(entry.asset)"><IconUpload :size="18" />上传新版本</component>
          <component :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item" :disabled="!canDownload || mediaLoading || batchBusy" :data-studio-hint="canDownload ? '' : '暂无下载权限'" @[menuAction]="canDownload && batchDownload.downloadOne(entry.asset)"><IconDownload :size="18" />下载</component>
          <component :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item" :disabled="!canMove || !entry.asset.allowedActions?.includes('asset:edit')" :data-studio-hint="canMove && entry.asset.allowedActions?.includes('asset:edit') ? '' : '暂无移动权限'" @[menuAction]="mover?.open(entry)"><IconFolderSymlink :size="18" />移动到</component>
          <component :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item" :disabled="!canCopy" :data-studio-hint="canCopy ? '' : '需要目录写入、素材创建及引用权限'" @[menuAction]="copier?.open(entry)"><IconFolderPlus :size="18" />复制到</component>
          <DropdownMenuItem v-if="compact && entry.asset.mediaType === 'image' && canDownload" class="asset-menu-item" :disabled="copying || actionsLocked" @select="copyImage(entry.asset)">
            <IconClipboard />{{ copying ? '正在复制图片…' : '复制图片' }}
          </DropdownMenuItem>
          <DropdownMenuItem v-if="compact" class="asset-menu-item" @select="copyLink(entry.asset)"><IconLink />复制素材链接</DropdownMenuItem>
          <span class="asset-menu-divider" />
          <component :is="compact ? DropdownMenuItem : 'button'" class="asset-menu-item asset-menu-danger" :disabled="actionsLocked || !entry.asset.allowedActions?.includes('asset:remove')" :data-studio-hint="!entry.asset.allowedActions?.includes('asset:remove') ? '暂无删除权限' : '移入回收站'" @[menuAction]="removeAsset(entry.asset)"><IconTrash :size="18" />删除</component>
        </AssetCardMenu>
      </article>
      </TransitionGroup>
    </section>
    </div>
    <section v-if="!loading && !error && !rows.length && !galleryTasks.length && !emptyForCreation" class="asset-empty" aria-label="素材列表为空">
      <span class="asset-empty-icon"><IconSearch :size="28" aria-hidden="true" /></span>
      <template v-if="activeFilters.length">
        <h4>没有符合筛选条件的素材</h4>
        <p class="muted">调整类型、日期或名称，或清除筛选后查看当前目录。</p>
        <Button variant="outline" :disabled="actionsLocked || batchBusy" @click="clearFilter()">清除筛选</Button>
      </template>
      <template v-else>
        <h4>当前目录还没有素材</h4>
        <p v-if="canUpload && canGenerate" class="muted">上传已有素材，或进入创作区生成图片和视频。</p>
        <p v-else-if="canUpload" class="muted">上传已有素材，整理到当前目录。</p>
        <p v-else-if="canGenerate" class="muted">进入创作区生成图片和视频，开始积累项目素材。</p>
        <p v-else class="muted">项目成员添加素材后，你可以在这里查看获准访问的内容。</p>
        <div class="asset-empty-actions">
          <Button v-if="canUpload" variant="outline" :disabled="actionsLocked || batchBusy" @click="input?.click()"><IconUpload :size="16" />上传素材</Button>
          <Button v-if="canGenerate" :disabled="actionsLocked || batchBusy" @click="emit('create')">开始创作</Button>
        </div>
      </template>
    </section>
    <div v-if="lifecycleUncertain" role="status">{{ lifecycleLabel }}结果尚未确认。<Button :disabled="pending" @click="retryLifecycle">重试确认原请求</Button></div>
    <ElDialog
      :model-value="actionsActive && Boolean(editing)"
      title="重命名素材"
      width="min(460px, 94vw)"
      :close-on-click-modal="false"
      :show-close="!actionsLocked"
      :close-on-press-escape="!actionsLocked"
      :before-close="cancelEdit"
    >
      <template #header="{ titleId, titleClass }">
        <DialogHeading :title-id="titleId" :title-class="titleClass" title="重命名素材" />
      </template>
      <ElForm ref="form" :model="draft" label-position="top" :disabled="renameLocked"
        ><ElFormItem
          label="素材名称"
          prop="name"
          :rules="[
            { required: true, whitespace: true, message: '请输入素材名称', trigger: 'blur' },
          ]"
          ><ElInput v-model="draft.name" maxlength="200" /></ElFormItem
      ></ElForm>
      <p v-if="renameUncertain" role="status">重命名结果尚未确认，请重试原请求；确认前暂不能修改或关闭。</p>
      <p v-if="actionError" class="project-error" role="alert">{{ actionError }}</p>
    <div v-if="lifecycleUncertain" role="status">{{ lifecycleLabel }}结果尚未确认。<Button :disabled="pending" @click="retryLifecycle">重试确认原请求</Button></div>
      <template #footer
        ><Button variant="ghost" :disabled="renameLocked" @click="cancelEdit">取消</Button
        ><Button :disabled="pending || lifecycleUncertain" @click="save">{{ renameUncertain ? '重试确认原请求' : '保存' }}</Button></template
      >
    </ElDialog>

    <div v-if="hasMore && visible !== false && !loading && !selected && !batchBusy" class="muted flex min-h-9 items-center justify-center gap-2" role="status">
      <template v-if="moreError || error">
        {{ moreError || '素材刷新失败' }}
        <Button variant="ghost" @click="moreError ? loadMore() : refresh()">重试</Button>
      </template>
      <span v-else-if="loadingMore">正在加载更多素材…</span>
      <div v-else ref="loadTrigger" class="h-px w-full" />
    </div>
    <ElDialog
      :model-value="visible !== false && Boolean(selected)"
      title="素材详情"
      transition="studio-preview"
      append-to-body
      fullscreen
      class="asset-preview-dialog"
      :class="{ 'asset-preview-dialog--expanded': previewExpanded, 'asset-preview-dialog--video': selected?.mediaType === 'video' }"
      :close-on-click-modal="false"
      :close-on-press-escape="!previewExpanded"
      :before-close="closeMediaPreview"
    >
      <template #header="{ titleId, titleClass }">
        <div class="asset-preview-author">
          <span class="asset-preview-author-avatar" aria-hidden="true">{{ selected?.author?.displayName?.slice(0, 1) || '作' }}</span>
          <div class="asset-preview-author-text">
            <h2 :id="titleId" :class="titleClass" :data-studio-hint="selected?.author?.displayName">{{ selected?.author?.displayName || '作者信息暂不可用' }}</h2>
            <span>作者</span>
          </div>
        </div>
      </template>
      <div class="asset-preview-layout">
        <section class="asset-preview-main" :class="{ 'asset-preview-main--image': selected?.mediaType === 'image' }" aria-label="素材预览区">
          <div v-if="previewExpanded && selected?.mediaType === 'image'" class="asset-fullscreen-actions" role="group" aria-label="全屏图片工具">
            <Button variant="ghost" aria-label="缩小图片" data-studio-hint="缩小" :disabled="fullscreenImageScale <= imageScaleMin + 0.001" @click="zoomFullscreenImage(-1)"><IconZoomOut :size="18" /></Button>
            <Button variant="ghost" class="asset-zoom-ratio" aria-label="适应窗口并居中" data-studio-hint="点击适应窗口并居中" @click="resetImageView">{{ imageScaleLabel }}</Button>
            <Button variant="ghost" aria-label="放大图片" data-studio-hint="放大" :disabled="fullscreenImageScale >= imageScaleMax - 0.001" @click="zoomFullscreenImage(1)"><IconZoomIn :size="18" /></Button>
            <Button variant="ghost" aria-label="下载原素材" :data-studio-hint="canDownload ? '下载原素材' : '暂无下载权限'" :disabled="!canDownload || previewDownload.pending.value" @click="downloadPreview"><IconDownload :size="18" /></Button>
          </div>
          <div ref="commentCanvasHost" class="asset-preview-stage" style="position:relative"
            :class="{ 'asset-preview-stage--draggable': previewExpanded && selected?.mediaType === 'image' && fullscreenImageScale > 1, 'is-dragging': imageDragging }"
            @dblclick="toggleImageActualSize" @wheel="wheelImageZoom" @pointermove="moveImageDrag" @pointerup="stopImageDrag" @pointercancel="stopImageDrag" @lostpointercapture="stopImageDrag">
      <LoadingState v-if="mediaLoading && delayedMediaLoading" compact>正在加载素材…</LoadingState>
      <p v-if="mediaError" class="project-error" role="alert">{{ mediaError }}</p>
      <img
        v-if="mediaUrl && selected?.mediaType === 'image'"
        class="asset-media"
        :src="mediaUrl"
        :alt="selected.name"
        :style="fullscreenImageStyle"
        :draggable="false" @pointerdown="startImageDrag" @load="measureImageFit"
      />
      <video
        v-if="mediaUrl && selected?.mediaType === 'video'"
        ref="previewPlayer" :key="mediaUrl"
        @timeupdate="syncPlayback" @loadedmetadata="syncPlayback" @play="syncPlayback" @pause="syncPlayback" @ended="syncPlayback"
        class="asset-media"
        :src="mediaUrl"
        autoplay
        playsinline
      />
      <audio v-if="mediaUrl && selected?.mediaType === 'audio'" :src="mediaUrl" controls preload="metadata" aria-label="素材音频试听" />
      <AssetPdfPreview v-if="pdfBlob" :source="pdfBlob" />
      <section v-if="documentSections.length" class="asset-document-text" aria-label="文档文本预览">
        <p class="muted">文本预览不保留原件排版；HTML显示源码。</p>
        <article v-for="(section, index) in documentSections" :key="index">
          <h4 v-if="documentSections.length > 1">第 {{ index + 1 }} 页</h4>
          <pre>{{ section || '此页没有可提取的文本' }}</pre>
        </article>
      </section>
          </div>
          <VideoPreviewControls :fullscreen="previewExpanded" v-model:timecode="previewTimecode" v-if="selected?.mediaType === 'video'" :player="previewPlayer" @rate-change="previewPlayer && (previewPlayer.playbackRate = $event)" @mute-change="previewPlayer && (previewPlayer.muted = $event)" :time="playbackTime" :duration="playbackDuration" :playing="playbackPlaying" :comments="videoComments" @seek="seekPlayback" @select="selectVideoComment">
            <span class="asset-preview-status"><IconCircleDotted :size="18" />{{ assetStatus(selected?.workStatus)?.label || '无状态' }}</span>
            <Button variant="ghost" aria-label="查看素材评论" data-studio-hint="查看素材评论" @click="showPreviewComments"><IconMessageCircle :size="20" /></Button>
            <Button variant="ghost" :aria-label="previewExpanded ? '还原预览布局' : '最大化素材预览'" :data-studio-hint="previewExpanded ? '还原预览布局' : '最大化素材预览'" :aria-pressed="previewExpanded" @click="togglePreviewFullscreen"><IconMinimize v-if="previewExpanded" :size="20" /><IconMaximize v-else :size="20" /></Button>
          </VideoPreviewControls>
          <div v-else class="asset-preview-tools">
            <span class="asset-preview-status"><IconCircleDotted :size="18" />{{ assetStatus(selected?.workStatus)?.label || '无状态' }}</span>
            <Button variant="ghost" aria-label="查看素材评论" data-studio-hint="查看素材评论" @click="showPreviewComments"><IconMessageCircle :size="20" /></Button>
            <Button variant="ghost" :aria-label="previewExpanded ? '还原预览布局' : '最大化素材预览'" :data-studio-hint="previewExpanded ? '还原预览布局' : '最大化素材预览'" :aria-pressed="previewExpanded" @click="togglePreviewFullscreen"><IconMinimize v-if="previewExpanded" :size="20" /><IconMaximize v-else :size="20" /></Button>
          </div>
        </section>
        <aside v-show="!previewExpanded" class="asset-preview-sidebar" aria-label="素材详情">
          <div class="asset-preview-tabs" role="tablist" aria-label="素材详情视图">
            <button id="asset-preview-info-tab" role="tab" :aria-selected="previewTab === 'info'" aria-controls="asset-preview-info" @click="previewTab = 'info'"><IconInfoCircle :size="16" />信息</button>
            <button id="asset-preview-comments-tab" role="tab" :aria-selected="previewTab === 'comments'" aria-controls="asset-preview-comments" @click="previewTab = 'comments'"><IconMessageCircle :size="16" />评论</button>
          </div>
          <section v-show="previewTab === 'info'" id="asset-preview-info" class="asset-preview-info" role="tabpanel" aria-labelledby="asset-preview-info-tab">
            <SampleFinalControls v-if="selected?.generation?.sample" :key="selected.currentVersionId" :sample="selected.generation.sample"
              :can-generate="!!canGenerate && selected.generation.sample.canGenerate" @play="openVersion" @accepted="openProgress" />
            <div v-else-if="stageLabel(selected?.generation)" class="asset-preview-origin">
              <strong class="asset-stage">{{ stageLabel(selected?.generation) }}</strong>
              <Button v-if="selected?.generation?.sourceSampleVersionId" variant="ghost" @click="openVersion(selected.generation.sourceSampleVersionId)">查看来源样片</Button>
            </div>
            <AssetGenerationInfo v-if="selected?.generation" :key="selected.currentVersionId" :info="selected.generation" :file="selected.file" :can-load="canGenerate" />
            <h3>详细信息</h3>
            <dl v-if="selected">
              <template v-if="!selected.generated && !selected.generation"><dt>名称</dt><dd>{{ selected.name }}</dd></template>
              <dt>来源</dt><dd>{{ selected.generated || selected.generation ? 'AI 生成' : selected.uploaded ? '上传素材' : '项目素材' }}</dd>
              <dt>类型</dt><dd>{{ selected.file.mimeType }}</dd>
              <dt>大小</dt><dd>{{ size(selected.file.byteSize) }}</dd>
              <template v-if="!selected.generated && !selected.generation && selected.file.width && selected.file.height"><dt>尺寸</dt><dd>{{ selected.file.width }} × {{ selected.file.height }}</dd></template>
              <template v-if="selected.file.seconds"><dt>时长</dt><dd>{{ selected.file.seconds }} 秒</dd></template>
              <template v-if="!selected.generated && !selected.generation && previewEntry?.createTime"><dt>添加时间</dt><dd>{{ formatProjectDate(previewEntry.createTime) }}</dd></template>
            </dl>
            <div v-if="selected?.linkedElements?.length && locationRoute.query.previewFrom !== 'elements'" class="preview-links asset-linked-elements">
              <h3>关联元素</h3>
              <button v-for="link in selected.linkedElements" :key="link.id + ':' + link.versionId" type="button"
                :aria-label="'查看关联元素 ' + link.name" @click="showLink(link)">
                <IconAt :size="15" /><span>{{ link.name }}</span><small>{{ link.alias }}</small><span aria-hidden="true">›</span>
              </button>
            </div>
            <div class="asset-preview-location">
              <span>所在文件夹</span>
              <div v-if="previewLocation.ready.value" class="asset-location-path" aria-label="所在文件夹路径">
                <Button v-for="folder in previewLocation.path.value" :key="folder.id" variant="ghost" class="asset-location-chip" :data-studio-hint="folder.name" @click="openAssetFolder(folder.id)">
                  <FolderIcon :size="16" :class="'folder-color-' + folder.color" />
                  <span>{{ folder.name }}</span>
                </Button>
                <Button v-if="!previewLocation.path.value.length" variant="ghost" class="asset-location-chip" @click="openAssetFolder(null)">
                  <FolderIcon :size="16" class="folder-color-lime" />
                  <span>项目根目录</span>
                </Button>
              </div>
              <p v-else class="muted">暂无法获取所在目录</p>
            </div>
          </section>
          <div v-show="previewTab === 'comments'" id="asset-preview-comments" class="asset-preview-comments" role="tabpanel" aria-labelledby="asset-preview-comments-tab">
      <MediaComments @count="updateCommentCount" :timecode="previewTimecode" :playback-time="playbackTime" @seek="seekPlayback" @pause="previewPlayer?.pause()" @timeline="videoComments = $event" sidebar :project-id="projectId" :fullscreen="previewExpanded" :canvas-host="previewTab === 'comments' || previewExpanded ? commentCanvasHost : undefined" :canvas-transform="previewExpanded && selected?.mediaType === 'image' ? { scale: fullscreenImageScale, x: imageOffset.x, y: imageOffset.y } : undefined" :source-width="selected?.file.width || undefined" :source-height="selected?.file.height || undefined"
        :visible="visible !== false"
        ref="comments"
        v-if="selected"
        :key="selected.currentVersionId"
        :target="{ assetVersionId: selected.currentVersionId }"
        :media-kind="selected.mediaType"
      />
          </div>
          <div v-if="selected && previewTab === 'info'" class="asset-preview-actions">
            <div v-if="selected.mediaType === 'video'" class="asset-preview-action-row">
              <ElPopover v-model:visible="videoMenuOpen" trigger="click" placement="top" :width="180" popper-class="asset-menu-popper">
                <template #reference><Button variant="outline" :disabled="!canGenerate || !projectActions?.includes('asset:reference')">用此视频创作 ▾</Button></template>
                <span v-if="videoMenu.loading.value">正在读取视频模型…</span>
                <span v-else-if="videoMenu.error.value" role="alert">{{ videoMenu.error.value }}</span>
                <span v-else-if="!videoMenu.modelFor()">暂无可用的视频参考模型</span>
                <button v-if="videoMenu.modelFor()" class="asset-menu-item" @click="usePreview('video')">作为参考</button>
                <button v-if="videoMenu.modelFor('edit')" class="asset-menu-item" @click="usePreview('video', 'edit')">编辑此视频</button>
                <button v-if="videoMenu.modelFor('extend')" class="asset-menu-item" @click="usePreview('video', 'extend')">延长此视频</button>
              </ElPopover>
            </div>
            <div v-if="selected.mediaType === 'image'" class="asset-preview-action-row">
              <Button :disabled="!canGenerate || !projectActions?.includes('asset:reference')" data-studio-hint="将此图片添加为视频参考素材" @click="usePreview('video')"><IconMovie :size="18" />用于视频创作</Button>
              <Button variant="outline" :disabled="!canGenerate || !projectActions?.includes('asset:reference') || selected.mediaType !== 'image'" data-studio-hint="将此图片添加为图片参考素材" @click="usePreview('image')"><IconPhoto :size="18" />用于图片创作</Button>
            </div>
            <div class="asset-preview-action-row">
              <Button variant="outline" :disabled="!canDownload || previewDownload.pending.value" :data-studio-hint="canDownload ? '下载原素材' : '暂无下载权限'" @click="downloadPreview"><IconDownload :size="18" />{{ previewDownload.pending.value ? '下载中…' : '下载' }}</Button>
              <Button variant="outline" class="asset-preview-delete" :disabled="actionsLocked || !selected.allowedActions?.includes('asset:remove')" :data-studio-hint="selected.allowedActions?.includes('asset:remove') ? '移入回收站' : '暂无删除权限'" @click="deletePreview"><IconTrash :size="16" />删除</Button>
              <Button variant="outline" :disabled="!canCreateElement || !['image','video','audio'].includes(selected.mediaType)" @click="elementSource = selected"><IconAt :size="16" />创建元素</Button>
            </div>
          </div>
        </aside>
      </div>
    </ElDialog>
    <GenerationDetail v-model="progressJob" />
  </section>
</template>



