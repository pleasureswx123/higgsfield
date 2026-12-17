<script setup lang="ts">
import { IconLayoutColumns, IconLayoutGrid } from '@tabler/icons-vue'
import Button from '@/components/ui/Button.vue'
import StudioPopover from '@/components/ui/StudioPopover.vue'
import { Slider } from '@/components/ui/slider'
import type { LibraryViewSettings } from '@/api/viewPreferences'

const viewOpen = defineModel<boolean>('open', { default: false })
const layout = defineModel<LibraryViewSettings['layout']>('layout', { required: true })
const cardSize = defineModel<number>('cardSize', { required: true })
</script>

<template>
  <StudioPopover v-model:visible="viewOpen" placement="bottom-end" :width="304" popper-class="library-control-panel">
    <template #reference><Button variant="outline" aria-label="素材视图"><IconLayoutGrid :size="16" />视图</Button></template>
    <div class="library-view-form">
      <div class="library-field"><span>排列方式</span><div class="library-layout-options" role="group" aria-label="素材布局">
        <button type="button" :aria-pressed="layout === 'square'" @click="layout = 'square'"><IconLayoutGrid :size="20" />等高画廊</button>
        <button type="button" :aria-pressed="layout === 'masonry'" @click="layout = 'masonry'"><IconLayoutColumns :size="20" />瀑布流</button>
      </div></div>
      <div class="library-field"><span>缩略图大小</span><div class="library-size-control"><span>小</span><Slider :model-value="[cardSize]" :min="1" :max="8" :step="1" aria-label="缩略图大小" @update:model-value="value => { if (value?.[0]) cardSize = value[0] }" /><span>大</span></div></div>
      <slot />
    </div>
  </StudioPopover>
</template>
