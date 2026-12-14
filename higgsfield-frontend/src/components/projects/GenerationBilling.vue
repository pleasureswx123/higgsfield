<script setup lang="ts">
import type { GenerationSnapshot } from '@/api/generations'
import { formatBillingDecimal, formatBudgetDecimal } from '@/utils/billing'

defineProps<{ detail: GenerationSnapshot }>()
const items: Record<string, [string, string]> = {
  input: ['输入 Token', 'Token'], output: ['输出 Token', 'Token'], video_tokens: ['视频 Token', 'Token'],
  text_input: ['文本输入', 'Token'], image_input: ['图片输入', 'Token'],
  output_seconds: ['计费时长', '秒'], reference_seconds: ['参考时长', '秒'], input_images: ['计费图片', '张'],
}
const states = { pending: '待确认', calculated: '已计算', confirmed: '已确认', disputed: '有争议' }
const completeness = {
  unknown: '用量待确认',
  partial: '用量不完整或修订待核查',
  available: '用量已记录',
}
</script>

<template>
  <section class="generation-billing" aria-label="平台费用与用量">
    <h3>平台费用</h3>
    <p v-if="detail.billingVisibility === 'hidden'" class="muted">当前没有费用查看权限。</p>
    <p v-else-if="detail.billingVisibility !== 'visible' || !detail.billing" class="muted">
      费用明细暂不可用，不能据此判断为免费。
    </p>
    <template v-else>
      <p class="billing-amount">
        {{ formatBillingDecimal(detail.billing.platform.amount) }}
        <span v-if="detail.billing.platform.amount !== null">{{
          detail.billing.platform.currency
        }}</span>
        <span class="muted"> · {{ states[detail.billing.platform.state] }}</span>
      </p>
      <p class="muted">{{ completeness[detail.usageState] }}</p>
      <dl>
        <div><dt>生成模型</dt><dd>{{ detail.model.displayName }}</dd></div>
        <div v-if="detail.kind !== 'chat'"><dt>请求分辨率</dt><dd>{{ detail.billing.resolution || '未记录' }}</dd></div>
        <div v-if="detail.kind === 'video'"><dt>参考视频</dt><dd>{{ detail.billing.hasReferenceVideo == null ? '未记录' : detail.billing.hasReferenceVideo ? '有' : '无' }}</dd></div>
        <div v-if="detail.kind === 'video' && detail.billing.requestedSeconds != null"><dt>请求时长</dt><dd>{{ detail.billing.requestedSeconds === -1 ? '自动' : detail.billing.requestedSeconds + ' 秒' }}</dd></div>
        <div><dt>总 Token</dt><dd>{{ detail.billing.totalTokens ?? '暂无完整 Token 记录' }}</dd></div>
      </dl>
      <h4>费用计算</h4>
      <p v-if="!detail.billing.lines.length" class="muted">尚无已入账的计费分项。</p>
      <dl v-else>
        <div v-for="line in detail.billing.lines" :key="line.id">
          <dt>{{ items[line.itemCode]?.[0] || '计费分项' }}</dt>
          <dd>{{ formatBillingDecimal(line.quantity) }} {{ items[line.itemCode]?.[1] }}
            × {{ formatBillingDecimal(line.unitPrice) }} {{ detail.billing.platform.currency }} / {{ formatBillingDecimal(line.unitQuantity) }} {{ items[line.itemCode]?.[1] }}
            = {{ formatBillingDecimal(line.amount) }} {{ detail.billing.platform.currency }}</dd>
        </div>
        <div v-if="formatBudgetDecimal(detail.billing.adjustment) !== '0'"><dt>费用调整</dt><dd>{{ formatBudgetDecimal(detail.billing.adjustment) }} {{ detail.billing.platform.currency }}</dd></div>
      </dl>
      <dl v-for="subject in detail.billing.usage.subjects" :key="subject.subjectId">
        <div>
          <dt>计费对象</dt>
          <dd>{{ subject.subjectId }}</dd>
        </div>
        <div v-if="subject.inputTokens !== null">
          <dt>输入 Token</dt>
          <dd>{{ subject.inputTokens }}</dd>
        </div>
        <div v-if="subject.outputTokens !== null">
          <dt>输出 Token</dt>
          <dd>{{ subject.outputTokens }}</dd>
        </div>
        <div v-if="subject.videoTokens !== null">
          <dt>视频 Token</dt>
          <dd>{{ subject.videoTokens }}</dd>
        </div>
        <div v-if="subject.imageCount !== null">
          <dt>计费图片数</dt>
          <dd>{{ subject.imageCount }}</dd>
        </div>
        <div v-if="subject.outputSeconds !== null">
          <dt>计费用量时长</dt>
          <dd>{{ formatBillingDecimal(subject.outputSeconds) }} 秒</dd>
        </div>
        <div v-if="subject.referenceSeconds !== null">
          <dt>参考时长</dt>
          <dd>{{ formatBillingDecimal(subject.referenceSeconds) }} 秒</dd>
        </div>
      </dl>
      <p v-if="detail.billing.platform.state === 'disputed'" class="muted">
        费用存在争议，请等待核查。
      </p>
    </template>
  </section>
</template>

<style scoped>
.generation-billing {
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px;
  margin: 12px 0;
  background: var(--surface);
}
h3 {
  margin: 0 0 12px;
}
.billing-amount {
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
dl {
  margin: 12px 0;
  padding-top: 10px;
  border-top: 1px solid var(--border);
}
dl > div {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  margin: 6px 0;
}
dt {
  color: var(--muted-foreground);
}
dd {
  margin: 0;
  overflow-wrap: anywhere;
  text-align: right;
}
</style>
