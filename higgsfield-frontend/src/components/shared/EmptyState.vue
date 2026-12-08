<script setup lang="ts">
import { IconInbox } from '@tabler/icons-vue'

defineProps<{ compact?: boolean }>()
</script>

<template>
  <div class="content-empty" :class="{ compact }" role="status">
    <IconInbox class="content-empty-icon" aria-hidden="true" stroke-width="1.5" />
    <div class="content-empty-message"><slot /></div>
  </div>
</template>

<style scoped>
.content-empty {
  box-sizing: border-box;
  display: flex;
  flex: 1 0 auto;
  grid-column: 1 / -1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: clamp(160px, 35dvh, 320px);
  padding: 20px 12px;
  gap: 10px;
  color: var(--muted-foreground);
  text-align: center;
  font-size: 13px;
  line-height: 1.5;
}
.content-empty-icon { width: 32px; height: 32px; flex: none; }
.content-empty-message { max-width: 36em; overflow-wrap: anywhere; }
.content-empty.compact { min-height: 78px; padding: 10px; gap: 6px; }
.compact .content-empty-icon { width: 22px; height: 22px; }
</style>
