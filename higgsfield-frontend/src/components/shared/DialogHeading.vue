<script setup lang="ts">
import { IconLoader2 } from '@tabler/icons-vue'
defineProps<{ busy?: boolean; title: string; titleId: string; titleClass: string }>()
</script>

<template>
  <div class="dialog-heading">
    <h2 :id="titleId" :class="titleClass">{{ title }}</h2>
    <IconLoader2 v-if="busy" class="dialog-busy animate-spin motion-reduce:animate-none" :size="16" aria-hidden="true" />
  </div>
</template>

<style scoped>
.dialog-heading {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  padding-right: 2rem;
}
.dialog-busy { position: absolute; right: 0.5rem; color: var(--primary); }
.dialog-heading h2 {
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
