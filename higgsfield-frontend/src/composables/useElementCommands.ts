import { computed, provide, ref, shallowRef, watch, type InjectionKey, type Component, type Ref } from 'vue'
import { useEventListener } from '@vueuse/core'
import { IconPin, IconPinnedOff, IconCopyPlus, IconArrowRight, IconCheckbox, IconCopy, IconDownload, IconEye, IconPencil, IconSparkles, IconTrash, IconX } from '@tabler/icons-vue'
import type { ElementRecord } from '@/api/elements'
import type { useContentSelection } from './useContentSelection'

type Selection = ReturnType<typeof useContentSelection>
interface Command {
  label: string
  icon: Component
  run: () => void
  danger?: boolean
  divider?: boolean
  disabled?: boolean
}
interface Menu {
  pinned: (id: string) => boolean
  active: Ref<string>
  anchor: Ref<{ getBoundingClientRect: () => DOMRect } | undefined>
  items: (row?: ElementRecord) => Command[]
  selection: Selection
  range: (id: string) => void
  count: (row: ElementRecord) => number
}
export const elementMenuKey: InjectionKey<Menu> = Symbol('elementMenu')

export function useElementCommands(options: {
  rows: () => ElementRecord[]
  selection: Selection
  enabled: () => boolean
  permissions: () => string[]
  duplicate: (row: ElementRecord) => void
  pinned: (id: string) => boolean
  togglePin: (id: string) => void
  view: (row: ElementRecord) => void
  edit: (row: ElementRecord) => void
  use: (rows: ElementRecord[]) => void
  download: (rows: ElementRecord[]) => void
  copy: (rows: ElementRecord[]) => void
  move: (rows: ElementRecord[]) => void
  remove: (row: ElementRecord) => void
  removeSelected: () => void
}) {
  const { selection } = options
  const active = ref('')
  const anchor: Menu['anchor'] = shallowRef()
  const selectedRows = computed(() => options.rows().filter(row => selection.selected.value.includes(row.id)))
  const count = (row: ElementRecord) => selection.selected.value.includes(row.id) ? selectedRows.value.length : 0
  const permitted = (row: ElementRecord, code: string) =>
    options.permissions().includes(code) && row.allowedActions?.includes(code) === true
  function items(row?: ElementRecord) {
    const batch = !row || count(row) > 1
    const targets = !batch && row ? [row] : selectedRows.value
    const list: Command[] = []
    if (!batch && row) list.push({ label: '查看元素', icon: IconEye, run: () => options.view(row) })
    if (!batch && row && permitted(row, 'element:copy') && options.permissions().includes('element:create'))
      list.push({ label: '创建副本', icon: IconCopyPlus, run: () => options.duplicate(row) })
    const hasMedia = targets.every(item => item.media?.length !== 0)
    if (options.permissions().includes('asset:download'))
      list.push({ label: batch ? '下载所选' : '下载', icon: IconDownload, disabled: !hasMedia, run: () => options.download(targets) })
    if (options.permissions().includes('generation:create') && options.permissions().includes('asset:reference'))
      list.push({ label: batch ? '使用所选' : '使用', icon: IconSparkles, disabled: !hasMedia, run: () => options.use(targets) })
    const firstGroup = list.length
    if (!batch && row && permitted(row, 'element:edit'))
      list.push({ label: '编辑元素', icon: IconPencil, run: () => options.edit(row) })
    if (!batch && row) {
      const pinned = options.pinned(row.id)
      list.push({ label: pinned ? '取消固定' : '固定', icon: pinned ? IconPinnedOff : IconPin, run: () => options.togglePin(row.id) })
    }
    if (options.permissions().includes('folder:write') && targets.every(item => permitted(item, 'element:edit')))
      list.push({ label: '移动到', icon: IconArrowRight, run: () => options.move(targets) })
    if (targets.every(item => permitted(item, 'element:copy')))
      list.push({ label: '复制到', icon: IconCopy, run: () => options.copy(targets) })
    if (firstGroup && list[firstGroup]) list[firstGroup]!.divider = true
    if (row && !selection.allSelected.value)
      list.push({ label: '全选当前页', divider: true, icon: IconCheckbox, run: () => selection.selectAll(true) })
    if (row && selection.selected.value.length)
      list.push({ label: '取消选择', icon: IconX, run: () => selection.selectAll(false) })
    if (targets.every(item => permitted(item, 'element:remove')))
      list.push({ label: batch ? '删除所选' : '删除元素', icon: IconTrash, danger: true, divider: true,
        run: () => !batch && row ? options.remove(row) : options.removeSelected() })
    return list
  }
  function range(id: string) {
    const ids = options.rows().map(row => row.id)
    const start = ids.indexOf(selection.selected.value.at(-1) ?? '')
    const end = ids.indexOf(id)
    if (!options.enabled() || end < 0) return
    if (start < 0) return selection.toggle(id, true)
    const span = ids.slice(Math.min(start, end), Math.max(start, end) + 1)
    selection.selected.value = [...new Set([...selection.selected.value, ...span])]
  }
  // 媒体和成员名称异步补齐时，保持用户正在操作的菜单。
  watch([options.enabled, () => options.rows().map(row => row.id).join(',')], () => { active.value = ''; anchor.value = undefined })
  useEventListener(window, 'keydown', event => {
    if (event.defaultPrevented || event.isComposing || event.altKey || !options.enabled() || active.value) return
    const selectAll = (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'a'
    if (!selectAll && (event.key !== 'Escape' || !selection.selected.value.length)) return
    if (event.target instanceof Element && event.target.closest('input,textarea,[contenteditable=true],[role=textbox],[role=combobox]')) return
    if ([...document.querySelectorAll<HTMLElement>('[role=dialog],[role=alertdialog],[role=menu],[role=listbox],.el-message-box')].some(node => node.getClientRects().length)) return
    event.preventDefault()
    selection.selectAll(selectAll)
  })
  provide(elementMenuKey, { pinned: options.pinned, active, anchor, items, selection, range, count })
  return computed(() => selectedRows.value.length ? items() : [])
}
