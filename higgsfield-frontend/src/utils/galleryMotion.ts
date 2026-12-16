// 保留离场卡片的原始位置和尺寸，避免同一行其他卡片重排时它跳到行尾。
export function pinLeavingCard(node: Element) {
  if (!(node instanceof HTMLElement) || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
  const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = node
  Object.assign(node.style, {
    left: offsetLeft + 'px', top: offsetTop + 'px', width: offsetWidth + 'px', height: offsetHeight + 'px',
  })
}
