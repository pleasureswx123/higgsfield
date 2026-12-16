import { computed, ref, watch } from 'vue'
import { useEventListener } from '@vueuse/core'

/** 素材页创作栏的手动切换与滚动收起。 */
export function useCreationDock(docked: () => boolean, folder: () => string | null | undefined, panelOpen: () => boolean) {
  const dockFrame = ref<HTMLElement>()
  const folded = ref(false)
  const compact = computed(() => docked() && folded.value)
  const reservedHeight = ref(0)
  let protectedUntil = 0
  let lastScroll = -Infinity
  let lastY = window.scrollY
  let distance = 0
  let listInputUntil = 0

  // 在列表末尾收起时避免浏览器强制回滚，向上浏览时逐步释放占位。
  function reserveScrollPosition() {
    const page = document.scrollingElement
    if (!page || !dockFrame.value) return
    const remaining = Math.max(0, page.scrollHeight - page.clientHeight - page.scrollTop)
    const height = Math.ceil(dockFrame.value.getBoundingClientRect().height - remaining)
    reservedHeight.value = page.scrollTop > 0 && height > 48 ? height : 0
  }
  function collapse() {
    reserveScrollPosition()
    folded.value = true
  }
  function expand() {
    folded.value = false
    protectedUntil = performance.now() + 1000
    distance = 0
  }
  watch([docked, folder], () => {
    reservedHeight.value = 0
    distance = 0
    listInputUntil = 0
  })

  // 触屏和翻页键没有稳定的悬停目标，记录操作来源，排除切换目录时的页面回滚。
  function trackSource(event: Event) {
    const target = event.target
    const inList = target instanceof Element && target.closest('.folder-workspace')
    listInputUntil = inList || target === document.documentElement || target === document.body
      ? performance.now() + 500 : 0
  }
  const passive = { passive: true, capture: true }
  useEventListener(window, 'touchmove', trackSource, passive)
  useEventListener(window, 'wheel', trackSource, passive)
  useEventListener(window, 'pointerdown', event => {
    // 点击和键盘聚焦触发的浏览器自动滚动不能收起创作栏。
    listInputUntil = event.clientX >= document.documentElement.clientWidth ? Infinity : 0
  }, passive)
  function releaseScrollbar() {
    if (listInputUntil === Infinity) listInputUntil = 0
  }
  useEventListener(window, 'pointerup', releaseScrollbar, passive)
  useEventListener(window, 'pointercancel', releaseScrollbar, passive)
  useEventListener(window, 'blur', releaseScrollbar)
  useEventListener(window, 'keydown', event => {
    if (['PageDown', 'PageUp', 'Home', 'End', 'ArrowDown', 'ArrowUp', ' '].includes(event.key)) trackSource(event)
  }, passive)

  // 按实际页面位移计距，兼容滚轮、触控板、键盘及拖动滚动条。
  useEventListener(window, 'scroll', () => {
    const delta = window.scrollY - lastY
    lastY = window.scrollY
    if (!docked()) return
    if (compact.value) {
      if (reservedHeight.value) reserveScrollPosition()
      return
    }
    const now = performance.now()
    const frame = dockFrame.value
    if (now < protectedUntil || panelOpen() || !frame?.getClientRects().length ||
        now > listInputUntil ||
        frame.matches(':hover') ||
        frame.querySelector('input:focus, textarea:focus, [contenteditable="true"]:focus, [aria-haspopup][aria-expanded="true"]')) {
      distance = 0
      return
    }
    if (now - lastScroll > 300 || delta * distance < 0) distance = 0
    lastScroll = now
    distance += delta
    if (Math.abs(distance) > 60) collapse()
  }, { passive: true })
  return { dockFrame, compact, reservedHeight, expand, collapse }
}
