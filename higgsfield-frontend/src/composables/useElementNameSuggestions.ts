import { onBeforeUnmount } from 'vue'
import { listElements } from '@/api/elements'

export function useElementNameSuggestions(context: () => { projectId: string; elementId: string | null }) {
  let pending: AbortController | undefined
  onBeforeUnmount(() => pending?.abort())
  return async (query: string, done: (rows: { value: string }[]) => void) => {
    pending?.abort()
    const { signal } = pending = new AbortController()
    const { projectId, elementId } = context()
    try {
      const { rows } = await listElements(projectId, { pageNum: 1, pageSize: 20, q: query.trim() }, signal)
      if (signal.aborted || projectId !== context().projectId || elementId !== context().elementId) return
      const names = new Set(rows.filter(row => row.id !== elementId && row.name.includes(query.trim())).map(row => row.name))
      done(Array.from(names, value => ({ value })))
    } catch {
      if (!signal.aborted) done([])
    }
  }
}
