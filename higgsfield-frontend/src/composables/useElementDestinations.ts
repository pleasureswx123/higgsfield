import { ref, watch } from 'vue'
import { listFolders, type Folder } from '@/api/folders'

export function useElementDestinations(project: () => string) {
  const folders = ref<Folder[]>([])
  const error = ref('')
  const busy = ref(false)
  const expanded = ref<string[]>([])
  let reader: AbortController | undefined
  async function load(parentId: string | null = null) {
    if (!project() || busy.value) return
    const controller = reader = new AbortController()
    busy.value = true
    error.value = ''
    try {
      const children: Folder[] = []
      for (let pageNum = 1; ; pageNum++) {
        const result = await listFolders(project(), { folderKind: 'element', parentId, pageSize: 100, pageNum }, controller.signal)
        if (controller.signal.aborted) return
        children.push(...result.rows)
        if (!result.hasNext) break
      }
      folders.value.push(...children)
      if (parentId) expanded.value.push(parentId)
    } catch (cause) {
      if (!controller.signal.aborted) error.value = cause instanceof Error ? cause.message : '目录加载失败'
    } finally {
      if (!controller.signal.aborted) busy.value = false
    }
  }
  async function toggle(folder: Folder) {
    if (!folder.hasChildren || busy.value) return
    if (expanded.value.includes(folder.id)) expanded.value = expanded.value.filter(id => id !== folder.id)
    else if (folders.value.some(item => item.parentId === folder.id)) expanded.value.push(folder.id)
    else await load(folder.id)
  }
  watch(project, (_, __, cleanup) => {
    folders.value = []
    expanded.value = []
    busy.value = false
    error.value = ''
    cleanup(() => reader?.abort())
    void load()
  }, { immediate: true })
  return { folders, expanded, toggle, busy, error }
}
