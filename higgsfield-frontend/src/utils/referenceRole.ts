import type { DraftReference, ModelCapability } from '@/api/creation'
import { isFrame } from '@/composables/useVideoCreationMethod'

export interface RoleOption { role: string; label: string; current: boolean; issue: string }

const originalRole = Symbol('originalRole')
type ImageReference = DraftReference & { [originalRole]?: string }

// 只改用途，保留引用编号、固定修订和顺序。已占用的帧与当前图片互换用途。
export function planReferenceRole(item: ImageReference, role: string, rows: ImageReference[], model: ModelCapability) {
  if (!rows.includes(item) || !model.referenceRules.roles[role]?.maxCount) throw new Error('当前用途不可用')
  const occupied = isFrame(role) ? rows.find(row => row.mediaRole === role) : undefined
  const next = rows.map(row => {
    if (row !== item && row !== occupied) return row
    const previous = row[originalRole] ?? (isFrame(row.mediaRole) ? 'reference_image' : row.mediaRole)
    const target = row === item ? role : item.mediaRole
    return { ...row, [originalRole]: previous, mediaRole: isFrame(target) ? target : previous }
  })
  const ordinary = next.filter(row => ['reference_image', 'reference_person'].includes(row.mediaRole))
  const limit = model.videoReferenceMode?.maxReferenceImages
  if (limit != null && new Set(ordinary.map(row => row.assetVersionId)).size > limit)
    throw new Error(`最多可用 ${limit} 张参考图`)
  for (const name of ['reference_image', 'reference_person']) {
    const count = new Set(ordinary.filter(row => row.mediaRole === name).map(row => row.assetVersionId)).size
    if (count > (model.referenceRules.roles[name]?.maxCount ?? 0)) throw new Error('参考图已达上限')
  }
  return next
}
