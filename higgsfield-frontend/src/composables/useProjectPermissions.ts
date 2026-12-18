import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { readProjectPermissions, saveProjectPermissions, type PermissionMatrix, type PermissionScope } from '@/api/projectPermissions'

export function useProjectPermissions(id: string, changed: () => void) {
  const matrix = ref<PermissionMatrix>(), draft = ref<Record<string, Record<string, PermissionScope>>>({})
  const loading = ref(false), saving = ref(false), error = ref(''), notice = ref('')
  const allowCrossCopy = ref(true), allowCrossMove = ref(true)
  const snapshot = () => JSON.stringify([draft.value, allowCrossCopy.value, allowCrossMove.value])
  const baseline = ref(''), dirty = computed(() => snapshot() !== baseline.value && !!matrix.value)
  const groups = computed(() => [...new Set(matrix.value?.rows.map(row => row.group) ?? [])])
  let controller: AbortController | undefined, alive = true, epoch = 0, key = '', previousPayload = ''
  function apply(data: PermissionMatrix) {
    matrix.value = data
    draft.value = Object.fromEntries(data.roles.map(role => [role.code, Object.fromEntries(data.rows.map(row => [row.code, role.permissions[row.code] ?? 'none']))]))
    allowCrossCopy.value = data.allowCrossCopy ?? true
    allowCrossMove.value = data.allowCrossMove ?? true
    baseline.value = snapshot()
  }
  async function load() {
    if (saving.value) return
    if (dirty.value) {
      try { await ElMessageBox.confirm('重新加载会丢弃未保存的权限修改。是否继续？', '重新加载', { confirmButtonText: '重新加载', cancelButtonText: '取消' }) } catch { return }
    }
    controller?.abort(); const current = new AbortController(); controller = current
    loading.value = true; error.value = ''
    try {
      const result = await readProjectPermissions(id, current.signal)
      if (alive && !current.signal.aborted) { apply(result.data); notice.value = '' }
    } catch (cause) { if (!current.signal.aborted) error.value = cause instanceof Error ? cause.message : '加载失败' }
    finally { if (!current.signal.aborted) loading.value = false }
  }
  function reset() {
    if (!matrix.value?.canEdit || saving.value) return
    allowCrossCopy.value = allowCrossMove.value = true
    for (const role of matrix.value.roles) {
      if (role.code === 'owner') continue
      for (const row of matrix.value.rows.filter(row => row.editable)) draft.value[role.code]![row.code] = role.defaults[row.code] ?? 'none'
    }
    notice.value = dirty.value ? '已恢复默认设置，尚未保存' : '当前权限已是默认设置，无需保存'
  }
  function changePermission(role: string, code: string, value: PermissionScope) {
    if (!matrix.value?.canEdit || saving.value) return
    if (['asset:edit', 'element:edit'].includes(code) && role === 'admin') return
    if (['asset:edit', 'element:edit', 'asset:remove', 'element:remove', 'content:review'].includes(code) &&
        (role === 'viewer' || (role === 'producer' && value === 'project'))) return
    if (role === 'viewer' && ['folder:write', 'element:copy', 'asset:create', 'element:create', 'asset:upload'].includes(code)) return
    const roles = ['viewer', 'producer', 'admin'], ranks = { none: 0, own: 1, project: 2 }
    const index = roles.indexOf(role)
    if (index < 0) return
    const inherited = roles.slice(0, index).some(lower => ranks[draft.value[lower]?.[code] ?? 'none'] > ranks[value])
    if (inherited) { notice.value = '高级角色不能少于低级角色的权限，请先调整低级角色。'; return }
    draft.value[role]![code] = value
    for (const higher of roles.slice(index + 1)) {
      if (ranks[draft.value[higher]?.[code] ?? 'none'] < ranks[value]) draft.value[higher]![code] = value
    }
    notice.value = dirty.value ? '权限已调整，尚未保存' : ''
  }
  async function save() {
    if (!matrix.value?.canEdit || saving.value || !dirty.value) return
    // 只提交修改项，切换跨项目开关时保留角色原有的权限继承关系。
    const overrides: Record<string, Record<string, PermissionScope>> = {}
    for (const role of matrix.value.roles) {
      if (role.code === 'owner') continue
      for (const row of matrix.value.rows) {
        const scope = draft.value[role.code]?.[row.code] ?? 'none'
        if (row.editable && scope !== (role.permissions[row.code] ?? 'none')) {
          const changes = overrides[role.code] ??= {}
          changes[row.code] = scope
        }
      }
    }
    const payload = { revision: matrix.value.revision, allowCrossCopy: allowCrossCopy.value, allowCrossMove: allowCrossMove.value, overrides }
    const serialized = JSON.stringify(payload)
    if (serialized !== previousPayload) { key = crypto.randomUUID(); previousPayload = serialized }
    const stamp = epoch; saving.value = true; error.value = ''; notice.value = ''
    try {
      const result = await saveProjectPermissions(id, payload, key)
      if (!alive || stamp !== epoch) return
      apply(result.data); previousPayload = ''; notice.value = '权限已保存，仅对当前项目生效。'; changed()
    } catch (cause) { if (alive && stamp === epoch) error.value = cause instanceof Error ? cause.message : '保存失败' }
    finally { if (stamp === epoch) saving.value = false }
  }
  watch(() => useAuthStore().token, () => { epoch++; controller?.abort(); matrix.value = undefined; draft.value = {}; error.value = ''; saving.value = false }, { flush: 'sync' })
  async function leave() {
    if (saving.value) return false
    if (!dirty.value) return true
    try { await ElMessageBox.confirm('角色权限尚未保存，是否离开？', '未保存的修改', { confirmButtonText: '离开', cancelButtonText: '继续编辑' }); return true } catch { return false }
  }
  onBeforeRouteLeave(leave)
  const unload = (event: BeforeUnloadEvent) => { if (dirty.value || saving.value) { event.preventDefault(); event.returnValue = '' } }
  window.addEventListener('beforeunload', unload)
  onBeforeUnmount(() => { alive = false; controller?.abort(); window.removeEventListener('beforeunload', unload) })
  void load()
  return { matrix, allowCrossCopy, allowCrossMove, draft, groups, dirty, loading, saving, error, notice, load, reset, save, changePermission }
}
