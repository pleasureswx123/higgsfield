/** 只识别明确描述整段成片的时长，镜头、动作和时间点不参与联动。 */
export function requestedVideoSeconds(prompt: string): number | undefined {
  const number = '(\\d+(?:\\.\\d+)?|[零一二两三四五六七八九十]+)'
  const unit = '(?:秒钟?|s(?:ec(?:ond)?s?)?\\b)'
  const amount = number + '\\s*' + unit
  const filmStyle = '(?:(?:写实|真人|实拍|剧情|纪实|复古|电影感|科幻|卡通|风格)\\s*)*'
  const patterns = [
    new RegExp('(?:生成|制作|创作|输出|拍摄|做)(?:一个|一条|一段|一部|个|段)?\\s*' + amount + '(?:的)?\\s*' + filmStyle + '(?:视频|短片|影片|成片|动画|广告)', 'gi'),
    new RegExp('(?:总时长|成片时长|视频时长|输出时长)(?:为|是|约为|设为|设置为|控制在|[:：])?\\s*' + amount, 'gi'),
    /(?:generate|create|make|produce)\s+(?:an?\s+)?(\d+(?:\.\d+)?)[ -]*(?:seconds?|s)\s+(?:video|clip|film)\b/gi,
  ]
  const text = prompt.normalize('NFKC')
  const values = new Set<number>()
  for (const pattern of patterns) {
    for (const match of text.matchAll(pattern)) {
      if (/(?:不要|不用|不必|别|不需要|do not|don't)\s*$/i.test(text.slice(0, match.index))) continue
      const token = match[1]!.replace(/两/g, '二')
      const digits = '零一二三四五六七八九'
      let value = Number(token)
      if (Number.isNaN(value)) {
        if (/^[一二三四五六七八九]?十[一二三四五六七八九]?$/.test(token)) {
          const [tens, ones] = token.split('十')
          value = (tens ? digits.indexOf(tens) : 1) * 10 + (ones ? digits.indexOf(ones) : 0)
        } else value = token.length === 1 ? digits.indexOf(token) : 0
      }
      if (value > 0 && Number.isFinite(value)) values.add(value)
    }
  }
  if (values.size === 1) return [...values][0]
}
