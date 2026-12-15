<script setup lang="ts">
import EmptyState from '@/components/shared/EmptyState.vue'
import type { VideoReferenceInput } from '@/api/generations'
import { generationFeedback, generationSubmissionFeedback } from '@/utils/generationFeedback'
import { collectReferenceLimits, referenceLimitNotice } from '@/utils/referenceLimitNotice'
import { image2Estimate } from '@/utils/image2Estimate'
import { h3Estimate } from '@/utils/h3Estimate'
import { seedanceEstimate } from '@/utils/seedanceEstimate'
import { generationRequestPreview } from '@/utils/generationRequestPreview'
import GenerationFeedbackCard from './GenerationFeedbackCard.vue'
import StudioPagination from '@/components/ui/StudioPagination.vue'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/components/ui/dialog'
import { IconX, IconHistory, IconCode, IconChevronDown, IconSparkles } from '@tabler/icons-vue'
import { ElForm, ElFormItem, ElMessage } from 'element-plus'

import { supportsAssetReference, supportsImageEdit, supportsVideoAsset, type UsePreviewAsset } from '@/composables/useVideoAssetMenu'
import { useMaterialReferenceCheck } from '@/composables/useMaterialReferenceCheck'
import { useReferencePreparation } from '@/composables/useReferencePreparation'
import { selectCandidate, seedanceDurationIssue } from '@/utils/draftReferences'
import EstimateDetails from '../creation/EstimateDetails.vue'
import CreationComposer from '@/components/creation/CreationComposer.vue'
import CreationDestination from '@/components/creation/CreationDestination.vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useCreationDock } from '@/composables/useCreationDock'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import Button from '@/components/ui/Button.vue'
import { useElementUse } from '@/composables/useElementUse'
import { useElementGenerationTarget } from '@/composables/useElementGenerationTarget'
import { type CreationMethod, isH3, frameRoles, useVideoCreationMethod } from '@/composables/useVideoCreationMethod'
import { useCreationDraft } from '@/composables/useCreationDraft'
import DraftReferences from './DraftReferences.vue'
import SelectedReference from './SelectedReference.vue'
import type { ReferenceCandidate } from '@/api/references'
import type { DraftReference } from '@/api/creation'
import ComposerPrompt from '@/components/creation/ComposerPrompt.vue'
import { imagePromptIssue, missingPrompt, promptText } from '@/utils/promptDocument'
import { removePromptReference } from '@/utils/promptEditorDocument'
import GenerationDetail from './GenerationDetail.vue'
import type { GenerationActivityState } from '@/composables/useGenerationActivity'
import { useCreationProgress } from '@/composables/useCreationProgress'
import { useImageCreationMethod } from '@/composables/useImageCreationMethod'
import { useVideoReferenceCheck } from '@/composables/useVideoReferenceCheck'
import { useGenerationSubmit } from '@/composables/useGenerationSubmit'
const props = defineProps<{ projectId: string; activity: GenerationActivityState; initialPrompt?: string; initialKind?: 'image' | 'video'; dock?: boolean; landing?: boolean; emptyFolder?: boolean; projectName?: string; canCreateFolder?: boolean; currentFolder?: string | null }>()
const emit = defineEmits<{ assetsChanged: [folders: (string | null)[]]; foldersChanged: [] }>()
const route = useRoute()
const router = useRouter()
const destinationBlock = ref('正在检查保存位置')
const generationLocationBlock = computed(() => props.currentFolder ? '' : destinationBlock.value)
const referencePicker = ref<InstanceType<typeof DraftReferences>>()
const activePanel = ref<'picker' | 'drafts' | 'request'>()
const draftsOpen = computed(() => activePanel.value === 'drafts')
const requestPreviewOpen = computed(() => activePanel.value === 'request')
function syncPicker(open: boolean) {
  if (open) activePanel.value = 'picker'
  else if (activePanel.value === 'picker') activePanel.value = undefined
}
function togglePanel(panel?: 'drafts' | 'request') {
  if (activePanel.value === 'picker') referencePicker.value?.close()
  activePanel.value = activePanel.value === panel ? undefined : panel
}
const dockControls = ref<HTMLElement>()
const { dockFrame, compact, reservedHeight, expand, collapse } = useCreationDock(
  () => !!props.dock, () => props.currentFolder, () => !!activePanel.value,
)
async function toggleDock() {
  togglePanel()
  if (compact.value) expand()
  else collapse()
  await nextTick()
  dockControls.value?.querySelector('button')?.focus({ preventScroll: true })
}
const promptField = ref<InstanceType<typeof ElFormItem>>()
const promptEditor = ref<InstanceType<typeof ComposerPrompt>>()
const {
  body,
  imageEditSelection,
  sourceVideoVersionId,
  folderId,
  replaceConfirmationOpen,
  confirmReplacement,
  kind,
  promptDocument,
  prompt,
  models,
  selected,
  frameRatioLocked,
  loading,
  saving,
  autoSaveError,
  uncertain: draftUncertain,
  locked: draftLocked,
  editingLocked,
  error,
  notice,
  formRef,
  form,
  dirty,
  draft,
  drafts,
  draftPage,
  draftTotal,
  draftsLoading,
  opening,
  protectedReferenceKeys,
  missingModel,
  references,
  loadDrafts,
  openDraft,
  choose,
  chooseModel,
  setParameter,
  changeKind,
  save,
  clearCompletedInput,
  startFreshCreation,
} = useCreationDraft(props.projectId, () => {
  const folder = route.query.folder
  return route.params.id === props.projectId && typeof folder === 'string' && /^[1-9]\d*$/.test(folder)
    ? folder
    : null
}, { prompt: props.initialPrompt, kind: props.initialKind, autoSave: true, pauseAutoSave: () => activePanel.value === 'picker' })
// 文件夹页以当前目录为准；草稿载入完成后再更新归属，让自动保存记录这次变化。
watch([() => props.currentFolder, folderId, opening, draftLocked], () => {
  if (props.currentFolder && !opening.value && !draftLocked.value) folderId.value = props.currentFolder
}, { flush: 'post', immediate: true })
watch(draftsOpen, open => { if (open) void loadDrafts() })
const { imageRole, imageEdit, switchImageMethod, resetImageMethod } = useImageCreationMethod(selected, imageEditSelection, () => imageReferences.value[0]?.assetVersionId ?? null)
const imageReferences = computed(() => {
  const images = references.value.filter(item => item.mediaRole !== 'reference_video' && item.mediaRole !== 'reference_audio')
  if (selected.value?.videoReferenceMode?.adaptiveFrameRatio && images.some(item => item.mediaRole === 'first_frame'))
    return images.sort((a, b) => Number(b.mediaRole === 'first_frame') - Number(a.mediaRole === 'first_frame'))
  if (kind.value === 'image') return images
  return images.sort((a, b) => Number(Boolean(a.elementRevisionId)) - Number(Boolean(b.elementRevisionId)))
})
const originalImage = computed(() => imageEdit.value ? (imageEditSelection.value
  ? imageReferences.value.find(item => item.assetVersionId === imageEditSelection.value?.sourceVersionId)
  : imageReferences.value[0]) : undefined)
