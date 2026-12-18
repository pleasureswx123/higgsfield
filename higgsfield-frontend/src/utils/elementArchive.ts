import { assetDownloadName } from './assetFormats'

// ZIP 路径仅由平台插入层级。清理路径分隔符、控制字符和 Windows 保留设备名。
function safePart(value: string, limit: number) {
  let name = value.normalize('NFC').replace(/[<>:"/\\|?*\p{Cc}]/gu, '_').trim().replace(/[. ]+$/, '')
  if (/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(name)) name = '_' + name
  const encoder = new TextEncoder()
  let bytes = 0, result = ''
  for (const char of name) {
    bytes += encoder.encode(char).length
    if (bytes > limit) break
    result += char
  }
  return result.replace(/[. ]+$/, '')
}

export function elementFolder(alias: string, used: Set<string>) {
  const base = safePart(alias, 230) || '元素'
  let folder = base
  for (let suffix = 2; used.has(folder.toLowerCase()); suffix++) folder = base + '_' + suffix
  used.add(folder.toLowerCase())
  return folder
}

export function archiveMediaName(index: number, source: string | undefined, mime: string) {
  const name = assetDownloadName(source?.trim() || '素材', mime)
  const dot = name.lastIndexOf('.')
  const stem = dot < 0 ? name : name.slice(0, dot)
  const extension = dot < 0 ? '' : safePart(name.slice(dot), 12)
  return String(index + 1).padStart(2, '0') + '_' + (safePart(stem, 230) || '素材') + extension
}

export function batchArchiveName() {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  }).formatToParts(new Date())
  const time = Object.fromEntries(parts.map(part => [part.type, part.value]))
  return '元素下载_' + time.year + time.month + time.day + '_' + time.hour + time.minute + time.second + '.zip'
}

// 仅打包时加载。媒体已压缩，逐文件写入，避免对整批视频再次压缩。
export async function createElementArchive() {
  const { ZipWriter, BlobWriter, BlobReader } = await import('@zip.js/zip.js')
  const writer = new ZipWriter(new BlobWriter('application/zip'), { level: 0 })
  return {
    add: (path: string, blob: Blob, signal: AbortSignal) =>
      writer.add(path, new BlobReader(blob), { signal, useWebWorkers: false }),
    close: () => writer.close(),
  }
}
