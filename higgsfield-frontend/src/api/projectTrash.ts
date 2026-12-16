import { request, requestBlob } from './client'
import { recycleAsset } from './assets'
import { recycleElement } from './elements'
import { actOnFolder } from './folders'

export type TrashKind = 'asset' | 'element' | 'folder'
export interface TrashEntry {
  id: string
  targetId: string
  kind: TrashKind
  alias?: string
  category?: import('./elements').ElementCategory
  name: string
  revision: string
  deletedTime: string
  restoreUntil: string
  canRestore: boolean
  generated?: boolean
  mediaType?: string
  width?: number | null
  height?: number | null
}
export interface TrashDetail {
  author?: string
  createdTime: string
  folder?: string
  mimeType?: string
  byteSize?: string
  width?: number
  height?: number
  seconds?: number
}
export async function readTrashDetail(projectId: string, id: string, signal: AbortSignal) {
  const response = await request<{ code: number; data: TrashDetail }>({
    url: `/api/v1/projects/${projectId}/trash/${id}/detail`, signal,
  })
  return response.data
}
export function readTrashPreview(projectId: string, id: string, signal: AbortSignal) {
  return requestBlob({ url: `/api/v1/projects/${projectId}/trash/${id}/preview`, signal, timeout: 120000 })
}
export function readTrashThumbnail(projectId: string, id: string, signal: AbortSignal) {
  return requestBlob({ url: `/api/v1/projects/${projectId}/trash/${id}/thumbnail`, signal })
}
export function purgeProjectTrash(projectId: string, entryIds: string[], key: string) {
  return request<{ code: number; data: { count: number } }>({
    url: `/api/v1/projects/${projectId}/trash/purge`, method: 'POST', data: { entryIds },
    headers: { 'Idempotency-Key': key },
  })
}
export async function listProjectTrash(projectId: string, kind: TrashKind, pageNum: number, signal: AbortSignal) {
  const result = await request<{ code: number; rows: TrashEntry[]; total: number; hasNext: boolean }>({
    url: `/api/v1/projects/${projectId}/trash`, params: { kind, pageNum, pageSize: 30 }, signal,
  })
  return { ...result, rows: result.rows.map(row => ({ ...row, kind })) }
}
export function restoreProjectTrash(item: TrashEntry, key: string) {
  if (item.kind === 'asset') return recycleAsset(item.targetId, item.revision, true, key)
  if (item.kind === 'element') return recycleElement(item.targetId, item.revision, true, key)
  return actOnFolder(item.targetId, 'restore', { revision: item.revision }, key)
}
