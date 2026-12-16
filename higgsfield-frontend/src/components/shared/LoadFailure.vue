<script setup lang="ts">
import { IconAlertCircle, IconRefresh } from '@tabler/icons-vue'
import Button from '@/components/ui/Button.vue'

defineProps<{ title: string; message: string }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <section class="load-failure">
    <IconAlertCircle :size="32" :stroke-width="1.5" aria-hidden="true" />
    <div role="alert">
      <h3>{{ title }}</h3>
      <p v-if="message !== title">{{ message }}</p>
    </div>
    <Button variant="outline" @click="$emit('retry')"><IconRefresh :size="15" />重新加载</Button>
  </section>
</template>

<style scoped>
.load-failure { display:flex; flex-direction:column; align-items:center; justify-content:center; gap:14px; min-height:clamp(240px,55dvh,600px); padding:24px; text-align:center; color:var(--muted-foreground); }
.load-failure h3 { margin:0; font-size:16px; font-weight:600; color:var(--foreground); }
.load-failure p { margin:6px 0 0; font-size:13px; max-width:36em; overflow-wrap:anywhere; }
.load-failure .ui-button { height:34px; gap:6px; font-size:13px; }
</style>
