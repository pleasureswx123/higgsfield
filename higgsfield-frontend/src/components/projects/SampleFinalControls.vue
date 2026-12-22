<script setup lang="ts">
import { ElRadioGroup, ElRadioButton } from 'element-plus'
import { computed } from 'vue'
import { useIntervalFn, useTimestamp } from '@vueuse/core'
import type { SampleFinalSource } from '@/api/generations'
import { useSampleFinal } from '@/composables/useSampleFinal'
import { useSampleEstimate } from '@/composables/useSampleEstimate'
import EstimateDetails from '@/components/creation/EstimateDetails.vue'
import Button from '@/components/ui/Button.vue'

const props = withDefaults(defineProps<{ sample: SampleFinalSource; canGenerate?: boolean }>(), { canGenerate: true })
const emit = defineEmits<{ accepted: [id: string]; play: [versionId: string] }>()
const { resolution, outputFormat, busy, error, previous, finalFor, submit } = useSampleFinal(() => props.sample, id => emit('accepted', id))
const qualities = ['1080p', '4k'] as const
function statusLabel(quality: typeof qualities[number]) {
  const final = finalFor(quality)
  if (!final) return '未生成'
  if (final.failed) return '生成失败'
  if (final.assetVersionId) return '已生成'
  return final.inProgress === false ? '需查看' : '生成中'
}
const now = useTimestamp({ scheduler: callback => useIntervalFn(callback, 1000) })
const ready = computed(() => !!props.sample.sampleExpiresAt && Date.parse(props.sample.sampleExpiresAt) > now.value)
const existing = computed(() => previous.value && !previous.value.failed ? previous.value : undefined)
const { model, models, quote } = useSampleEstimate(() => props.sample, () => resolution.value, () => props.canGenerate)
function activate() {
  if (existing.value?.assetVersionId) emit('play', existing.value.assetVersionId)
  else if (existing.value || (props.canGenerate && ready.value)) void submit()
}
</script>

<template>
  <section class="sample-controls" aria-label="用此样片生成正式视频">
    <div class="sample-heading">
      <strong>样片转成片</strong>
      <span>480p 样片</span>
    </div>
    <div class="sample-format">
      <span>视频格式</span>
      <ElRadioGroup v-model="outputFormat" class="studio-brand-radio" size="small" aria-label="视频格式" :disabled="busy">
        <ElRadioButton value="mp4">MP4</ElRadioButton>
        <ElRadioButton value="mov">MOV</ElRadioButton>
      </ElRadioGroup>
      <small>{{ outputFormat === 'mov' ? '适合后期制作' : '适合日常播放' }}</small>
    </div>
    <div class="sample-actions">
      <ElRadioGroup v-model="resolution" class="studio-brand-radio" size="small" aria-label="成片清晰度" :disabled="busy">
        <ElRadioButton v-for="quality in qualities" :key="quality" :value="quality">
          {{ quality === '4k' ? '4K' : '1080p' }}<span class="quality-state">{{ statusLabel(quality) }}</span>
        </ElRadioButton>
      </ElRadioGroup>
      <div class="final-action">
        <Button
          type="button" :class="{ 'with-price': !existing && ready && canGenerate && !busy }"
          :disabled="busy || (!existing && (!ready || !canGenerate))" @click="activate"><span>{{
          busy ? '正在提交…' : existing?.assetVersionId ? '播放' :
          existing?.inProgress === false ? '查看详情' : existing ? '查看进度' : previous?.failed ? '重试' : '生成'
        }}</span><span v-if="!existing && ready && canGenerate && !busy">{{ quote.label }}</span></Button>
        <EstimateDetails
          v-if="!existing && ready && canGenerate && !busy && model" :model="model" :models="models"
          :amount="quote.label" :steps="quote.steps" :materials="quote.materials" />
      </div>
    </div>
    <div v-if="canGenerate && quote.label && existing" class="final-estimate">
      <span>同规格成片参考价 · 播放和查看免费</span>
      <strong>{{ quote.label }}</strong>
      <EstimateDetails
        v-if="model" :model="model" :models="models" :amount="quote.label"
        :steps="quote.steps" :materials="quote.materials" reference-only />
    </div>
    <small v-if="!existing && (!canGenerate || !ready)">{{ !canGenerate ? '当前没有生成权限。' : sample.sampleExpiresAt ? '样片引用已过期，可重新制作样片。' : '缺少样片引用，请联系管理员核查。' }}</small>
    <p v-if="error" role="alert" class="project-error">{{ error }}</p>
  </section>
</template>

<style scoped>
.sample-controls {
  display: grid;
  gap: 8px;
  min-width: 0;
  padding: 10px 12px;
  font-size: 12px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--surface-raised);
}
.sample-heading, .sample-actions, .sample-format {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 8px;
}
.sample-heading strong { font-size: 12px; line-height: 18px; }
.sample-format { justify-content: flex-start; }
.sample-heading span {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--surface-hover);
  color: var(--muted-foreground);
  font-size: 11px;
}
.sample-actions :deep(.el-radio-button__inner) {
  min-width: 56px;
  padding: 0 10px;
  padding-block: 3px;
  line-height: 16px;
  font-size: 12px;
}
.quality-state { display: block; font-size: 10px; line-height: 14px; font-weight: 400; }
.final-action { display: flex; align-items: center; gap: 6px; margin-left: auto; }
.final-estimate { display: flex; align-items: center; flex-wrap: wrap; gap: 2px 6px; border-top: 1px solid var(--border); padding-top: 6px; }
.final-estimate span { color: var(--muted-foreground); margin-right: auto; }
.final-estimate strong { font-variant-numeric: tabular-nums; }
.final-action > .ui-button { height: 28px; min-height: 28px; padding-inline: 10px; font-size: 12px; }
.final-action > .ui-button.with-price { height: auto; min-height: 40px; flex-direction: column; gap: 0; line-height: 16px; padding-block: 4px; white-space: normal; }
.with-price span + span { font-size: 11px; font-variant-numeric: tabular-nums; }
.sample-controls small, .sample-controls .project-error { font-size: 12px; line-height: 1.5; }
.sample-controls small { color: var(--muted-foreground); }
</style>
