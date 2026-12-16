import { computed, onActivated, onBeforeUnmount, onDeactivated, ref, watch, type Ref } from 'vue'
import {
  listAssets,
  readMedia,
  readDocumentText,
  type Asset,
  type LibraryEntry,
} from '@/api/assets'
import { assetExtension, type AssetFileType } from '@/utils/assetFormats'
import { useAuthStore } from '@/stores/auth'
import { canRetainList } from '@/utils/listFeedback'
import { libraryWindow } from '@/utils/libraryWindow'

export function useAssetLibrary(
  projectId: string,
  folderId: Ref<string | null>,
  visible: () => boolean = () => true,
) {
  const auth = useAuthStore()
  let active = visible(),
    mountedActive = true
  const rows = ref<LibraryEntry[]>([]),
    total = ref(0),
    page = ref(1),
    search = ref('')
  const creatorId = ref('')
  const creators = ref<Record<string, string>>({})
  const fileType = ref<'' | AssetFileType>(''),
    loading = ref(false),
    error = ref('')
  const lastViewedId = ref<string | null>(null)
  const selected = ref<Asset | null>(null),
    mediaUrl = ref(''),
    mediaError = ref(''),
    mediaLoading = ref(false),
    loadedBytes = ref(0)
  const activity = ref<'' | 'generated' | 'uploaded' | 'liked' | 'downloaded'>('')
  const documentSections = ref<string[]>([])
  const pdfBlob = ref<Blob | null>(null)
  const dates = ref<string[] | null>(null)
  const includeDescendants = ref(true)
  type FilterKey = 'creatorId' | 'search' | 'fileType' | 'activity' | 'dates' | 'includeDescendants'
  function clearFilter(key?: FilterKey) {
    if (!key || key === 'creatorId') creatorId.value = ''
    if (!key || key === 'search') search.value = ''
    if (!key || key === 'fileType') fileType.value = ''
    if (!key || key === 'activity') activity.value = ''
    if (!key || key === 'dates') dates.value = null
    if (!key || key === 'includeDescendants') includeDescendants.value = true
    filter()
  }
  let listController: AbortController | undefined, mediaController: AbortController | undefined
  const pageSize = 30
  const loadingMore = ref(false)
  const moreError = ref('')
  const hasMore = computed(() => rows.value.length > 0 && page.value * pageSize < total.value)
  let loadedQuery = ''

  function refresh() {
    return load(false)
  }
  async function loadMore() {
    if (!hasMore.value || loading.value || loadingMore.value || error.value) return
    await load(true)
  }
  async function load(append: boolean) {
    if (!active || !auth.token) return
    listController?.abort()
    const controller = new AbortController()
    listController = controller
    const params = {
      ...libraryWindow(dates.value),
      folderId: folderId.value,
      includeDescendants: !folderId.value || includeDescendants.value,
      creatorId: creatorId.value || undefined,
      q: search.value,
      fileType: fileType.value || undefined,
      activity: activity.value || undefined,
    }
    const query = JSON.stringify(params)
    const sameQuery = query === loadedQuery
    const target = sameQuery ? page.value + Number(append) : 1
    loadingMore.value = append && sameQuery
    loading.value = !loadingMore.value
    error.value = ''
    moreError.value = ''
    try {
      // 刷新时一次性替换已浏览的范围，避免列表先缩回第一页。
      const next = new Map<string, LibraryEntry>()
      let start = 1
      if (loadingMore.value && rows.value.length === page.value * pageSize) {
        for (const row of rows.value) next.set(row.id, row)
        start = target
      }
      for (let i = start; i <= target; i++) {
        const data = await listAssets(projectId, { ...params, pageNum: i }, controller.signal)
        if (controller.signal.aborted) return
        // 追加期间有新增或删除，原分页边界已移动，重新对齐已加载的范围。
        if (start > 1 && data.total !== total.value) {
          next.clear()
          start = 1
          i = 0
          continue
        }
        for (const row of data.rows) next.set(row.id, row)
        if (i === target || i * pageSize >= data.total) {
          creators.value = data.creators ?? {}
          rows.value = [...next.values()]
          loadedQuery = query
          total.value = data.total
          page.value = i
          break
        }
      }
    } catch (cause) {
      if (controller.signal.aborted) return
      if (!sameQuery || !canRetainList(cause)) {
        rows.value = []
        total.value = 0
        page.value = 1
        loadedQuery = ''
      }
      const message = cause instanceof Error ? cause.message : '素材加载失败'
      if (loadingMore.value && rows.value.length) moreError.value = message
      else error.value = message
    } finally {
      if (!controller.signal.aborted) {
        loading.value = false
        loadingMore.value = false
      }
    }
  }
  function closePreview() {
    mediaController?.abort()
    if (mediaUrl.value) URL.revokeObjectURL(mediaUrl.value)
    mediaUrl.value = ''
    documentSections.value = []
    pdfBlob.value = null
    selected.value = null
    mediaLoading.value = false
  }
  async function openMedia(asset: Asset, download = false) {
    if (!active || !auth.token) return
    closePreview()
    selected.value = asset
    mediaError.value = ''
    loadedBytes.value = 0
    mediaLoading.value = true
    const controller = new AbortController()
    mediaController = controller
    try {
      if (
        !download &&
        asset.mediaType === 'document' &&
        asset.file.mimeType !== 'application/pdf'
      ) {
        const result = await readDocumentText(asset.currentVersionId, controller.signal)
        if (!controller.signal.aborted) { documentSections.value = result.data.sections; lastViewedId.value = asset.id }
        return
      }
      const blob = await readMedia(asset.currentVersionId, download, controller.signal, (value) => {
        if (!controller.signal.aborted) loadedBytes.value = value
      })
      if (controller.signal.aborted) return
      if (!download) lastViewedId.value = asset.id
      if (!download && asset.file.mimeType === 'application/pdf') {
        pdfBlob.value = blob
        return
      }
      mediaUrl.value = URL.createObjectURL(blob)
      if (download) {
        const anchor = document.createElement('a')
        const extension = assetExtension(asset.file.mimeType)
        anchor.href = mediaUrl.value
        anchor.download = asset.name.toLowerCase().endsWith(extension)
          ? asset.name
          : asset.name + extension
        anchor.click()
      }
    } catch (cause) {
      if (!controller.signal.aborted)
        mediaError.value = cause instanceof Error ? cause.message : '媒体读取失败'
    } finally {
      if (!controller.signal.aborted) mediaLoading.value = false
    }
  }
  function filter() {
    page.value = 1
    void refresh()
  }
  watch(
    folderId,
    () => {
      closePreview()
      includeDescendants.value = true
      rows.value = []
      filter()
    },
    { immediate: true },
  )
  function clear() {
    page.value = 1
    loadedQuery = ''
    loadingMore.value = false
    moreError.value = ''
    creators.value = {}
    creatorId.value = ''
    lastViewedId.value = null
    listController?.abort()
    rows.value = []
    total.value = 0
    loading.value = false
    error.value = ''
    closePreview()
    mediaError.value = ''
    loadedBytes.value = 0
  }
  function suspend() {
    if (!active) return
    active = false
    listController?.abort()
    loading.value = false
    loadingMore.value = false
    mediaController?.abort()
    mediaLoading.value = false
  }
  function resume() {
    if (active || !mountedActive || !visible()) return
    active = true
    void refresh()
    if (selected.value) void openMedia(selected.value)
  }
  onDeactivated(() => {
    mountedActive = false
    suspend()
    clear()
  })
  onActivated(() => {
    mountedActive = true
    resume()
  })
  watch(
    visible,
    (value) => {
      if (value) resume()
      else suspend()
    },
    { flush: 'sync' },
  )
  watch(
    () => [auth.token, JSON.stringify(auth.user?.permissions || [])],
    () => {
      clear()
      if (active) void refresh()
    },
    { flush: 'sync' },
  )
  onBeforeUnmount(() => {
    active = false
    clear()
  })
  return {
    rows,
    total,
    page,
    hasMore,
    loadMore,
    loadingMore,
    moreError,
    search,
    creators,
    creatorId,
    fileType,
    dates,
    includeDescendants,
    activity,
    loading,
    error,
    refresh,
    filter,
    clearFilter,
    lastViewedId,
    selected,
    mediaUrl,
    documentSections,
    pdfBlob,
    mediaError,
    mediaLoading,
    loadedBytes,
    openMedia,
    closePreview,
  }
}