watch(references, () => {
  if (opening.value || !imageEdit.value || !imageEditSelection.value?.sourceVersionId) return
  const source = originalImage.value
  if (!source) imageEditSelection.value = { sourceVersionId: null }
  else if (references.value[0] !== source)
    references.value = [source, ...references.value.filter(row => row !== source)].map((row, ordinal) => ({ ...row, ordinal }))
})
const { available: hasMethods, frames, method, inputModel: methodModel, switchMethod: selectMethod, reset: resetMethod } =
  useVideoCreationMethod(selected, references, promptDocument, () => body.value.parameters.omni_reference_task_type, sourceVideoVersionId)
const mediaCheck = useMaterialReferenceCheck(() => methodModel.value, () => references.value)
const referenceSeconds = mediaCheck.seconds
const inputModel = computed(() => methodModel.value && { ...methodModel.value, referenceSeconds: referenceSeconds.value })
function switchMethod(next: CreationMethod) {
  if (next === method.value) return
  selectMethod(next)
  setParameter('omni_reference_task_type', next === 'edit' || next === 'extend' ? next : undefined)
  if (next !== 'extend') setParameter('extend_direction', undefined)
}
const h3TextOnly = computed(() => isH3(selected.value) && method.value === 'free' && references.value.length === 0)
watch([h3TextOnly, () => body.value.parameters.ratio], () => {
  if (h3TextOnly.value && body.value.parameters.ratio === 'adaptive')
    setParameter('ratio', '16:9')
})
const operation = computed(() => hasMethods.value && (method.value === 'edit' || method.value === 'extend'))
const audios = computed(() => references.value.filter(item => item.mediaRole === 'reference_audio'))
const videos = computed(() => references.value.filter(item => item.mediaRole === 'reference_video'))
const sourceVideo = computed(() => operation.value ? videos.value.find(item => item.assetVersionId === sourceVideoVersionId.value) : undefined)
watch(references, () => {
  if (!opening.value && operation.value && sourceVideoVersionId.value && !sourceVideo.value) sourceVideoVersionId.value = null
})
function setSource(item: DraftReference) {
  const rows = [...references.value]
  const previous = sourceVideo.value ?? videos.value[0]
  if (previous) {
    const first = rows.indexOf(previous), next = rows.indexOf(item)
    ;[rows[first], rows[next]] = [rows[next]!, rows[first]!]
  }
  sourceVideoVersionId.value = item.assetVersionId
  references.value = rows.map((row, ordinal) => ({ ...row, ordinal }))
}
function pickSource(anchor: HTMLElement) {
  referencePicker.value?.show('asset', anchor, 'reference_video', true)
}
function chooseOriginalImage(candidate: ReferenceCandidate) {
  const old = originalImage.value
  const version = candidate.assetVersionIds[0]
  if (!version || version === old?.assetVersionId) return
  const rows = [...references.value]
  const index = rows.findIndex(row => row.assetVersionId === version)
  if (index >= 0) {
    if (old) { [rows[0], rows[index]] = [rows[index]!, old] }
    else rows.unshift(...rows.splice(index, 1))
    imageEditSelection.value = { sourceVersionId: version }
    references.value = rows.map((row, ordinal) => ({ ...row, ordinal }))
    return
  }
  const remaining = rows.filter(item => item !== old)
  const next = selectCandidate(remaining, { ...candidate, assetVersionIds: [version] }, 'reference_image', inputModel.value)
  imageEditSelection.value = { sourceVersionId: version }
  if (old && !remaining.some(row => row.referenceKey === old.referenceKey))
    promptDocument.value = removePromptReference(promptDocument.value, remaining, old.referenceKey)
  references.value = [next[next.length - 1]!, ...remaining].map((row, ordinal) => ({ ...row, ordinal }))
}
function chooseSource(candidate: ReferenceCandidate) {
  const version = candidate.assetVersionIds[0]
  const existing = videos.value.find(video => video.assetVersionId === version)
  if (existing) { setSource(existing); return }
  const old = sourceVideo.value
  const remaining = references.value.filter(item => item !== old)
  const next = selectCandidate(remaining, candidate, 'reference_video', inputModel.value)
  const target = next.find(item => item.assetVersionId === version && item.mediaRole === 'reference_video')!
  if (old) removeReference(old)
  references.value = [target, ...next.filter(item => item !== target)].map((row, ordinal) => ({ ...row, ordinal }))
  sourceVideoVersionId.value = version!
}
function moveVideo(index: number, offset: number) {
  const target = videos.value[index + offset]
  if (!target || editingLocked.value || opening.value || generation.locked.value) return
  const rows = [...references.value]
  const from = rows.indexOf(videos.value[index]!), to = rows.indexOf(target)
  ;[rows[from], rows[to]] = [rows[to]!, rows[from]!]
  references.value = rows.map((item, ordinal) => ({ ...item, ordinal }))
}
watch(draft, () => { if (opening.value) resetMethod() })
const frameSlots = computed(() => frameRoles.map(role => ({ role, item: references.value.find(item => item.mediaRole === role) })))
const referenceDurationIssue = computed(() => {
  for (const role of ['reference_video', 'reference_audio']) {
    const ids = new Set(references.value.filter(item => item.mediaRole === role).map(item => item.assetVersionId))
    const seconds = [...ids].reduce((sum, id) => sum + (referenceSeconds.value[id] ?? 0), 0)
    const issue = seedanceDurationIssue(selected.value, seconds, role === 'reference_video' ? '视频' : '音频')
    if (issue) return issue
  }
  return ''
})
const referenceInput = computed<VideoReferenceInput | undefined>(() => {
  if (!selected.value || !references.value.length || opening.value || referenceDurationIssue.value) return
  if (operation.value && !sourceVideo.value) return
  if (frames.value && !isH3(selected.value) && !frameSlots.value[0]?.item) return
  return { projectId: props.projectId, modelVersionId: selected.value.versionId, references: references.value,
    taskType: operation.value ? method.value as 'edit' | 'extend' : undefined,
    extendDirection: method.value === 'extend' ? (body.value.parameters.extend_direction === 'before' ? 'before' : 'after') : undefined }
})
const referenceCheck = useVideoReferenceCheck(() => kind.value === 'video' ? referenceInput.value : undefined)
useReferencePreparation(() => referenceInput.value)
const h3Prompt = computed(() => isH3(selected.value) ? promptText(promptDocument.value) : undefined)
const promptIssue = computed(() => {
  if (kind.value === 'image') return imagePromptIssue(promptDocument.value, references.value)
  return h3Prompt.value && Array.from(h3Prompt.value).length > 7000 ? 'H3 提示词最多 7000 个字符' : ''
})
const promptRequirement = computed(() => {
  if (kind.value === 'image') return missingPrompt(promptDocument.value, imageEdit.value ? 'imageEdit' : 'image')
  // 首尾帧允许仅提供首帧，延长模式由适配器补充延长指令。
  if (!isH3(selected.value) && (frames.value || (operation.value && method.value === 'extend'))) return ''
  return missingPrompt(promptDocument.value, operation.value && method.value === 'edit' ? 'edit' : 'video')
})
const needsEditInstructions = computed(() => operation.value && method.value === 'edit'
  && Boolean(sourceVideo.value && promptRequirement.value))
