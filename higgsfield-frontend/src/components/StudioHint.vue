<script setup lang="ts">
import { onBeforeUnmount, ref, shallowRef } from 'vue'
import { useEventListener, useMutationObserver } from '@vueuse/core'
import { ElTooltip } from 'element-plus'

// 卡片和弹层共用一个提示实例，避免长列表逐项挂载浮层。
const target = shallowRef<HTMLElement>()
const content = ref('')
const visible = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined

function hide() {
  clearTimeout(timer)
  visible.value = false
  target.value = undefined
}

function enter(event: PointerEvent | FocusEvent) {
  if (event instanceof PointerEvent && event.pointerType === 'touch') return
  if (!(event.target instanceof Element)) return
  if (event.type === 'focusin' && !event.target.matches(':focus-visible')) return
  const el = event.target.closest<HTMLElement>('[data-studio-hint]')
  if (el === target.value) return
  hide()
  if (!el?.dataset.studioHint?.trim()) return
  target.value = el
  timer = setTimeout(() => {
    if (!el.isConnected || !el.dataset.studioHint?.trim()) return hide()
    content.value = el.dataset.studioHint
    visible.value = true
  }, 280)
}

function leave(event: PointerEvent | FocusEvent) {
  if (!(event.target instanceof Node) || !target.value?.contains(event.target)) return
  if (event.relatedTarget instanceof Node && target.value.contains(event.relatedTarget)) return
  hide()
}

useMutationObserver(target, () => {
  const text = target.value?.dataset.studioHint
  if (text?.trim()) content.value = text
  else hide()
}, { attributeFilter: ['data-studio-hint'] })
useEventListener(document, 'pointerover', enter, true)
useEventListener(document, 'pointerout', leave, true)
useEventListener(document, 'focusin', enter, true)
useEventListener(document, 'focusout', leave, true)
useEventListener(document, ['pointerdown', 'scroll', 'contextmenu'], hide, true)
useEventListener(document, 'keydown', event => { if (event.key === 'Escape') hide() }, true)
useEventListener(window, 'blur', hide)
onBeforeUnmount(hide)
</script>

<template>
  <ElTooltip virtual-triggering :virtual-ref="target" :visible="visible" :content="content"
    :enterable="false" :show-arrow="false" :offset="8" placement="top" popper-class="studio-hint studio-hint-passive" />
</template>
