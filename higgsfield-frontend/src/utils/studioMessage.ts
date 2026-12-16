import { h } from 'vue'
import { ElMessage } from 'element-plus'

type Tone = 'success' | 'info' | 'warning' | 'error'
const visible = new Set<string>()

interface Action { label: string; run: () => void | Promise<void> }
function show(type: Tone, text: string, action?: Action) {
  const message = text.trim()
  const key = type + ':' + message
  if (!message || visible.has(key)) return
  visible.add(key)
  const handler = ElMessage({
    type, message: action ? h('span', [message, h('button', {
      type: 'button', class: 'studio-message-action',
      onClick: async () => {
        handler.close()
        try { await action.run() }
        catch (cause) { show('error', cause instanceof Error ? cause.message : '操作失败，请重试') }
      },
    }, action.label)]) : message, customClass: 'studio-message', offset: 24,
    duration: type === 'success' && !action ? 2000 : 5000,
    showClose: type !== 'success',
    onClose: () => visible.delete(key),
  })
}

export const studioMessage = {
  success: (text: string, action?: Action) => show('success', text, action),
  info: (text: string) => show('info', text),
  warning: (text: string) => show('warning', text),
  error: (text: string) => show('error', text),
}