const referenceNotice = computed(() => mediaCheck.issue.value || referenceDurationIssue.value || referenceCheck.error.value)
const generationBlock = computed(() => promptRequirement.value || promptIssue.value || (imageEdit.value && !originalImage.value ? '请选择要编辑的图片' : '') || (frames.value && isH3(selected.value) && !references.value.length ? '请选择首帧或尾帧' : frames.value && !isH3(selected.value) && !frameSlots.value[0]?.item ? '请先选择首帧' : '') || (operation.value && !sourceVideo.value ? '请添加待处理的视频' : '') || mediaCheck.issue.value || (mediaCheck.checking.value ? '正在检查已选素材…' : '') || referenceDurationIssue.value || referenceCheck.block.value || submissionMaterialBlock.value || generationLocationBlock.value)
function removeSelected(item: DraftReference) {
  if (draftLocked.value || opening.value || generation.locked.value) return
  removeReference(item)
}
function removeDeletedAsset(versionIds: string[]) {
  for (const item of references.value) {
    if (!item.elementRevisionId && versionIds.includes(item.assetVersionId)) removeReference(item)
  }
}
function removeReference(item: DraftReference) {
  const removingOriginal = item === originalImage.value
  if (removingOriginal) imageEditSelection.value = { sourceVersionId: null }
  if (item === sourceVideo.value) sourceVideoVersionId.value = null
  const remaining = references.value.filter(value => removingOriginal ? value !== item : value.referenceKey !== item.referenceKey).map((value, ordinal) => ({ ...value, ordinal }))
  if (!remaining.some(row => row.referenceKey === item.referenceKey))
    promptDocument.value = removePromptReference(promptDocument.value, remaining, item.referenceKey)
  references.value = remaining
}
const elementTarget = useElementGenerationTarget(props.projectId)
watch(
  () => [route.params.id, route.query.draft],
  async () => {
    const id = route.query.draft
    if (
      route.params.id === props.projectId &&
      typeof id === 'string' &&
      /^[1-9]\d*$/.test(id) &&
      draft.value?.id !== id
    ) {
      await openDraft(id)
      // 取消替换时地址栏也回到当前草稿，避免刷新后载入被取消的内容。
      if (route.params.id === props.projectId && route.query.draft === id && draft.value?.id !== id)
        await router.replace({ query: { ...route.query, draft: draft.value?.id } })
    }
  },
  { immediate: true },
)
async function restoreDraft(id: string) {
  await openDraft(id)
  if (draft.value?.id !== id || opening.value || error.value) return
  if (draftsOpen.value) activePanel.value = undefined
  await router.replace({ query: { ...route.query, draft: id } })
}
const promptSession = ref(0)
watch(opening, value => { if (value) promptSession.value++ })
const startingFresh = ref(false)
async function startCreation() {
  if (startingFresh.value || generation.locked.value || generation.generating.value) return
  startingFresh.value = true
  try {
    if (!await startFreshCreation()) return
    resetMethod()
    resetImageMethod()
    promptSession.value++
    if (draftsOpen.value) activePanel.value = undefined
    if (route.query.draft) await router.replace({ query: { ...route.query, draft: undefined } })
    promptEditor.value?.focus()
  } finally {
    startingFresh.value = false
  }
}
const sample = ref(false)
const requestPreview = computed(() => selected.value && generationRequestPreview(selected.value, body.value, references.value, sample.value))
const imageQuote = computed(() => {
  const model = selected.value
  const request = requestPreview.value
  if (model?.requestPreview?.model !== 'mm-imagen2' || !model.requestPreview.native || !request || !('prompt' in request)) return
  if (imageEdit.value && !originalImage.value) return { label: '请选择要编辑的原图', detail: '', steps: [] }
  const params = { ...model.defaultParameters, ...body.value.parameters }
  const ids = [...new Set(references.value.map(ref => ref.assetVersionId))]
  return image2Estimate(model, String(request.prompt), params, ids.map(id => mediaCheck.imageSizes.value[id]), mediaCheck.checking.value)
})
const quote = computed(() => {
  const steps: string[] = []
  if (imageQuote.value) return imageQuote.value
  const label = selected.value?.requestPreview?.model === 'mm-h3'
    ? h3Estimate(selected.value, body.value.parameters, references.value, referenceSeconds.value, mediaCheck.checking.value, steps)
    : seedanceEstimate({
    model: selected.value,
    parameters: body.value.parameters,
    sample: sample.value,
    videoSeconds: videos.value.map(video => referenceSeconds.value[video.assetVersionId]),
    editSourceSeconds: sourceVideo.value && referenceSeconds.value[sourceVideo.value.assetVersionId],
    readingMedia: mediaCheck.checking.value,
  }, steps)
  return { label, steps }
})
const quoteMaterials = computed(() => {
  const seen = new Set<string>()
  return references.value.flatMap(item => {
    const id = item.assetVersionId
    const key = imageQuote.value ? id : id + '/' + item.mediaRole
    if (seen.has(key)) return []
    seen.add(key)
    const size = mediaCheck.imageSizes.value[id]
    const seconds = referenceSeconds.value[id]
    const role = item === originalImage.value ? '编辑原图' : item === sourceVideo.value ? '源视频' :
      ({ first_frame: '首帧', last_frame: '尾帧', reference_video: '参考视频', reference_audio: '参考音频' } as Record<string,string>)[item.mediaRole] || '参考图'
    return [[role, mediaCheck.names.value[id], size && (size.width + ' × ' + size.height), seconds && (seconds + ' 秒')].filter(Boolean).join(' · ')]
  })
})
watch(() => selected.value?.versionId, () => { sample.value = false }, { flush: 'sync' })
const generation = useGenerationSubmit(() =>
  selected.value &&
  body.value.modelVersionId &&
  (!elementTarget.requested.value || (elementTarget.target.value && kind.value === 'image'))
    ? {
        projectId: props.projectId,
        kind: kind.value,
        modelVersionId: body.value.modelVersionId,
        prompt: body.value.prompt,
        ...(sample.value ? { videoStage: 'sample' as const } : {}),
        parameters: sample.value ? { ...body.value.parameters, resolution: '480p' } : body.value.parameters,
        references: references.value,
        folderId: body.value.folderId,
        sourceJobId: body.value.sourceJobId,
        ...(elementTarget.target.value ? { targetElementId: elementTarget.target.value.id } : {}),
        ...(!sample.value && !dirty.value && draft.value
          ? { draftId: draft.value.id, draftRevision: draft.value.revision }
          : {}),
      }
    : undefined,
  () => props.projectId,
)
const quoteIssues = computed(() => generation.quote.value?.valid === false ? generation.quote.value.issues : [])
const otherQuoteIssues = computed(() => quoteIssues.value.filter(issue => !referenceLimitNotice(issue.message)))
const submissionMaterialBlock = computed(() => [generation.error.value, ...quoteIssues.value.map(issue => issue.message)]
  .map(message => referenceLimitNotice(message)).find(Boolean) || '')
