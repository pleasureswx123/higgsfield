// 与当前制作端时间展示一致，按上海自然日分组；不改变服务端分页或业务顺序。
const dayFormatter = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' })
export function groupContentByDate<T extends { createTime: string }>(rows: T[], split: boolean) {
  if (!split) return [{ key: 'all', label: '', rows }]
  const groups = new Map<string, { key: string; label: string; rows: T[] }>()
  for (const row of rows) {
    const date = new Date(row.createTime)
    const key = Number.isFinite(date.getTime()) ? dayFormatter.format(date) : 'unknown'
    let group = groups.get(key)
    if (!group) { group = { key, label: key === 'unknown' ? '日期未知' : key, rows: [] }; groups.set(key, group) }
    group.rows.push(row)
  }
  return Array.from(groups.values())
}

export function contentCardWidth(size = 4) {
  const value = Number.isFinite(size) ? Math.max(1, Math.min(8, Math.round(size))) : 4
  return 120 + value * 20
}

// 按原顺序寻找整体最接近目标高度的分行方式，尾行也参与配平。
export function galleryCardWidths(ratios: number[], width: number, targetHeight: number, gap = 6) {
  if (!ratios.length || !Number.isFinite(width) || width <= 0) return []
  const aspects = ratios.map(value => Number.isFinite(value) && value > 0 ? value : 0.8)
  const maxHeight = targetHeight * 1.15
  const costs = new Array<number>(aspects.length + 1).fill(Infinity)
  const ends = new Array<number>(aspects.length)
  const heights = new Array<number>(aspects.length)
  costs[aspects.length] = 0
  for (let start = aspects.length - 1; start >= 0; start--) {
    let sum = 0
    for (let end = start + 1; end <= aspects.length; end++) {
      sum += aspects[end - 1]
      const count = end - start
      const available = width - (count - 1) * gap
      if (available <= 0 && count > 1) break
      const fillHeight = Math.max(0, available) / sum
      // 中间行继续尝试加入下一张，避免留白使浏览器把下一行的卡片挤进来。
      if (end < aspects.length && fillHeight > maxHeight) continue
      // 尾行需要放大超过 15% 才能铺满时，保持用户设定的尺寸并靠左排列。
      const height = fillHeight > maxHeight ? targetHeight : fillHeight
      const cost = count * (height - targetHeight) ** 2 + costs[end]
      if (cost < costs[start]) {
        costs[start] = cost
        ends[start] = end
        heights[start] = height
      }
      // 继续增加卡片只会让这一行更矮，单行代价已超过最佳总值时无需再试。
      if (height <= targetHeight && count * (height - targetHeight) ** 2 >= costs[start]) break
    }
  }
  const widths: number[] = []
  for (let start = 0; start < aspects.length; start = ends[start]) {
    for (let i = start; i < ends[start]; i++) {
      widths.push(Math.min(width, aspects[i] * heights[start]))
    }
  }
  return widths
}
