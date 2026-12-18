import { onActivated, onBeforeUnmount, onDeactivated, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { readElement, type ElementRecord } from '@/api/elements'
import { readMedia } from '@/api/assets'
import { assetExtension } from '@/utils/assetFormats'
import { archiveMediaName, batchArchiveName, createElementArchive, elementFolder } from '@/utils/elementArchive'
import { useAuthStore } from '@/stores/auth'

/** 下载已保存修订的全部媒体；每个版本仍由媒体接口独立鉴权。 */
export function useElementDownload(
  allowed: () => boolean,
  completed: (ids: string[]) => void = () => {},
) {
  const auth = useAuthStore(),
    pending = ref(false),
    message = ref(''),
    currentName = ref(''),
    loadedBytes = ref(0)
  let active = true,
    epoch = 0,
    stopped = false,
    reader: AbortController | undefined
  const urls = new Map<string, ReturnType<typeof setTimeout>>()
  function release(url: string) {
    clearTimeout(urls.get(url))
    urls.delete(url)
    URL.revokeObjectURL(url)
  }
  function stop() {
    stopped = true
    reader?.abort()
  }
  function clear() {
    stop()
    epoch++
    pending.value = false
    message.value = ''
    currentName.value = ''
    loadedBytes.value = 0
    for (const url of urls.keys()) release(url)
  }
  async function download(values: ElementRecord[]) {
    if (!active || !auth.token || !allowed() || pending.value) return
    const items = [...new Map(values.map((item) => [item.id, { ...item }])).values()]
    if (!items.length) return
    const ticket = epoch
    const controller = new AbortController()
    reader = controller
    const valid = () => ticket === epoch && active && !stopped && !controller.signal.aborted && !!auth.token && allowed()
    stopped = false
    pending.value = true
    message.value = ''
    const folders = new Set<string>()
    let archive: Awaited<ReturnType<typeof createElementArchive>> | undefined
    let file: Blob | undefined
    let filename = ''
    try {
      for (const item of items) {
        if (!valid()) return
        currentName.value = item.name
        loadedBytes.value = 0
        const { data } = await readElement(item.id, controller.signal)
        if (!valid()) return
        const revision = data.currentRevision
        if (data.element.id !== item.id || data.element.projectId !== item.projectId || revision.id !== item.currentRevisionId)
          throw new Error('元素已变化，请刷新后重新选择')
        const media = [...new Map(revision.media.map(row => [row.assetVersionId, row])).values()]
          .sort((a, b) => a.ordinal - b.ordinal)
        if (!media.length) throw new Error('此元素没有可下载素材')
        const folder = elementFolder(data.element.alias, folders)
        if (!archive && (items.length > 1 || media.length > 1)) {
          archive = await createElementArchive()
          filename = items.length > 1 ? batchArchiveName() : folder + '.zip'
        }
        for (const [index, row] of media.entries()) {
          if (!valid()) return
          currentName.value = item.name + '（' + (index + 1) + '/' + media.length + '）'
          loadedBytes.value = 0
          const blob = await readMedia(row.assetVersionId, true, controller.signal, bytes => {
            if (valid()) loadedBytes.value = bytes
          }, undefined, revision.id)
          if (!valid()) return
          const kind = revision.mediaType || 'image'
          const mime = blob.type.split(';')[0]!.toLowerCase()
          if (!blob.size || !mime.startsWith(kind + '/') || !assetExtension(mime))
            throw new Error('文件为空或媒体类型不符，请检查素材')
          if (archive) {
            const source = revision.sourceAssets?.[row.assetVersionId]?.name
            await archive.add(folder + '/' + archiveMediaName(index, source, mime), blob, controller.signal)
          } else {
            filename = folder + '_01' + assetExtension(mime)
            file = blob
          }
        }
      }
      if (!valid()) return
      if (archive) {
        currentName.value = '正在完成打包'
        file = await archive.close()
      }
      if (!valid() || !file) return
      // 整包成功才触发一次下载并清除选择，失败或取消不交付残缺的压缩包。
      const url = URL.createObjectURL(file)
      urls.set(url, setTimeout(() => release(url), 60000))
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = filename
      anchor.click()
      completed(items.map(item => item.id))
      message.value = '已提交浏览器下载，请在下载列表中查看 ' + filename
    } catch (cause) {
      if (valid()) message.value = currentName.value + ' 下载失败：' + (cause instanceof Error ? cause.message : '请重试')
    } finally {
      if (ticket === epoch) {
        if (stopped) message.value = '已停止下载'
        reader = undefined
        pending.value = false
        currentName.value = ''
        loadedBytes.value = 0
      }
    }
  }
  watch(() => auth.token, clear, { flush: 'sync' })
  watch(
    allowed,
    (value) => {
      if (!value) stop()
    },
    { flush: 'sync' },
  )
  watch(() => JSON.stringify(auth.user?.permissions || []), stop, { flush: 'sync' })
  onDeactivated(() => {
    active = false
    stop()
  })
  onActivated(() => {
    active = true
  })
  onBeforeUnmount(() => {
    active = false
    clear()
  })
  onBeforeRouteLeave(() => !pending.value)
  onBeforeRouteUpdate((to, from) => to.fullPath === from.fullPath || !pending.value)
  return { pending, message, currentName, loadedBytes, download, stop }
}
