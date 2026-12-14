<script setup lang="ts">
import type { GenerationSnapshot } from '@/api/generations'
import { computed } from 'vue'
import { describeTaskBilling, formatBillingDecimal, type seedanceBillingPolicy } from '@/utils/billing'

const props = defineProps<{ detail: GenerationSnapshot; policy?: ReturnType<typeof seedanceBillingPolicy> }>()
const summary = computed(() => props.detail.billing ? describeTaskBilling(props.detail.billing) : null)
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
    <p v-if="detail.billingVisibility === 'hidden'" class="muted">这是其他成员生成的任务，你可以在自己生成的任务详情中查看费用。</p>
    <p v-else-if="detail.billingVisibility !== 'visible' || !detail.billing" class="muted">
      费用明细暂不可用，不能据此判断为免费。
    </p>
    <template v-else-if="summary">
      <p v-if="policy?.expectedFree" class="billing-amount"><strong>生成失败，按模型规则不收费</strong></p>
      <p v-else class="billing-amount">
        <template v-if="detail.billing.platform.amount !== null">
          {{ formatBillingDecimal(detail.billing.platform.amount) }} {{ detail.billing.platform.currency }}
          <span class="muted"> · {{ states[detail.billing.platform.state] }}</span>
        </template>
        <template v-else>{{ states[detail.billing.platform.state] }}</template>
      </p>
      <p v-if="policy?.note" class="muted">{{ policy.note }}</p>
      <p v-if="!policy?.expectedFree || detail.usageState !== 'unknown'" class="muted">{{ completeness[detail.usageState] }}</p>
      <dl>
        <div><dt>生成模型</dt><dd>{{ detail.model.displayName }}</dd></div>
        <div v-if="detail.kind !== 'chat'"><dt>请求分辨率</dt><dd>{{ detail.billing.resolution || '未记录' }}</dd></div>
        <div v-if="detail.kind === 'video'"><dt>参考视频</dt><dd>{{ detail.billing.hasReferenceVideo == null ? '未记录' : detail.billing.hasReferenceVideo ? '有' : '无' }}</dd></div>
        <div v-if="detail.kind === 'video' && detail.billing.requestedSeconds != null"><dt>请求时长</dt><dd>{{ detail.billing.requestedSeconds === -1 ? '自动' : detail.billing.requestedSeconds + ' 秒' }}</dd></div>
        <div v-if="detail.billing.totalTokens != null || summary.usesTokens"><dt>总 Token</dt><dd>{{ detail.billing.totalTokens ?? '暂无完整 Token 记录' }}</dd></div>
      </dl>
      <h4>计费规则</h4>
      <p v-if="policy" class="formula">{{ policy.rule }}</p>
      <p v-if="!summary.details.length && !policy?.expectedFree" class="muted">尚无已入账的计费分项。</p>
      <template v-if="summary.details.length">
        <dl>
          <div v-for="rule in summary.rules" :key="rule.label + rule.rate">
            <dt>{{ rule.label }}</dt>
            <dd>{{ rule.rate }}</dd>
          </div>
        </dl>
        <h4>本次费用计算</h4>
        <p class="formula">总费用 = {{ summary.formula }}</p>
        <p v-if="summary.durationNote" class="muted">{{ summary.durationNote }}</p>
        <dl class="charges">
          <div v-for="row in summary.details" :key="row.id">
            <dt>{{ row.label }}<small>{{ row.calculation }}</small></dt>
            <dd>{{ row.amount }} {{ detail.billing.platform.currency }}</dd>
          </div>
          <div v-if="summary.adjustment !== '0'">
            <dt>费用调整</dt>
            <dd>{{ summary.adjustment }} {{ detail.billing.platform.currency }}</dd>
          </div>
          <div class="total">
            <dt>合计</dt>
            <dd>{{ formatBillingDecimal(detail.billing.platform.amount) }} {{ detail.billing.platform.amount !== null ? detail.billing.platform.currency : '' }}</dd>
          </div>
        </dl>
      </template>
      <details v-if="detail.billing.usage.subjects.length" :open="summary.hasDurationBreakdown">
        <summary>用量记录</summary>
        <dl v-for="subject in detail.billing.usage.subjects" :key="subject.subjectId">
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
          <div v-if="subject.inputSeconds != null">
            <dt>输入时长</dt>
            <dd>{{ formatBillingDecimal(subject.inputSeconds) }} 秒</dd>
          </div>
          <div v-if="subject.generatedSeconds != null">
            <dt>输出时长</dt>
            <dd>{{ formatBillingDecimal(subject.generatedSeconds) }} 秒</dd>
          </div>
          <div v-if="subject.outputSeconds !== null">
            <dt>计费总时长</dt>
            <dd>{{ formatBillingDecimal(subject.outputSeconds) }} 秒</dd>
          </div>
          <div v-if="subject.referenceSeconds !== null">
            <dt>参考时长</dt>
            <dd>{{ formatBillingDecimal(subject.referenceSeconds) }} 秒</dd>
          </div>
        </dl>
      </details>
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
h4 {
  margin: 18px 0 8px;
}
.formula {
  background: var(--muted);
  border-radius: 8px;
  padding: 10px 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.charges dt {
  color: inherit;
}
.charges > div {
  align-items: center;
  margin: 10px 0;
}
small {
  display: block;
  color: var(--muted-foreground);
  font-size: inherit;
  margin-top: 3px;
}
.total {
  border-top: 1px solid var(--border);
  padding-top: 10px;
  font-weight: 600;
}
summary {
  cursor: pointer;
  color: var(--muted-foreground);
}
dl:has(> div) {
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