watch(() => JSON.stringify([selected.value?.versionId, method.value, references.value, body.value.parameters, body.value.prompt]), () => {
  if (!generation.uncertain.value && referenceLimitNotice(generation.error.value)) generation.error.value = ''
}, { flush: 'sync' })
const materialLimits = computed(() => {
  const messages = [mediaCheck.issue.value, referenceDurationIssue.value, referenceCheck.error.value, promptEditor.value?.referenceLimit,
    generation.error.value, ...quoteIssues.value.map(issue => issue.message), autoSaveError.value, error.value]
  if (mediaCheck.issue.value) return mediaCheck.retryable.value ? [] : [mediaCheck.issue.value]
  return collectReferenceLimits(messages, { model: selected.value, references: references.value })
})
const submitError = computed(() => referenceLimitNotice(generation.error.value) ? '' : generation.error.value)
const elementUse = useElementUse(
  props.projectId,
  () => ({
    prompt: promptDocument.value,
    references: references.value,
    model: inputModel.value,
    kind: kind.value,
  }),
  () => draftLocked.value || opening.value || generation.locked.value,
  (value) => {
    promptDocument.value = value.prompt
    references.value = value.references
  },
)
const useAsset: UsePreviewAsset = (asset, targetKind, action, fallback) => {
  if (draftLocked.value || opening.value || generation.locked.value) throw new Error('创作栏正忙，请稍后再试。')
  expand()
  const previousVersion = selected.value?.versionId
  changeKind(targetKind)
  if (kind.value !== targetKind) throw new Error('暂时无法切换创作方式，请稍后再试。')
  if (asset.mediaType === 'image' && targetKind === 'image' && action === 'edit') {
    if (!selected.value || !supportsImageEdit(selected.value)) {
      if (!fallback || !supportsImageEdit(fallback)) throw new Error('暂无可用的图片编辑模型，请检查项目模型配置。')
      chooseModel(fallback)
    }
    if (!imageRole.value?.maxCount) throw new Error('请先选择支持图片编辑的模型。')
    const previous = imageEditSelection.value
    // 自由创作中的第一张参考图不能被当作旧原图移除。
    if (!imageEdit.value) imageEditSelection.value = { sourceVersionId: null }
    try {
      chooseOriginalImage({ files: { [asset.currentVersionId]: asset.file }, kind: 'asset', id: asset.id,
        projectId: props.projectId, displayName: asset.name, assetVersionIds: [asset.currentVersionId],
        allowedMediaRoles: ['reference_image'] })
    } catch (error) {
      imageEditSelection.value = previous
      throw error
    }
    ElMessage.success('已带入原图，请填写修改说明后手动生成')
    return
  }
  if (asset.mediaType === 'video') {
    if (!selected.value || !supportsVideoAsset(selected.value, action)) {
      if (!fallback || !supportsVideoAsset(fallback, action)) throw new Error('暂无支持此操作的视频模型。')
      chooseModel(fallback)
      if (selected.value?.versionId !== fallback.versionId) throw new Error('请先选择支持此操作的视频模型。')
    }
    if (selected.value?.versionId !== previousVersion) resetMethod()
    switchMethod(action ?? 'free')
  } else {
    if (!selected.value || !supportsAssetReference(selected.value, asset)) {
      if (!fallback || !supportsAssetReference(fallback, asset)) throw new Error('暂无支持此参考素材的模型。')
      chooseModel(fallback)
      if (selected.value?.versionId !== fallback.versionId) throw new Error('请先选择支持此参考素材的模型。')
    }
    if (targetKind === 'image') switchImageMethod(false)
    else switchMethod('free')
  }
  const role = asset.mediaType === 'audio' ? 'reference_audio' : asset.mediaType === 'video' ? 'reference_video' : asset.isFictionalPerson && selected.value?.referenceRules.roles.reference_person?.maxCount ? 'reference_person' : 'reference_image'
  if (action && asset.mediaType === 'video') {
    chooseSource({ files: { [asset.currentVersionId]: asset.file }, kind: 'asset', id: asset.id, projectId: props.projectId, displayName: asset.name, assetVersionIds: [asset.currentVersionId], allowedMediaRoles: [role] })
    ElMessage.success('已选为原片')
    return
  }
  const existing = references.value.find(item => item.mediaRole === role && item.assetVersionId === asset.currentVersionId)
  if (!existing) references.value = selectCandidate(references.value, { files: { [asset.currentVersionId]: asset.file }, kind: 'asset', id: asset.id, projectId: props.projectId, displayName: asset.name, assetVersionIds: [asset.currentVersionId], allowedMediaRoles: [role] }, role, inputModel.value, protectedReferenceKeys.value)
  const added = asset.mediaType === 'video' ? '已添加参考视频' : asset.mediaType === 'audio' ? '已添加参考音频' : '已添加参考图片'
  ElMessage.success(added + '，点击生成后才会提交')
}
defineExpose({
  useAsset,
  canSwitchProject: computed(() => !dirty.value && !draftLocked.value && !opening.value && !generation.locked.value && !elementUse.pending.value),
  useElements: elementUse.useElements,
  using: elementUse.pending,
  useError: elementUse.error,
})
const taskId = ref<string>()
const progress = useCreationProgress(props.activity, () => generation.acceptedId.value, folders => emit('assetsChanged', folders), id => { taskId.value = id })
// 发送前阻止重复点击；请求发出后允许新的独立生成。
const trackedTaskId = ref<string>()
watch(() => props.projectId, () => { trackedTaskId.value = undefined })
watch(() => progress.running.value?.id, id => { if (id) trackedTaskId.value = id }, { immediate: true })
const latestSubmitted = computed(() => {
  const id = generation.acceptedId.value || trackedTaskId.value
  // 新任务刚受理、快照尚未返回时，不把上一个任务的结果当成本次结果。
  return progress.rows.value.find(row => row.id === id) || (generation.acceptedId.value ? undefined : progress.running.value)
})
const submissionFeedback = computed(() => latestSubmitted.value ? generationSubmissionFeedback(latestSubmitted.value) : undefined)
const completedInputCleared = new Set<string>()
watch(() => [latestSubmitted.value, generation.sameAsAccepted.value, draftLocked.value, opening.value], () => {
  const row = latestSubmitted.value
  if (!row || row.id !== generation.acceptedId.value || completedInputCleared.has(row.id)
    || generationFeedback(row).tone !== 'success' || !generation.sameAsAccepted.value) return
  // 只清理本次已成功且未再修改的输入，不能覆盖用户正在准备的下一次创作。
  if (!sample.value && clearCompletedInput()) { resetMethod(); resetImageMethod(); completedInputCleared.add(row.id) }
})
const generationBusy = computed(() => Boolean(submissionFeedback.value?.busy))
const buttonLabel = computed(() => generation.submitting.value ? '保存任务…' : generation.checking.value || generation.generating.value ? '检查参数…' : submissionFeedback.value?.label)
const actionLocked = computed(() => draftLocked.value || opening.value || generationBusy.value ||
  generation.locked.value || generation.generating.value || generation.sameAsAccepted.value)
