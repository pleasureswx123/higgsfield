import { assetUploadMime } from './assetFormats'
import type { ReferenceFile } from '@/api/references'

/** 浏览器可解码时提前读取尺寸和时长；其余格式使用上传后的服务端探测结果。 */
export async function inspectReferenceFile(file: File): Promise<ReferenceFile> {
  const mimeType = assetUploadMime(file)
  const facts: ReferenceFile = { mimeType, byteSize: String(file.size) }
  const image = mimeType.startsWith('image/')
  if (!image && !/^(audio|video)\//.test(mimeType)) return facts
  const element = image ? new Image() : document.createElement(mimeType.startsWith('audio/') ? 'audio' : 'video')
  const url = URL.createObjectURL(file)
  try {
    await new Promise<void>(resolve => {
      const event = image ? 'load' : 'loadedmetadata'
      const done = () => {
        clearTimeout(timer)
        element.removeEventListener(event, done)
        element.removeEventListener('error', done)
        resolve()
      }
      const timer = setTimeout(done, 2500)
      element.addEventListener(event, done)
      element.addEventListener('error', done)
      if (element instanceof HTMLMediaElement) element.preload = 'metadata'
      element.src = url
    })
    if (element instanceof HTMLImageElement) {
      facts.width = element.naturalWidth
      facts.height = element.naturalHeight
    } else {
      if (Number.isFinite(element.duration)) facts.seconds = element.duration
      if (element instanceof HTMLVideoElement) {
        facts.width = element.videoWidth
        facts.height = element.videoHeight
      }
    }
    return facts
  } finally {
    element.removeAttribute('src')
    if (element instanceof HTMLMediaElement) element.load()
    URL.revokeObjectURL(url)
  }
}
