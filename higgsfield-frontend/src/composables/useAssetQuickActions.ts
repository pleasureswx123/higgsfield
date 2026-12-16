import { onBeforeUnmount, onDeactivated, ref, shallowRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import { readMedia, type Asset } from '@/api/assets'
import { studioMessage } from '@/utils/studioMessage'
import { useAuthStore } from '@/stores/auth'

function png(source: CanvasImageSource, width: number, height: number) {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')
  if (!ctx || !width || !height) throw new Error('无法读取画面')
  ctx.drawImage(source, 0, 0)
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('无法导出图片')), 'image/png')
  })
}

function waitForVideo(video: HTMLVideoElement, event: 'loadeddata' | 'seeked', signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const timer = setTimeout(fail, 20000)
    function cleanup() {
      clearTimeout(timer)
      signal.removeEventListener('abort', fail)
      video.removeEventListener(event, done)
      video.removeEventListener('error', fail)
    }
    function done() { cleanup(); resolve() }
    function fail() { cleanup(); reject(new Error('无法解码视频')) }
    signal.addEventListener('abort', fail)
    video.addEventListener(event, done)
    video.addEventListener('error', fail)
  })
}

async function videoFrame(blob: Blob, end: boolean, signal: AbortSignal) {
  const video = document.createElement('video')
  const url = URL.createObjectURL(blob)
  try {
    video.muted = true
    video.preload = 'auto'
    video.src = url
    await waitForVideo(video, 'loadeddata', signal)
    if (end) {
      if (!Number.isFinite(video.duration) || video.duration <= 0) throw new Error('视频时长无效')
      // 定位到结束前的最后一毫秒，避免停在播放结束状态。
      video.currentTime = Math.max(0, video.duration - 0.001)
      await waitForVideo(video, 'seeked', signal)
    }
    return await png(video, video.videoWidth, video.videoHeight)
  } finally {
    video.removeAttribute('src')
    video.load()
    URL.revokeObjectURL(url)
  }
}

export function useAssetQuickActions(context: () => string, allowed: () => boolean) {
  const router = useRouter()
  const auth = useAuthStore()
  const frame = shallowRef<{ title: string; file?: File; url?: string; error?: string }>()
  const copying = ref(false)
  const manualLink = ref('')
  let controller: AbortController | undefined
  function reset() {
    controller?.abort()
    controller = undefined
    if (frame.value?.url) URL.revokeObjectURL(frame.value.url)
    frame.value = undefined
    copying.value = false
    manualLink.value = ''
  }
  watch([context, allowed, () => auth.token], reset, { flush: 'sync' })
  onBeforeUnmount(reset)
  onDeactivated(reset)

  async function extract(asset: Asset, label: '首帧' | '尾帧') {
    if (!allowed() || controller) return
    controller = new AbortController()
    const { signal } = controller
    const title = '提取' + label
    frame.value = { title }
    try {
      const blob = await readMedia(asset.currentVersionId, true, signal, () => {})
      if (signal.aborted) return
      const result = await videoFrame(blob, label === '尾帧', signal)
      if (signal.aborted) return
      const file = new File([result], asset.name.replace(/\.[^.]+$/, '').slice(0, 180) + '-' + label + '.png', { type: 'image/png' })
      frame.value = { title, file, url: URL.createObjectURL(file) }
    } catch {
      if (!signal.aborted) frame.value = { title, error: '无法读取视频画面，请确认视频能正常预览后重试。' }
    }
  }

  async function copyImage(asset: Asset) {
    if (!allowed() || controller) return
    if (!navigator.clipboard?.write || typeof ClipboardItem === 'undefined') {
      studioMessage.error('当前浏览器无法复制图片，请使用 HTTPS 或下载图片。')
      return
    }
    controller = new AbortController()
    const { signal } = controller
    copying.value = true
    try {
      // 点击时立即申请剪贴板写入，原图异步读取并统一转为 PNG。
      const data = readMedia(asset.currentVersionId, true, signal, () => {}).then(async blob => {
        signal.throwIfAborted()
        if (blob.type === 'image/png') return blob
        const bitmap = await createImageBitmap(blob)
        try { return await png(bitmap, bitmap.width, bitmap.height) }
        finally { bitmap.close() }
      }).then(blob => { signal.throwIfAborted(); return blob })
      // 权限被拒绝时，浏览器可能根本不会读取尚未完成的图片。
      void data.catch(() => {})
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': data })])
      if (!signal.aborted) studioMessage.success('已复制图片')
    } catch {
      if (!signal.aborted) studioMessage.error('复制失败，请检查剪贴板权限或下载图片。')
    } finally {
      if (!signal.aborted) reset()
    }
  }

  async function copyLink(asset: Asset) {
    // 媒体固定到复制时的版本，文档继续使用项目里的文档阅读器。
    const href = router.resolve(asset.mediaType === 'document'
      ? { path: router.currentRoute.value.path, query: { tab: 'folders', asset: asset.id } }
      : { path: '/media/' + asset.currentVersionId }).href
    const link = new URL(href, window.location.href).href
    try {
      await navigator.clipboard.writeText(link)
      studioMessage.success('已复制素材链接，有项目权限的成员可打开')
    } catch {
      manualLink.value = link
    }
  }
  return { frame, manualLink, copying, extract, copyImage, copyLink, reset }
}
