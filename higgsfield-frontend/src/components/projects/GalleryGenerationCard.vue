<script setup lang="ts">
import { computed } from 'vue'
import { useIntervalFn, useTimestamp } from '@vueuse/core'
import { IconArrowUpRight, IconClock, IconLoader2, IconPhoto, IconVideo } from '@tabler/icons-vue'
import type { GenerationSummary } from '@/api/generations'
import { generationElapsed, generationFeedback } from '@/utils/generationFeedback'

const props = defineProps<{ row: GenerationSummary; width?: number }>()
defineEmits<{ detail: [] }>()
const now = useTimestamp({ scheduler: callback => useIntervalFn(callback, 1000) })
const status = computed(() => generationFeedback(props.row, now.value))
const kind = computed(() => props.row.kind === 'video' ? '视频' : '图片')
</script>

<template>
  <button
    type="button" class="asset-card pending-card" :class="{ waiting: !status.spinning }"
    :style="{ width: width ? (width - 0.05) + 'px' : undefined }"
    :aria-label="kind + '任务 ' + row.id + '，' + status.label + '，查看详情'"
    @click="$emit('detail')"
  >
    <span class="pending-state">
      <IconLoader2 v-if="status.spinning" class="spin" :size="15" />
      <IconClock v-else :size="15" />
      <span>{{ status.label }}</span>
    </span>
    <IconArrowUpRight class="open-detail" :size="17" aria-hidden="true" />
    <span class="pending-info">
      <span class="pending-kind">
        <component :is="row.kind === 'video' ? IconVideo : IconPhoto" :size="14" />
        {{ kind }} · {{ generationElapsed(row, now) || status.label }}
      </span>
      <span class="pending-prompt">{{ row.promptExcerpt || '查看任务详情' }}</span>
    </span>
  </button>
</template>

<style scoped>
.asset-card.pending-card {
  --media-ratio: 1.333333;
  --task-color: var(--primary);
  position:relative; display:flex; align-items:flex-start; width:100%; aspect-ratio:4/3;
  min-height:112px; overflow:hidden; padding:12px; cursor:pointer; text-align:left;
  color:var(--foreground); background:var(--surface-raised); font-size:12px;
}
.pending-card.waiting { --task-color:var(--el-color-warning); }
.pending-card::before {
  content:''; position:absolute; inset:0; pointer-events:none;
  background:radial-gradient(ellipse 44% 22% at 50% 0, color-mix(in srgb,var(--task-color) 20%,transparent), transparent);
  animation:drift 4s ease-in-out infinite alternate;
}
.pending-state,.pending-kind { display:inline-flex; align-items:center; gap:6px; }
.pending-state { max-width:calc(100% - 22px); padding:5px 9px; border-radius:99px; background:var(--surface); font-weight:600; }
.pending-state span,.pending-prompt { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.pending-state svg { color:var(--task-color); flex:none; }
.spin { animation:spin 1s linear infinite; }
.open-detail,.pending-info { position:absolute; opacity:0; transition:opacity .16s; }
.open-detail { right:12px; top:16px; }
.pending-info { inset:auto 0 0; display:grid; gap:5px; padding:12px; background:linear-gradient(transparent,var(--surface)); }
.pending-prompt { color:var(--muted-foreground); }
.pending-card:is(:hover,:focus-visible) :is(.open-detail,.pending-info) { opacity:1; }
.pending-card:focus-visible { outline:2px solid var(--ring); outline-offset:-2px; }
@keyframes spin { to { transform:rotate(360deg); } }
@keyframes drift { from { transform:translateX(-28%); } to { transform:translateX(28%); } }
@media (hover:none) { .open-detail,.pending-info { opacity:1; } }
@media (prefers-reduced-motion:reduce) {
  .spin,.pending-card::before { animation:none; }
  .open-detail,.pending-info { transition:none; }
}
</style>
