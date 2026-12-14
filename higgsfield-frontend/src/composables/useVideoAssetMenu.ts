import { ref, watch } from 'vue'
import { getModelCatalog, type ModelCapability } from '@/api/creation'
import type { Asset } from '@/api/assets'
import { useAuthStore } from '@/stores/auth'

export type VideoAssetAction = 'edit' | 'extend'
export type UsePreviewAsset = (asset: Asset, kind: 'image' | 'video', action?: VideoAssetAction, fallback?: ModelCapability) => void

export function supportsVideoAsset(model: ModelCapability, action?: VideoAssetAction) {
  const selectable = model.availability.available || model.availability.reasonCode === 'GENERATION_PREFLIGHT_REQUIRED'
  if (model.kind !== 'video' || !selectable || !model.referenceRules.roles.reference_video?.maxCount) return false
  if (!action) return true
  const rule = model.parametersSchema.properties.omni_reference_task_type
  return !!(model.videoReferenceMode?.adaptiveFrameRatio && model.referenceRules.roles.last_frame?.maxCount &&
    rule && (!rule.enum || rule.enum.includes(action)))
}

export function supportsAssetReference(model: ModelCapability, asset: Asset) {
  if (!model.availability.available && model.availability.reasonCode !== 'GENERATION_PREFLIGHT_REQUIRED') return false
  const roles = model.referenceRules.roles
  if (asset.mediaType === 'audio') return model.kind === 'video' && Boolean(roles.reference_audio?.maxCount)
  if (asset.mediaType === 'video') return supportsVideoAsset(model)
  return asset.mediaType === 'image' && Boolean(roles.reference_image?.maxCount ||
    (asset.isFictionalPerson && roles.reference_person?.maxCount))
}

export function supportsImageEdit(model: ModelCapability) {
  return model.kind === 'image' && Boolean(model.referenceRules.roles.reference_image?.maxCount)
    && (model.availability.available || model.availability.reasonCode === 'GENERATION_PREFLIGHT_REQUIRED')
}

export function useVideoAssetMenu(project: () => string, enabled: () => boolean, kind: 'image' | 'video' = 'video') {
  const auth = useAuthStore()
  const models = ref<ModelCapability[]>([])
  const loading = ref(false)
  const error = ref('')
  watch([project, enabled, () => auth.token, () => JSON.stringify(auth.user?.permissions)], async ([id, open, token], _, cleanup) => {
    models.value = []
    error.value = ''
    loading.value = Boolean(open && token)
    if (!open || !token) return
    const controller = new AbortController()
    cleanup(() => controller.abort())
    try {
      const rows: ModelCapability[] = []
      for (let pageNum = 1; ; pageNum++) {
        const page = await getModelCatalog({ projectId: id, kind, pageNum, pageSize: 20 }, controller.signal)
        if (controller.signal.aborted) return
        rows.push(...page.rows)
        if (!page.rows.length || rows.length >= page.total) break
      }
      models.value = rows
    } catch {
      if (!controller.signal.aborted) error.value = '创作模型读取失败，请重新打开菜单。'
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  }, { immediate: true })
  return { loading, error, referenceFor: (asset: Asset) => models.value.find(model => supportsAssetReference(model, asset)),
    modelFor: (action?: VideoAssetAction) => models.value.find(model => kind === 'image' ? supportsImageEdit(model) : supportsVideoAsset(model, action)) }
}
