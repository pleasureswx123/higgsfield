import { computed, ref, watch } from 'vue'
import { readAssetVersion } from '@/api/assets'
import type { DraftReference, ModelCapability } from '@/api/creation'
import type { ReferenceFile } from '@/api/references'
import { referenceFileIssue, isGptImage2 } from '@/utils/draftReferences'

/** 以实际选中的固定版本检查素材，覆盖恢复草稿和切换模型的入口。 */
export function useMaterialReferenceCheck(model: () => ModelCapability | null, references: () => DraftReference[]) {
  const files = new Map<string, ReferenceFile>()
  const names = ref<Record<string, string>>({})
  const checking = ref(false), issue = ref(''), retryable = ref(false), revision = ref(0)
  const imageSizes = ref<Record<string, {width: number; height: number}>>({})
  const seconds = ref<Record<string, number>>({})
  const selection = computed(() => (isGptImage2(model()) || model()?.kind === 'video' || references().some(item => item.elementRevisionId)) ? JSON.stringify(references().map(item =>
    [item.assetVersionId, item.mediaRole, item.elementRevisionId])) : '')
  watch([selection, () => model()?.versionId, () => model()?.inputMethod, revision], async (_, __, cleanup) => {
    const current = model()
    const controller = new AbortController()
    cleanup(() => controller.abort())
    issue.value = ''; checking.value = false; retryable.value = false
    if (!current || !selection.value) return
    files.clear()
    const refs = references()
    if (isGptImage2(current) && refs.some(item => !current.referenceRules.roles[item.mediaRole]?.mediaTypes.includes('image'))) {
      issue.value = '当前模型只支持图片参考，请从创作栏移除不兼容的素材'
      return
    }
    const versions = [...new Set(refs.map(item => item.assetVersionId))]
    const count = new Set(refs.map(item => item.mediaRole + ':' + item.assetVersionId)).size
    const limit = Math.min(16, current.referenceRules.maxTotal, current.referenceRules.roles.reference_image?.maxCount ?? 16)
    if (isGptImage2(current) && count > limit) {
      issue.value = `当前模型最多可选 ${limit} 张图片，请从创作栏移除 ${count - limit} 张。`
      return
    }
    if ((current.menuMeta?.family === 'H3' || current.menuMeta?.aliases?.includes('mm-h3')) && refs.length && refs.every(item => item.mediaRole === 'reference_audio')) {
      issue.value = '请添加至少一张参考图或一段参考视频，与参考音频一起使用'
      return
    }
    if (!versions.length) return
    checking.value = true
    try {
      const contexts = new Map(refs.map(item => [item.assetVersionId + ':' + (item.elementRevisionId || ''), item]))
      await Promise.all([...contexts.values()].map(async item => {
        const id = item.assetVersionId
        const { data } = await readAssetVersion(id, controller.signal, item.elementRevisionId)
        if (!controller.signal.aborted) {
          files.set(id, data.file)
          if (data.file.width && data.file.height)
            imageSizes.value[id] = { width: data.file.width, height: data.file.height }
          names.value[id] = data.name
          if (Number(data.file.seconds) > 0) seconds.value[id] = Number(data.file.seconds)
        }
      }))
      if (controller.signal.aborted) return
      for (const [index, id] of versions.entries()) {
        const file = files.get(id)!
        const reason = referenceFileIssue(file, current)
        if (reason) {
          issue.value = `${names.value[id] || `第 ${index + 1} 项素材`}：${reason}`
          files.delete(id)
          break
        }
      }
    } catch (cause) {
      if (!controller.signal.aborted) {
        const code = (cause as { errorCode?: string })?.errorCode
        issue.value = code === 'REFERENCE_UNAVAILABLE' || code === 'REFERENCE_REVISION_MISMATCH'
          ? '引用的元素已删除或不可用，请恢复元素或重新选择。' : '无法检查已选素材，请重新检查'
        retryable.value = true
      }
    } finally {
      if (!controller.signal.aborted) checking.value = false
    }
  }, { immediate: true, flush: 'sync' })
  return { names, imageSizes, seconds, checking, issue, retryable, retry: () => revision.value++ }
}
