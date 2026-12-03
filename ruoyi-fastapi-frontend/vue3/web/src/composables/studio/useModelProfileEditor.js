import { computed, onBeforeUnmount, reactive, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import useUserStore from '@/store/modules/user'
import { createModelProfile, readModelCatalog, renameModelProfile } from '@/api/studio/models'

export function useModelProfileEditor(onSaved, liveCatalog = () => false) {
  const user = useUserStore()
  const canWrite = computed(
    () => user.permissions.includes('*:*:*') || user.permissions.includes('model:write')
  )
  const open = ref(false),
    pending = ref(false),
    error = ref(''),
    formRef = ref()
  const form = reactive({ connectionId: '', code: '', displayName: '', kind: 'image' })
  const catalog = ref([]), catalogLoading = ref(false), catalogError = ref('')
  const editingId = ref('')
  let catalogRequest = 0
  async function loadCatalog() {
    const ticket = ++catalogRequest
    catalogLoading.value = true
    catalogError.value = ''
    catalog.value = []
    try {
      const result = await readModelCatalog(form.connectionId)
      if (ticket === catalogRequest) catalog.value = result.data
    } catch (cause) {
      if (ticket === catalogRequest) catalogError.value = cause?.message || '读取供应商模型目录失败'
    } finally {
      if (ticket === catalogRequest) catalogLoading.value = false
    }
  }
  let alive = true,
    signature = '',
    key = ''
  function start(connectionId = '', model = null) {
    if (!alive || pending.value || !canWrite.value) return
    editingId.value = model?.id || ''
    Object.assign(form, { connectionId, code: model?.code || '', displayName: model?.displayName || '', kind: model?.kind || 'image' })
    error.value = ''
    signature = ''
    key = ''
    open.value = true
    if (liveCatalog() && !model) loadCatalog()
  }
  function close() {
    if (!pending.value) {
      catalogRequest++
      open.value = false
      error.value = ''
    }
  }
  async function submit() {
    if (!alive || pending.value || !open.value || !canWrite.value) return
    pending.value = true
    error.value = ''
    try {
      if (!(await formRef.value?.validate().catch(() => false))) return
      if (!alive || !canWrite.value) return
      const payload = {
        connectionId: form.connectionId,
        code: form.code,
        displayName: form.displayName.trim(),
        kind: form.kind,
      }
      const next = JSON.stringify(payload)
      if (next !== signature) {
        signature = next
        key = crypto.randomUUID()
      }
      if (editingId.value) await renameModelProfile(editingId.value, { displayName: payload.displayName }, key)
      else await createModelProfile(payload, key)
      if (alive) {
        open.value = false
        onSaved()
      }
    } catch (cause) {
      if (alive)
        error.value =
          cause instanceof Error ? cause.message : '模型身份登记未确认成功，请核对后重试'
    } finally {
      if (alive) pending.value = false
    }
  }
  onBeforeRouteLeave(() => !pending.value)
  onBeforeUnmount(() => {
    catalogRequest++
    alive = false
  })
  return { editingId, canWrite, open, pending, error, formRef, form, start, close, submit, catalog, catalogLoading, catalogError, loadCatalog }
}