async function checkGeneration() {
  if (generationBlock.value || actionLocked.value) return
  if (elementTarget.requested.value && (!elementTarget.target.value || kind.value !== 'image'))
    return
  if (!(await formRef.value?.validate().catch(() => false)) || actionLocked.value || generationBlock.value) return
  if (props.currentFolder) folderId.value = props.currentFolder
  await generation.generate()
}
const rules = { prompt: [{ max: 50000, message: '提示词不能超过50000字符', trigger: 'blur' }] }
</script>

<template>
  <section class="creation-panel" :class="{ 'creation-dock': dock, 'is-folded': compact, 'creation-landing': landing, 'creation-folder-landing': emptyFolder }">
    <header v-if="landing" class="creation-welcome">
      <span class="creation-eyebrow">创作空间</span>
      <h1>{{ emptyFolder ? '在这里开始新的创作' : '让灵感成为画面' }}</h1>
      <p>描述你的想法，添加参考素材，开始创作图片或视频。</p>
      <div class="creation-guides"><span>输入描述</span><span>添加素材或 @ 元素</span><span>生成并保存到项目</span></div>
    </header>
    <div ref="dockFrame" class="dock-frame" :style="compact && reservedHeight ? { minHeight: reservedHeight + 'px' } : undefined">
    <div class="dock-body">
    <div v-if="!currentFolder" class="creation-save-location dock-extra" :inert="compact"><CreationDestination v-model="folderId" :project-id="projectId" :can-create="canCreateFolder" @generation-block="destinationBlock = $event" @created="emit('foldersChanged')" :disabled="draftLocked || opening || generation.locked.value || generation.generating.value" /></div>
    <Dialog :open="Boolean(generation.quote.value?.unresolvedJobId)" @update:open="value => { if (!value) generation.invalidate() }">
      <DialogContent class="studio-dialog">
        <DialogHeader>
          <DialogTitle>检测到相同的生成请求</DialogTitle>
          <DialogDescription>任务 #{{ generation.quote.value?.unresolvedJobId }} 与本次生成内容相同，结果和费用仍待核实。系统不会自动重试。继续将创建新任务，可能重复计费。</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" :disabled="generation.submitting.value" @click="generation.invalidate()">暂不生成</Button>
          <Button variant="outline" :disabled="generation.submitting.value" @click="generation.submit(generation.quote.value?.unresolvedJobId)">确认再次生成</Button>
          <Button :disabled="generation.submitting.value" @click="taskId = generation.quote.value?.unresolvedJobId; generation.invalidate()">查看原任务</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <Dialog :open="replaceConfirmationOpen" @update:open="value => { if (!value) confirmReplacement(false) }">
      <DialogContent class="studio-dialog">
        <DialogHeader>
          <DialogTitle>替换当前创作内容？</DialogTitle>
          <DialogDescription>将载入所选记录的提示词、参考素材和生成参数，替换创作栏中的当前内容。此操作不会生成或扣费。</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" @click="confirmReplacement(false)">取消</Button>
          <Button @click="confirmReplacement(true)">替换并载入</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <GenerationFeedbackCard v-if="latestSubmitted || progress.awaitingAccepted.value" class="dock-extra" :inert="compact"
      :row="latestSubmitted" :awaiting="progress.awaitingAccepted.value" :error="progress.error.value" :loading="progress.loading.value"
      @refresh="progress.reload()" @detail="taskId = $event" />
    <div class="creation-composer-area">
    <div v-if="dock" ref="dockControls" class="dock-controls">
      <Button v-if="!compact" type="button" variant="ghost" class="dock-collapse" aria-label="收起创作栏"
        data-studio-hint="收起创作栏" aria-expanded="true" @click="toggleDock"><IconChevronDown :size="17" /></Button>
      <Button v-else type="button" variant="ghost" class="dock-summary" aria-label="展开创作栏"
        aria-expanded="false" @click="toggleDock">
        <span class="dock-text">{{ prompt.trim() || (kind === 'video' ? '描述你想创作的视频…' : '描述你想创作的画面…') }}</span>
        <span class="dock-spark"><IconSparkles :size="16" /></span>
      </Button>
    </div>
    <section v-if="requestPreviewOpen" class="creation-expanded request-preview" aria-label="生成请求预览">
      <header><strong>生成请求预览</strong><button type="button" class="creation-history-toggle" aria-label="关闭请求预览" @click="activePanel = undefined"><IconX :size="16" /></button></header>
      <template v-if="requestPreview">
        <small v-if="method === 'edit' && kind === 'video' && !sourceVideo">请选择待编辑的原片。</small>
        <small v-else-if="needsEditInstructions">已指定原片为视频 1，请填写要修改的内容后再生成。</small>
        <small v-else>随创作参数实时更新，素材地址以占位符显示。</small>
        <pre tabindex="0">{{ JSON.stringify(requestPreview, null, 2) }}</pre>
      </template>
      <p v-else>{{ selected ? '当前模型暂未提供请求预览。' : '请选择模型。' }}</p>
    </section>
    <ElForm ref="formRef" :model="form" :rules="rules" class="composer-validation" :inert="compact" @submit.prevent>
    <ElFormItem ref="promptField" prop="prompt" :show-message="false">
    <CreationComposer v-model:prompt="prompt" :kind="kind" :models="models" :selected="selected"
      :has-reference-video="videos.length > 0" :needs-source-video="Boolean(operation && !sourceVideo)" @source-video="pickSource"
      :estimated-cost="quote.label" :estimate-detail="imageQuote?.detail" :needs-edit-instructions="needsEditInstructions" :generation-block="generationBlock" :checking-references="referenceCheck.checking.value || mediaCheck.checking.value" :job-busy="generationBusy" :job-label="buttonLabel" :job-spinning="submissionFeedback?.spinning" :active-task="generation.sameAsAccepted.value && !generationBusy" :h3-text-only="h3TextOnly" :creation-method="hasMethods ? method : undefined" @method="switchMethod" :frame-ratio-locked="frames || frameRatioLocked" v-model:sample="sample" :parameters="sample ? { ...body.parameters, resolution: '480p' } : body.parameters"  :image-edit="imageEdit" @image-method="switchImageMethod" :disabled="editingLocked || opening || generation.locked.value || generation.generating.value"
      :loading="loading" :saving="saving" :checking="generation.generating.value || generation.submitting.value"
      :estimate="generation.visibleEstimate.value ? `${generation.visibleEstimate.value.amount} ${generation.visibleEstimate.value.currency}` : undefined"
      @kind="changeKind" @model="choose" @parameter="setParameter" @reference="(source, anchor) => referencePicker?.show(source, anchor)"
      @generate="checkGeneration">
      <template #estimate-info>
        <EstimateDetails v-if="selected" :model="selected" :models="models" :amount="quote.label" :steps="quote.steps" :materials="quoteMaterials" />
      </template>
      <template #prompt>
        <ComposerPrompt :video-action="operation ? (method === 'edit' ? 'edit' : body.parameters.extend_direction === 'before' ? 'before' : 'after') : undefined" :image-edit="imageEdit" :key="hasMethods ? method : kind" ref="promptEditor" v-model="promptDocument" :references="references" :project-id="projectId" :model="inputModel"
          :context="[kind, promptSession].join('-')" :disabled="editingLocked || opening || generation.locked.value || generation.generating.value"
          @apply="value => { promptDocument = value.prompt; references = value.references }" />
      </template>
      <template #history>
        <button type="button" class="creation-history-toggle" data-studio-hint="已保存的创作参数" aria-label="已保存的创作参数" :aria-expanded="draftsOpen" aria-controls="creation-parameter-history" @click="togglePanel('drafts')"><IconHistory :size="16" /></button>
        <button type="button" class="creation-history-toggle" data-studio-hint="生成请求预览" aria-label="生成请求预览" :aria-expanded="requestPreviewOpen" @click="togglePanel('request')"><IconCode :size="16" /></button>
      </template>
      <template v-if="imageEdit || frames || operation || imageReferences.length || videos.length || audios.length" #images>
        <button v-if="imageEdit && !originalImage && 0 < Math.min(imageRole?.maxCount ?? 0, selected?.referenceRules.maxTotal ?? 0)" type="button" class="frame-picker-button" data-studio-hint="选择要编辑的图片" aria-label="选择要编辑的图片" :disabled="editingLocked || opening || generation.locked.value" @click="referencePicker?.show('asset', $event.currentTarget as HTMLElement, 'reference_image', true)"><span aria-hidden="true">＋</span>原图</button>
        <template v-if="frames">
          <template v-for="({ role, item }, index) in frameSlots" :key="role">
            <span v-if="index" aria-hidden="true" class="frame-direction">→</span>
            <SelectedReference v-if="item" :item="item" :project-id="projectId" :video-model-version="selected?.versionId"
              :protected="protectedReferenceKeys.includes(item.referenceKey)" :disabled="editingLocked || opening || generation.locked.value"
              @source="referencePicker?.show('asset', $event, role)" @remove="removeSelected(item)" />
            <button v-else type="button" class="frame-picker-button" :data-studio-hint="index ? '选择尾帧（可选）' : '选择首帧'" :aria-label="index ? '选择尾帧（可选）' : '选择首帧'" :disabled="editingLocked || opening || generation.locked.value || (!isH3(selected) && index === 1 && !frameSlots[0]?.item)" @click="referencePicker?.show('asset', $event.currentTarget as HTMLElement, role)">
              <span aria-hidden="true">＋</span>{{ index ? '尾帧' : '首帧' }}
            </button>
          </template>
        </template>
        <SelectedReference :project-id="projectId" :video-model-version="selected?.kind === 'video' ? selected.versionId : undefined" v-else v-for="item in imageReferences" :original-image="item === originalImage" @source="referencePicker?.show('asset', $event, 'reference_image', true)" :key="`${item.referenceKey}:${item.assetVersionId}:${item.mediaRole}`" :item="item" :disabled="draftLocked || opening || generation.locked.value" :protected="protectedReferenceKeys.includes(item.referenceKey)" @remove="removeSelected(item)" />
        <template v-if="!frames">
          <button v-if="operation && !sourceVideo" type="button" class="frame-picker-button" :data-studio-hint="method === 'edit' ? '选择待编辑原片' : '选择待延长原片'" :aria-label="method === 'edit' ? '选择待编辑原片' : '选择待延长原片'" :disabled="editingLocked || opening || generation.locked.value || generationBusy" @click="pickSource($event.currentTarget as HTMLElement)">
            <span aria-hidden="true">＋</span>原片
          </button>
          <SelectedReference v-for="(audio, index) in audios" :key="audio.referenceKey" :item="audio" :project-id="projectId" :label="'音频' + (index + 1)" :disabled="editingLocked || opening || generation.locked.value" :protected="protectedReferenceKeys.includes(audio.referenceKey)" @remove="removeSelected(audio)" />
          <SelectedReference v-for="(video, index) in videos" :key="video.referenceKey" :item="video" :project-id="projectId" video
            :edit-source="operation && video === sourceVideo"
            :label="(operation ? video === sourceVideo ? '原片 · 视频 ' : '参考视频 ' : '视频 ') + (index + 1) + (referenceCheck.durations.value[video.assetVersionId] ? ' · ' + Number(referenceCheck.durations.value[video.assetVersionId]) + ' 秒' : '')"
            :video-summary="'已选视频 ' + videos.length + '/' + (selected?.videoReferenceMode?.maxReferenceVideos ?? selected?.referenceRules.roles.reference_video?.maxCount ?? videos.length) + referenceCheck.videoDuration.value"
            :source-action="operation ? video === sourceVideo ? '更换原片' : (sourceVideo ? '与原片互换' : '设为原片') : undefined" @source="video === sourceVideo ? pickSource($event) : setSource(video)" :can-move-earlier="!operation && index > 0" :disabled="editingLocked || opening || generation.locked.value" :protected="protectedReferenceKeys.includes(video.referenceKey)"
            @move-earlier="moveVideo(index, -1)" @remove="removeSelected(video)" />
        </template>
      </template>

      <template #notices>
        <p v-if="promptIssue || promptField?.validateState === 'error'" class="compact-notice project-error" role="alert">{{ promptIssue || promptField?.validateMessage }}</p>
        <section v-if="otherQuoteIssues.length || submitError || generation.uncertain.value || generation.acceptedId.value && (generation.error.value || quoteIssues.length)" class="generation-submit">
          <p v-if="submitError" class="project-error" role="alert">
            {{ submitError }}
          </p>
          <ul v-if="otherQuoteIssues.length">
            <li v-for="(issue, index) in otherQuoteIssues" :key="index">
              {{ issue.message }}
            </li>
          </ul>
          <template v-if="generation.uncertain.value">
            <p role="alert">上次提交结果尚未确认，请确认原请求结果，不要新建生成。待确认请求仅保留在当前登录会话内；请勿刷新页面或退出登录，强制离开后先到任务列表核查。</p>
            <Button :disabled="generation.submitting.value" @click="generation.submit">{{
              generation.submitting.value ? '正在确认…' : '确认原请求结果'
            }}</Button>
          </template>
          <p v-if="generation.acceptedId.value" role="status">
            任务已受理：{{ generation.acceptedId.value }}，后续结果请查看任务详情。
          </p>
          <Button
            v-if="generation.acceptedId.value"
            variant="ghost"
            @click="taskId = generation.acceptedId.value"
            >查看任务详情</Button
          >
        </section>
        <p v-for="message in materialLimits" :key="message" class="compact-notice project-error reference-notice" role="alert">{{ message }}</p>
        <p v-if="referenceNotice && !materialLimits.includes(referenceNotice) && !referenceLimitNotice(referenceNotice)" class="compact-notice project-error" role="alert">
          {{ referenceNotice }} <button v-if="!mediaCheck.issue.value || mediaCheck.retryable.value" type="button" @click="mediaCheck.issue.value ? mediaCheck.retry() : referenceCheck.retry()">重新检查</button>
        </p>
        <p v-if="autoSaveError && autoSaveError.trim() !== referenceNotice.trim() && !referenceLimitNotice(autoSaveError)" class="compact-notice" role="alert">
          {{ autoSaveError }}，内容仍保留。
          <button type="button" :disabled="saving" @click="save(true)">{{ saving ? '正在重试…' : '重试保存' }}</button>
        </p>
        <p v-if="!loading && !models.length" class="compact-notice">暂无已授权模型，请由管理员配置；仍可编写描述、添加参考素材并保存创作参数。</p>
        <p v-if="missingModel" class="compact-notice" role="alert">原模型暂不可用，提示词与参数已保留，请重新选择模型。</p>
        <p v-if="draftUncertain" class="compact-notice" role="alert">创作参数保存结果待确认，请点击重试保存。</p>
        <p v-if="error && !referenceLimitNotice(error) && error !== autoSaveError && error !== referenceNotice" class="compact-notice" role="alert">{{ error }}</p>
      </template>
    </CreationComposer>
    </ElFormItem>
    </ElForm>
    <div v-show="draftsOpen" id="creation-parameter-history" class="creation-expanded">

    <Button variant="outline" :disabled="startingFresh || draftLocked || opening || generation.locked.value || generation.generating.value" @click="startCreation">开始新创作</Button>
    <section
      v-if="elementTarget.requested.value"
      class="creation-element-target"
      aria-label="元素图片生成目标"
    >
      <p v-if="elementTarget.loading.value" role="status">正在核验目标元素…</p>
      <p v-if="elementTarget.error.value" class="project-error" role="alert">
        {{ elementTarget.error.value }}
      </p>
      <p v-if="elementTarget.target.value">
        目标元素：{{ elementTarget.target.value.name }} · @{{ elementTarget.target.value.alias }}
      </p>
      <p class="muted">
        确认图片模式与提示词后点击生成。此入口不会自动生成或覆盖元素；满意作品归档后再加入元素。
      </p>
      <Button
        v-if="kind !== 'image'"
        variant="outline"
        :disabled="draftLocked || opening || generation.locked.value"
        @click="changeKind('image')"
        >切换为图片创作</Button
      >
      <Button
        variant="ghost"
        :disabled="generation.locked.value || elementTarget.loading.value"
        @click="elementTarget.reload"
        >重新核验目标</Button
      >
      <RouterLink :to="elementTarget.returnTo.value">返回元素列表</RouterLink>
    </section>
    <div class="workspace-section-heading creation-drafts-heading">
      <div>
        <h2>已保存的{{ kind === 'image' ? '图片' : '视频' }}创作参数</h2>
        <p class="muted">保存提示词、模型、参数和参考素材；选择一条可载入创作栏继续编辑。</p>
      </div>
      <Button variant="ghost" class="creation-drafts-close" aria-label="关闭创作参数记录" data-studio-hint="关闭" @click="activePanel = undefined"><IconX :size="16" /></Button>
    </div>
    <section class="creation-drafts" aria-label="已保存的创作参数列表">
      <p v-if="draftsLoading" :class="{ 'sr-only': drafts.length }" role="status">读取中…</p>
      <EmptyState v-else-if="!drafts.length">当前项目暂无已保存的{{ kind === 'image' ? '图片' : '视频' }}创作参数。</EmptyState>
      <ul>
        <li v-for="item in drafts" :key="item.id">
          <button
            type="button"
            :disabled="draftLocked || opening || generation.locked.value"
            @click="restoreDraft(item.id)"
          >
            <strong>{{ item.kind === 'image' ? '图像' : '视频' }}</strong
            ><span>{{ item.promptExcerpt || '空白提示词' }}</span
            ><time>{{ new Date(item.updateTime).toLocaleString() }}</time>
          </button>
        </li>
      </ul>
      <StudioPagination
        v-if="draftTotal > 0"
        v-model:current-page="draftPage"
        :page-size="10"
        :total="draftTotal"
        size="small"
        layout="total,prev,pager,next"
        @current-change="loadDrafts"
      />
    </section>
    <span v-if="opening" class="sr-only" role="status">正在载入创作参数…</span>
    <p v-if="notice" role="status">{{ notice }}</p>
    </div>
    </div>
    </div>
    </div>
    <DraftReferences :fixed-anchor="dock" :required-media-type="frames || kind === 'image' ? 'image' : undefined" :key="hasMethods ? method : kind" ref="referencePicker" picker-only link-prompt @element-select="(candidate, role) => promptEditor?.insert(candidate, role)" @uploaded="emit('assetsChanged', [body.folderId ?? null])" @picker-open="syncPicker"
      :choose-source="imageEdit ? chooseOriginalImage : chooseSource" :source-version-id="imageEdit ? originalImage?.assetVersionId : sourceVideo?.assetVersionId" @asset-deleted="removeDeletedAsset" :folder-id="body.folderId ?? null" v-model="references" :project-id="projectId"
      :disabled="draftLocked || opening || generation.locked.value" :protected-keys="protectedReferenceKeys" :model="inputModel" />




    <GenerationDetail v-model="taskId" />
  </section>
