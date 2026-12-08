<script setup lang="ts">
defineProps<{ options: readonly string[] }>()
</script>

<template>
  <span class="parameter-label-width">
    <span v-for="label in new Set(options)" :key="label" aria-hidden="true" class="measure" :data-label="label" />
    <span><slot /></span>
  </span>
</template>

<style scoped>
/* 所有候选文案叠在同一格，由浏览器按实际字体取最大宽度。 */
.parameter-label-width { display:inline-grid; text-align:left; white-space:nowrap; font-variant-numeric:tabular-nums; }
.parameter-label-width > span { grid-area:1 / 1; }
.measure { visibility:hidden; pointer-events:none; }
.measure::before { content:attr(data-label); }
</style>
