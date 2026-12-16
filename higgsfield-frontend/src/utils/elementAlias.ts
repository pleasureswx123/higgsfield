import type { ElementCategory } from '@/api/elements'

type Identity = { name: string; category: ElementCategory; label?: string }

export function elementAlias(fields: Identity) {
  const normalize = (value: string) =>
    value
      .normalize('NFKC')
      .trim()
      .toLowerCase()
      .replace(/[^\p{L}\p{N}_-]+/gu, '_')
      .replace(/^_+|_+$/g, '')
  const name = normalize(fields.name)
  if (!name) return fields.name.trim() ? `element_${fields.category}` : ''
  const prefix = { character: 'char', scene: 'scene', prop: 'prop', other: 'element' }[
    fields.category
  ]
  const label = normalize(fields.label || '')
  return Array.from([prefix, name, label].filter(Boolean).join('_')).slice(0, 100).join('')
}

// 历史记录没有生成方式标志，按原字段与系统自动避重后缀识别。
export function usesGeneratedAlias(fields: Identity & { alias: string }) {
  const base = elementAlias(fields)
  if (fields.alias === base) return true
  const suffix = /_([1-9]\d*)$/.exec(fields.alias)
  return !!suffix && Number(suffix[1]) >= 2 &&
    fields.alias === Array.from(base).slice(0, 100 - suffix[0].length).join('') + suffix[0]
}
