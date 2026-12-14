import type { DraftBody, DraftReference, PromptNode } from '@/api/creation'
export type PromptDocument = DraftBody['prompt']
// 素材提及和编辑器留下的不可见字符不能代替文字描述。
export function missingPrompt(body: PromptDocument, mode: 'image' | 'imageEdit' | 'video' | 'edit' | 'optional'): string {
  if (mode === 'optional' || body.content.some(p => p.content.some(node =>
    node.type === 'text' && /[^\s\u200b-\u200d\ufeff]/u.test(node.text)))) return ''
  return {
    image: '请填写图片提示词，例如画面主体和场景。',
    imageEdit: '请填写图片修改说明，例如要替换的背景。',
    video: '请填写视频提示词，例如主体动作或镜头运动。',
    edit: '请填写视频修改说明，例如要修改和保留的内容。',
  }[mode]
}

export function promptText(body: PromptDocument): string {
  return body.content
    .map((paragraph) =>
      paragraph.content.map((node) => (node.type === 'text' ? node.text : '[引用]')).join(''),
    )
    .join('\n')
}
/** 按图片请求的固定引用顺序计算长度，同一素材版本和角色共用一个图片序号。 */
export function imagePromptIssue(body: PromptDocument, references: DraftReference[]): string {
  const positions = new Map<string, number>()
  const labels = new Map<string, Set<string>>()
  for (const item of [...references].sort((a, b) => a.ordinal - b.ordinal)) {
    const identity = item.assetVersionId + '/' + item.mediaRole
    if (!positions.has(identity)) positions.set(identity, positions.size + 1)
    const names = labels.get(item.referenceKey) ?? new Set<string>()
    names.add(`图片 ${positions.get(identity)}`)
    labels.set(item.referenceKey, names)
  }
  const text = body.content.map(paragraph => paragraph.content.map(node =>
    node.type === 'text' ? node.text : [...(labels.get(node.referenceKey) ?? [])].join('、')
  ).join('')).join('\n')
  const excess = [...text].length - 32000
  return excess > 0 ? `图片提示词最多 32,000 个字符，请删减 ${excess} 个字符。` : ''
}

export function editPrompt(
  body: PromptDocument,
  edit: (copy: PromptDocument) => void,
): PromptDocument {
  const copy: PromptDocument = JSON.parse(JSON.stringify(body))
  edit(copy)
  if (copy.content.length > 200 || copy.content.some((paragraph) => paragraph.content.length > 100))
    throw new Error('最多200个段落，每段最多100个文本或引用片段')
  const nodes = copy.content.flatMap((paragraph) => paragraph.content)
  if (nodes.some((node) => node.type === 'text' && [...node.text].length > 20000))
    throw new Error('单个文本片段最多20000字符')
  if (
    nodes.reduce((size, node) => size + (node.type === 'text' ? [...node.text].length : 0), 0) >
    50000
  )
    throw new Error('提示词总长度不能超过50000字符')
  return copy
}
export function insertPromptNode(
  body: PromptDocument,
  block: number,
  after: number,
  node: PromptNode,
): PromptDocument {
  return editPrompt(body, (copy) => {
    if (!copy.content.length) copy.content.push({ type: 'paragraph', content: [] })
    const paragraph = copy.content[Math.min(Math.max(block, 0), copy.content.length - 1)]!
    paragraph.content.splice(Math.min(Math.max(after + 1, 0), paragraph.content.length), 0, node)
  })
}
