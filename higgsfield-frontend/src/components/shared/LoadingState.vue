<script setup lang="ts">
import { IconLoader2 } from '@tabler/icons-vue'
defineProps<{ compact?: boolean }>()
</script>

<template>
  <div role="status" class="content-loading" :class="{ compact }">
    <IconLoader2 :size="22" aria-hidden="true" /><span><slot /></span>
  </div>
</template>

<style scoped>
.content-loading { display:flex; flex-direction:column; align-items:center; justify-content:center; gap:10px; min-height:clamp(160px, calc(100dvh - 240px), 100dvh); color:var(--muted-foreground); font-size:13px; }
.content-loading.compact { min-height:96px; }
.content-loading svg { color:var(--primary); animation:loading-turn 1s linear infinite; }
@keyframes loading-turn { to { transform:rotate(360deg); } }
@media (prefers-reduced-motion:reduce) { .content-loading svg { animation:none; } }
</style>
