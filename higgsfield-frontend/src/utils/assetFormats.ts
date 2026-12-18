export const documentFormats = {
  pdf: 'application/pdf', txt: 'text/plain', md: 'text/markdown', html: 'text/html',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
} as const
export const assetMediaLabels = { image: '图片', video: '视频', audio: '音频' } as const
export type AssetFileType = keyof typeof assetMediaLabels | keyof typeof documentFormats
export function fileTypeLabel(type: AssetFileType) {
  const labels: Partial<Record<AssetFileType, string>> = assetMediaLabels
  return labels[type] ?? type.toUpperCase()
}
export const assetAccept = 'image/png,image/jpeg,image/webp,.heic,.heif,video/mp4,video/webm,.mov,.mp3,.wav,.pdf,.txt,.md,.html,.docx,.pptx'
export function assetUploadMime(file: Pick<File, 'name' | 'type'>): string {
  const suffix = file.name.split('.').pop()?.toLowerCase() || ''
  // 扩展名只用于浏览器MIME兼容；实际内容仍由服务端校验。
  if (suffix === 'heic' || suffix === 'heif') return 'image/' + suffix
  if (suffix === 'mov') return 'video/quicktime'
  if (suffix === 'mp3') return 'audio/mpeg'
  if (suffix === 'wav') return 'audio/wav'
  if (suffix in documentFormats) return documentFormats[suffix as keyof typeof documentFormats]
  return ['image/png', 'image/jpeg', 'image/webp', 'image/heic', 'image/heif', 'video/quicktime', 'video/mp4', 'video/webm'].includes(file.type) ? file.type : ''
}
export function assetExtension(mime: string): string {
  const formats: Record<string, string> = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/heic': 'heic', 'image/heif': 'heif', 'video/quicktime': 'mov', 'video/mp4': 'mp4', 'video/webm': 'webm', 'audio/mpeg': 'mp3', 'audio/wav': 'wav' }
  for (const [extension, value] of Object.entries(documentFormats)) formats[value] = extension
  return formats[mime] ? '.' + formats[mime] : ''
}

// 统一处理素材卡片、详情预览及元素压缩包的扩展名，保留等价的原始后缀。
export function assetDownloadName(name: string, mime: string) {
  const format = mime.split(';')[0]!.trim().toLowerCase()
  const extension = assetExtension(format)
  if (!extension) return name
  const suffix = extension === '.jpg' ? /\.jpe?g$/i : new RegExp('\\' + extension + '$', 'i')
  const last = name.match(suffix)?.[0]
  // 上传新版本后格式可能已变化，只替换同类媒体后缀，保留名称中的版本号等内容。
  const mediaSuffix = format.startsWith('image/') ? /\.(?:png|jpe?g|webp|heic|heif)$/i
    : format.startsWith('video/') ? /\.(?:mp4|webm|mov)$/i
      : format.startsWith('audio/') ? /\.(?:mp3|wav)$/i : suffix
  let stem = name
  while (mediaSuffix.test(stem)) stem = stem.replace(mediaSuffix, '')
  return (stem || '素材') + (last ?? extension)
}