</template>

<style scoped>

.frame-picker-button, .frame-direction { font-size:12px; }
.frame-direction { align-self:center; color:var(--muted-foreground); }
.frame-picker-button { display:grid; place-content:center; gap:2px; align-self:center; box-sizing:border-box; flex:0 0 var(--composer-thumbnail-size); width:var(--composer-thumbnail-size); height:var(--composer-thumbnail-size); padding:0; line-height:1.2; border:1px dashed var(--border); border-radius:7px; background:var(--surface-hover); color:var(--foreground); cursor:pointer; }
.frame-picker-button:disabled { opacity:.5; cursor:default; }
.creation-history-toggle { display:flex; align-items:center; justify-content:center; padding:6px; border:0; border-radius:6px; background:transparent; color:var(--muted-foreground); cursor:pointer; }
.creation-history-toggle:hover,.creation-history-toggle[aria-expanded="true"] { background:var(--border); color:var(--foreground); }
.creation-history-toggle:focus-visible { outline:2px solid var(--focus); outline-offset:2px; }


.compact-notice button { border:0; background:transparent; color:var(--muted-foreground); cursor:pointer; margin-left:10px; text-decoration:underline; }
.compact-notice { margin:6px 12px; font-size:12px; color:var(--muted-foreground); }
.compact-notice.reference-notice { font-size:12px; line-height:1.4; margin:4px 12px; }
.compact-notice.project-error { padding:0; text-align:start; color:var(--destructive); }
/* 不使用 transform 居中，避免后代固定弹层被限制在创作栏内。 */
.creation-dock { position:sticky; z-index:20; bottom:50px; width:min(100%, 1000px); margin:16px auto 0 !important; overflow:visible; }
.creation-composer-area { position:relative; }
.request-preview header { display:flex; align-items:center; justify-content:space-between; }
.request-preview small { color:var(--muted-foreground); }
.request-preview pre { max-height: min(35vh, 26rem); overflow:auto; white-space:pre-wrap; overflow-wrap:anywhere; margin:8px 0 0; padding:10px; border-radius:8px; background:var(--surface-hover); color:var(--foreground); line-height:1.5; }
.creation-expanded { position:absolute; z-index:20; bottom:100%; inset-inline:0; max-height:55vh; overflow:auto; padding:12px; margin-bottom:8px; font-size:12px; border:1px solid var(--border); border-radius:16px; background:var(--background); box-shadow:0 -12px 40px #0002; }
.creation-dock :deep(.creation-composer-bar) { padding:5px; }
.creation-dock :deep(.composer-main-panel > .composer-tool-strip) { padding-right:36px; }
/* 编辑区保持原宽度，外框从底部中心收放，避免长提示词在动画中反复换行。 */
.creation-dock .dock-frame {
  --dock-motion: 310ms cubic-bezier(.22,.72,.22,1);
  --folded-height:48px;
  display:grid;
  align-content:end;
  grid-template-rows:minmax(var(--folded-height),1fr);
  transition:grid-template-rows var(--dock-motion);
}
.creation-dock .dock-body { min-width:0; min-height:0; display:flex; flex-direction:column; justify-content:flex-end; }
.creation-dock .dock-body > * { flex-shrink:0; }
.creation-dock.is-folded { pointer-events:none; }
.is-folded .dock-frame { grid-template-rows:minmax(var(--folded-height),0fr); }
.dock-controls {
  position:absolute;
  inset:auto 0 0;
  margin-inline:auto;
  width:100%;
  height:100%;
  pointer-events:none;
  background:var(--surface);
  border:1px solid var(--border);
  border-radius:24px;
  box-shadow:0 2px 5px rgb(0 0 0 / 9%), 0 6px 18px rgb(0 0 0 / 13%);
  transition:width var(--dock-motion), height var(--dock-motion), border-radius var(--dock-motion);
}
:root.dark .dock-controls {
  border-top-color:color-mix(in srgb, var(--border), white 14%);
  box-shadow:0 2px 5px rgb(0 0 0 / 24%), 0 6px 18px rgb(0 0 0 / 34%);
}
.is-folded .dock-controls { width:min(100%,500px); height:var(--folded-height); border-radius:15px; }
.creation-dock .composer-validation { position:relative; }
.creation-dock :is(.composer-validation,.dock-extra) { transition:opacity 155ms ease 145ms, visibility 0s 145ms; }
.is-folded :is(.composer-validation,.dock-extra) {
  opacity:0;
  visibility:hidden;
  transition:opacity 105ms ease, visibility 0s 105ms;
}
.dock-controls .ui-button { position:absolute; z-index:3; pointer-events:auto; color:var(--foreground); }
.dock-controls .dock-collapse {
  top:9px; right:13px; width:28px; height:28px; min-height:0; padding:0;
  background:var(--surface-raised); border:1px solid var(--border); border-radius:9px;
  animation:dock-appear 145ms ease 135ms backwards;
}
.creation-composer-area:not(:has(.composer-selected-images)) .dock-collapse { top:-12px; right:24px; }
.creation-dock:not(:has(.composer-selected-images)) .creation-save-location { padding-right:64px; }
.dock-controls .dock-summary {
  inset:3px; height:auto; min-height:0; min-width:0; padding:4px 5px 4px 12px; gap:10px;
  background:var(--surface-raised); border-radius:12px; text-align:left;
  animation:dock-appear 145ms ease 135ms backwards;
}
.dock-text { flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--muted-foreground); font-size:12px; font-weight:500; }
.dock-spark { display:grid; place-items:center; flex:0 0 30px; height:30px; border-radius:9px; background:var(--primary); color:var(--primary-foreground); }
@keyframes dock-appear { from { opacity:0; } }
@media (prefers-reduced-motion:reduce) {
  .creation-dock :is(.dock-frame,.dock-controls,.composer-validation,.dock-extra) { transition:none; }
  .dock-controls .ui-button { animation:none; }
}

