import type { Ref } from 'vue'
import { recycleElement, type ElementRecord } from '@/api/elements'
import { useBatchAction } from './useBatchAction'
export function useElementBatchDelete(rows: () => ElementRecord[], allowed: () => boolean, refresh: () => Promise<void>, selection?: Ref<string[]>, single = false, onRemoved?: (undo: () => Promise<void>) => void) {
  return useBatchAction(rows, allowed, refresh,
    async (item, key) => {
      const result = await recycleElement(item.id, item.revision, false, key)
      if (single && onRemoved && result?.data?.revision) {
        const restoreKey = crypto.randomUUID()
        onRemoved(async () => {
          if (!allowed()) throw new Error('请在原项目的回收站恢复元素')
          await recycleElement(item.id, result.data.revision, true, restoreKey)
          await refresh()
        })
      }
    },
    item => !item.allowedActions || item.allowedActions.includes('element:remove'),
    '元素', '删除', '元素将进入回收站，30 天内可恢复。原始素材和已有生成结果不受影响，来源素材可用时，草稿保留已引用的版本。', selection, single ? { confirmation: items => ({ title: '删除元素', message: `删除“${items[0]?.name}”？元素将移入回收站，30 天内可恢复。原始素材和已有生成结果不受影响，来源素材可用时，草稿保留已引用的版本。`, button: '删除' }) } : {})
}
