export async function copyText(text: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    return navigator.clipboard.writeText(text)
  }

  // 内网 HTTP 页面可能没有剪贴板接口，临时输入框需放在当前弹窗的焦点范围内。
  const previous = document.activeElement
  const field = document.createElement('textarea')
  field.value = text
  field.style.position = 'fixed'
  field.style.opacity = '0'
  const parent = previous?.parentElement ?? document.body
  parent.appendChild(field)
  try {
    field.select()
    if (!document.execCommand('copy')) throw new Error('复制失败')
  } finally {
    field.remove()
    if (previous instanceof HTMLElement) previous.focus({ preventScroll: true })
  }
}
