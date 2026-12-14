<script setup>
import { computed, reactive, ref } from 'vue'
import { acceptanceLabels, outcomeLabels, chargeLabels, reviewAdvice } from '@/utils/supplierReview'

const props = defineProps({ jobId: String, form: Object, pending: Boolean, uncertain: Boolean, error: String })
const emit = defineEmits(['change', 'save', 'close'])
const instance = ref()
const draft = reactive({ ...props.form, review: { ...props.form.review } })
const locked = computed(() => props.pending || props.uncertain)
const paid = computed(() => ['charged', 'refunding', 'refunded'].includes(draft.review.charge))
const identifier = /^[a-zA-Z0-9][a-zA-Z0-9_.:-]*$/
function money(_rule, value, callback) {
  const valid = /^(0|[1-9]\d{0,11})(\.\d{1,10})?$/.test(value.trim()) && Number(value) > 0
  callback(valid ? undefined : new Error('请输入正数，最多 10 位小数'))
}
function save() {
  emit('change', { ...draft, review: { ...draft.review } })
  emit('save', instance.value)
}
</script>
<template>
  <el-drawer :model-value="true" append-to-body :title="'供应商核查 · 任务 #' + jobId" size="min(640px, 95vw)"
    :show-close="!locked" :close-on-click-modal="false" :close-on-press-escape="!locked" @close="emit('close')">
    <el-alert title="仅追加核查记录，不会重新生成、更改任务状态、扣费或退款。" type="info" :closable="false" />
    <el-form ref="instance" :model="draft" label-position="top" :disabled="locked" @submit.prevent>
      <div class="pair">
        <el-form-item label="受理情况">
          <el-select v-model="draft.review.acceptance" @change="v => { if (v !== 'accepted') draft.review.outcome = 'unknown' }">
            <el-option v-for="(label, key) in acceptanceLabels" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item label="生成结果">
          <el-select v-model="draft.review.outcome" :disabled="draft.review.acceptance !== 'accepted'" :placeholder="'请先确认受理'">
            <el-option v-for="(label, key) in outcomeLabels" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item label="扣费情况">
          <el-select v-model="draft.review.charge">
            <el-option v-for="(label, key) in chargeLabels" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="paid" label="币种">
          <el-select v-model="draft.review.currency"><el-option value="USD" label="美元 USD" /><el-option value="CNY" label="人民币 CNY" /></el-select>
        </el-form-item>
        <el-form-item v-if="paid" label="实际扣费" prop="review.amount" :rules="[{ required:true, validator:money }]">
          <el-input v-model="draft.review.amount" inputmode="decimal" maxlength="23" />
        </el-form-item>
        <el-form-item v-if="draft.review.charge === 'refunded'" label="已到账退款" prop="review.refund" :rules="[{ required:true, validator:money }]">
          <el-input v-model="draft.review.refund" inputmode="decimal" maxlength="23" />
        </el-form-item>
      </div>
      <el-form-item label="供应商请求编号（可选）" prop="review.supplierRequestId" :rules="[{pattern:identifier, message:'请填写有效的请求编号'}]">
        <el-input v-model.trim="draft.review.supplierRequestId" maxlength="128" />
      </el-form-item>
      <el-form-item label="供应商工单号或凭证编号" prop="evidenceRef" :rules="[{required:true, pattern:identifier, message:'请填写工单或凭证编号，可用字母、数字、点、冒号、下划线和短横线'}]">
        <el-input v-model.trim="draft.evidenceRef" maxlength="255" placeholder="例如 ticket:123，附件请填写存档编号" />
      </el-form-item>
      <el-form-item label="供应商回复或核查说明" prop="reason" :rules="[{required:true, whitespace:true, message:'请填写核查说明'}]">
        <el-input v-model="draft.reason" type="textarea" :rows="4" maxlength="4000" show-word-limit placeholder="仅填写脱敏结论，请勿粘贴密钥、链接或原始提示词" />
      </el-form-item>
    </el-form>
    <p>{{ reviewAdvice(draft.review) }}</p>
    <el-alert v-if="uncertain && !pending" title="保存结果未知，请重试确认原请求，无需重复填写。" type="warning" :closable="false" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <template #footer>
      <el-button :disabled="locked" @click="emit('close')">取消</el-button>
      <el-button type="primary" :loading="pending" @click="save">{{ uncertain && !pending ? '重试确认原请求' : '保存核查记录' }}</el-button>
    </template>
  </el-drawer>
</template>
<style scoped>
.el-form { margin-top:20px; }
.pair { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr)); column-gap:16px; }
p { color:var(--el-text-color-secondary); }
</style>
