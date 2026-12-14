<script setup lang="ts">
import { onDeactivated, ref, shallowRef } from 'vue'
import { IconDots } from '@tabler/icons-vue'
import { DropdownMenu, DropdownMenuTrigger, DropdownMenuContent } from '@/components/ui/dropdown-menu'

const props = defineProps<{ compact?: boolean; name: string }>()
const open = ref(false)
const anchor = shallowRef<{ getBoundingClientRect: () => DOMRect }>()

function setOpen(value: boolean) {
  open.value = value
  if (!value) anchor.value = undefined
}

function openAt(event: MouseEvent) {
  if (!props.compact) return
  event.preventDefault()
  const { clientX, clientY } = event
  // 右键使用光标位置，键盘菜单键沿用更多按钮的位置。
  anchor.value = clientX || clientY
    ? { getBoundingClientRect: () => new DOMRect(clientX, clientY, 0, 0) }
    : undefined
  setOpen(true)
}

defineExpose({ openAt })
onDeactivated(() => setOpen(false))
</script>

<template>
  <div v-if="compact" class="asset-card-actions">
    <DropdownMenu :open="open" @update:open="setOpen" :modal="false">
      <DropdownMenuTrigger as-child>
        <button type="button" class="asset-round-action asset-more-trigger" :aria-label="`素材操作 ${name}`"><IconDots :size="16" /></button>
      </DropdownMenuTrigger>
      <DropdownMenuContent :reference="anchor" :align="anchor ? 'start' : 'end'" :collision-padding="8" class="asset-card-dropdown"><slot /></DropdownMenuContent>
    </DropdownMenu>
  </div>
  <div v-else class="asset-card-action-menu"><slot /></div>
</template>