.creation-element-target {
  padding: 16px;
  margin-bottom: 16px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--surface-raised);
}
.creation-element-target a {
  color: var(--foreground);
  margin-left: 12px;
}
.generation-submit {
  max-height: 25dvh;
  overflow: auto;
  overflow-wrap: anywhere;
  margin: 6px;
  padding: 8px 12px;
  font-size: 12px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--surface);
}
.creation-panel {
  max-width: 1000px;
  margin: 24px auto;
}
.creation-save-location { display:flex; justify-content:flex-end; padding:0 8px 10px; }
.creation-landing { width:min(960px,calc(100% - 48px)); min-height:calc(100dvh - 110px); display:flex; flex-direction:column; justify-content:center; padding:56px 0 100px; margin:0 auto; }
.creation-welcome { text-align:center; margin-bottom:36px; }
.creation-eyebrow { font-size:12px; letter-spacing:.12em; color:var(--muted-foreground); }
.creation-welcome h1 { margin:16px 0 12px; font-size:clamp(28px,3vw,42px); letter-spacing:-.04em; color:var(--foreground); font-weight:650; }
.creation-welcome p { color:var(--muted-foreground); font-size:14px; }
.creation-guides { display:flex; justify-content:center; flex-wrap:wrap; gap:10px; margin-top:22px; }
.creation-guides span { padding:7px 12px; border:1px solid var(--border); background:var(--surface); border-radius:20px; font-size:12px; color:var(--muted-foreground); }
@media(max-width:800px) { .creation-landing { width:calc(100% - 24px); padding:32px 0 80px; }.creation-welcome { margin-bottom:24px; } }
.creation-drafts {
  margin-bottom: 8px;
  padding: 0;
  border: 0;
  border-radius: 8px;
}
.creation-drafts summary {
  cursor: pointer;
  margin-bottom: 12px;
}
.creation-drafts ul {
  list-style: none;
  padding: 0;
  margin: 0;
}
.creation-drafts li button {
  display: flex;
  gap: 8px;
  width: 100%;
  padding: 8px;
  font-size: 12px;
  line-height: 1.4;
  text-align: left;
  color: var(--foreground);
  background: var(--surface);
  border: 0;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
}
.creation-drafts li button:hover {
  background: var(--surface-hover);
}
.creation-drafts li button:focus-visible {
  outline: 2px solid var(--focus);
}
.creation-drafts li button:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.creation-drafts li span {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.creation-drafts time {
  color: var(--muted-foreground);
  font-size: 12px;
}
/* 只保留校验容器，不呈现第二套表单。 */
.composer-validation :deep(.el-form-item) { margin:0; }
.composer-validation :deep(.el-form-item__content) { display:block; line-height:normal; }
</style>

<style scoped>

.creation-drafts-heading { display:flex; align-items:flex-start; justify-content:space-between; gap:12px; margin:0 0 10px; position:sticky; top:-12px; padding:8px 0; background:var(--background); z-index:1; }
.creation-drafts-heading h2 { font-size:14px; line-height:1.4; margin:0 0 4px; }
.creation-drafts-heading p { font-size:12px; line-height:1.5; margin:0; }
.creation-drafts-close { flex:0 0 28px; width:28px; height:28px; min-height:28px; padding:5px; border-radius:6px; }
.creation-drafts > p { margin:6px 0; font-size:12px; }
.creation-drafts :deep(.el-pagination) { margin-top:8px; --el-pagination-font-size:12px; --el-pagination-button-width:24px; --el-pagination-button-height:24px; }
.creation-drafts :deep(.el-pagination__total),
.creation-drafts :deep(.el-pager li) { font-size:12px; }
</style>
