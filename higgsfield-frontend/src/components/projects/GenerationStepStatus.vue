<script setup lang="ts">
import { IconAlertCircle, IconCircle, IconCircleCheck, IconLoader2 } from '@tabler/icons-vue'

export type StepState = 'pending' | 'active' | 'done' | 'attention' | 'recovered'
defineProps<{ state: StepState; label?: string }>()
const labels = { pending: '未开始', active: '处理中', done: '已完成', attention: '需关注', recovered: '已恢复' }
const icons = { pending: IconCircle, active: IconLoader2, done: IconCircleCheck, attention: IconAlertCircle, recovered: IconCircleCheck }
</script>

<template>
  <span class="step-status" :data-state="state">
    <component :is="icons[state]" :size="14" aria-hidden="true" />{{ label || labels[state] }}
  </span>
</template>

<style scoped>
.step-status { display:inline-flex; align-items:center; gap:4px; white-space:nowrap; font-size:11px; color:var(--muted-foreground); }
.step-status[data-state="done"] svg { color:var(--el-color-success); }
.step-status[data-state="active"] { color:var(--primary); font-weight:600; }
.step-status[data-state="attention"] { color:var(--el-color-warning); }
@media (prefers-reduced-motion:no-preference) {
  .step-status[data-state="active"] svg { animation:step-spin 1s linear infinite; }
}
@keyframes step-spin { to { transform:rotate(360deg); } }
</style>
