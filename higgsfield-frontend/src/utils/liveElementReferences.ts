import type { DraftReference } from '@/api/creation'
import type { ReferenceUpdate } from '@/api/references'
import { editPrompt, type PromptDocument } from './promptDocument'

// 仅替换结构化引用紧邻的显示标签，不对用户正文做全局替换。
export function syncElementReferences(project: string, prompt: PromptDocument, refs: DraftReference[], updates: ReferenceUpdate[]) {
  const byRevision = new Map(updates.map(item => [item.elementRevisionId, item]))
  const labels = new Map<string, string>()
  const changed = new Map<string, string>()
  const snapshots = new Set<string>()
  const replacements = new Set<string>()
  const counts = new Map<string, number>()
  for (const item of refs) counts.set(item.referenceKey, (counts.get(item.referenceKey) || 0) + 1)
  const next = refs.map(item => {
    if (!item.elementRevisionId) return item
    const update = byRevision.get(item.elementRevisionId)
    if (!update || update.state === 'unavailable')
      throw new Error('引用的元素已删除或不可访问，请移除后重新选择。')
    const candidate = update.candidate
    const alias = update.alias || candidate?.alias || update.displayName
    if (update.state === 'snapshot') snapshots.add(item.referenceKey)
    if (alias) labels.set(item.referenceKey, alias)
    if (update.state === 'current' || update.state === 'snapshot') return item
    if (!candidate?.elementRevisionId || candidate.projectId !== project ||
        !candidate.allowedMediaRoles.includes(item.mediaRole))
      throw new Error('元素素材类型已变化，请重新选择引用。')
    // 单独引用旧主图时跟随新主图。手选附图和多图组合保留用户指定的版本与顺序。
    const follow = counts.get(item.referenceKey) === 1 && item.assetVersionId === update.previousPrimaryId
    const assetVersionId = follow ? candidate.primaryAssetVersionId : item.assetVersionId
    if (!assetVersionId || !candidate.assetVersionIds.includes(assetVersionId))
      throw new Error('元素中已移除所选素材，请重新选择引用。')
    if (follow && assetVersionId !== item.assetVersionId) {
      replacements.add(item.mediaRole + ':' + assetVersionId)
      changed.set(item.assetVersionId, assetVersionId)
    }
    return { ...item, elementRevisionId: candidate.elementRevisionId, assetVersionId }
  })
  const seen = new Set<string>()
  for (const item of next) {
    const id = item.mediaRole + ':' + item.assetVersionId
    if (seen.has(id) && replacements.has(id))
      throw new Error('新主图与已有素材重复，请移除重复引用。')
    seen.add(id)
  }
  let renamed = false
  const document = editPrompt(prompt, copy => {
    for (const block of copy.content) {
      block.content.forEach((node, index) => {
        if (node.type !== 'mention') return
        const alias = labels.get(node.referenceKey)
        const previous = block.content[index - 1]
        if (!alias || previous?.type !== 'text') return
        // 删除后保留草稿原有标签，不跟随后来复用同名 ID 的其他元素。
        if (snapshots.has(node.referenceKey)) {
          const saved = /@([^@\n]+) $/u.exec(previous.text)?.[1]
          if (saved) labels.set(node.referenceKey, saved)
          return
        }
        const text = previous.text.replace(/@[^@\n]+ $/u, () => '@' + alias + ' ')
        if (text !== previous.text) {
          previous.text = text
          renamed = true
        }
      })
    }
  })
  return { labels, changed, prompt: renamed ? document : prompt, references: next.some((item, i) => item !== refs[i]) ? next : refs }
}
