<script setup lang="ts">
import { onDeactivated, ref } from 'vue'
import { IconDots } from '@tabler/icons-vue'
import { DropdownMenu, DropdownMenuTrigger, DropdownMenuContent } from '@/components/ui/dropdown-menu'

defineProps<{ compact?: boolean; name: string }>()
const open = ref(false)
onDeactivated(() => { open.value = false })
</script>

<template>
  <div v-if="compact" class="asset-card-actions">
    <DropdownMenu v-model:open="open" :modal="false">
      <DropdownMenuTrigger as-child>
        <button type="button" class="asset-round-action asset-more-trigger" :aria-label="`素材操作 ${name}`"><IconDots :size="16" /></button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" :collision-padding="8" class="asset-card-dropdown"><slot /></DropdownMenuContent>
    </DropdownMenu>
  </div>
  <div v-else class="asset-card-action-menu"><slot /></div>
</template>
