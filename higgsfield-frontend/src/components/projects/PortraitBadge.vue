<script setup lang="ts">
import { IconUser } from '@tabler/icons-vue'
</script>

<template>
  <span class="portrait-badge"><IconUser :size="12" aria-hidden="true" />虚拟人物</span>
</template>

<style scoped>
.portrait-badge { position: absolute; bottom: 6px; left: 6px; display: inline-flex; align-items: center; gap: 3px; padding: 2px 6px; border-radius: 6px; background: var(--primary); color: var(--primary-foreground); font-size: 11px; line-height: 16px; pointer-events: none; }
</style>
