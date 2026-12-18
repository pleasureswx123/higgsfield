<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElPopover, ElInput, ElPagination } from 'element-plus'
import { IconCheck, IconChevronDown, IconFolder, IconSearch } from '@tabler/icons-vue'
import { useAssetProjectTargets } from '@/composables/useAssetTargets'

const props = defineProps<{ source: string; target: { id: string; name: string }; disabled: boolean; allowTransfer: boolean; operation?: "move" | "copy"; kind?: "media" | "element" }>()
const emit = defineEmits<{ browsing: [value: boolean]; choose: [project: { id: string; name: string }] }>()
const open = ref(false)
watch(open, value => emit('browsing', value), { flush: 'sync' })
const { q, page, rows, total, busy, pending, error, retry, select } = useAssetProjectTargets(
  props.source, () => open.value && !props.disabled && props.allowTransfer,
  project => { emit('choose', project); open.value = false },
  () => props.operation ?? 'copy', () => props.kind ?? 'media',
)
</script>
<template>
  <ElPopover v-model:visible="open" trigger="click" transition="none" placement="bottom-start" width="min(368px, calc(94vw - 32px))" :show-arrow="false"
    :disabled="disabled || !allowTransfer" :teleported="false">
    <template #reference>
      <button class="target-project" type="button" aria-label="选择目标项目" :disabled="disabled || !allowTransfer"
        :data-studio-hint="allowTransfer ? '切换目标项目' : '当前权限或项目设置不允许跨项目操作'">
        <IconFolder :size="16" /><span>{{ target.name }}</span><IconChevronDown :size="16" />
      </button>
    </template>
    <div class="asset-targets">
      <ElInput v-model="q" clearable placeholder="搜索项目" aria-label="搜索目标项目"><template #prefix><IconSearch :size="15" /></template></ElInput>
      <div class="target-rows">
        <div v-if="busy" role="status">正在读取项目…</div>
        <button v-for="item in rows" :key="item.id" type="button" :disabled="!!pending" :aria-pressed="target.id === item.id" @click="select(item)">
          <span class="target-icon">{{ Array.from(item.name)[0] }}</span><span>{{ item.name }}</span>
          <small v-if="item.id === source">当前项目</small>
          <IconCheck v-if="target.id === item.id" :size="15" />
        </button>
        <div v-if="open && !busy && !rows.length && !error">没有匹配的项目</div>
      </div>
      <div v-if="error" role="alert">{{ error }} <button v-if="!rows.length" type="button" @click="retry">重试</button></div>
      <ElPagination v-if="total > 10" v-model:current-page="page" :total="total" :page-size="10" :pager-count="5" size="small" layout="prev,pager,next" />
    </div>
  </ElPopover>
</template>
<style scoped>
.target-project { display:flex; align-items:center; gap:8px; width:100%; padding:0 10px; height:34px; margin-bottom:8px; background:var(--studio-inset); color:var(--foreground); border:0; border-radius:8px; font-size:13px; }
.target-project span { flex:1; text-align:left; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.target-project:hover:enabled { background:var(--studio-highlight); }
</style>
