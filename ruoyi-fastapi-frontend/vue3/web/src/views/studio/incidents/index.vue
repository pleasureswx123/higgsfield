<script setup>
import { computed } from 'vue'
import { ElMessage } from 'element-plus'
import SupplierReviewDrawer from './SupplierReviewDrawer.vue'
import { acceptanceLabels, outcomeLabels, chargeLabels, reviewAdvice } from '@/utils/supplierReview'
import { useIncidents } from '@/composables/studio/useIncidents'
import { useIncidentRecovery } from '@/composables/studio/useIncidentRecovery'
import { formatBusinessTime } from '@/utils/time'
import useSettingsStore from '@/store/modules/settings'
const settings = useSettingsStore()
const displayTime = value => formatBusinessTime(value, 'YYYY-MM-DD HH:mm:ss', 'Asia/Shanghai') || '—'
const { allowed, filters, rows, page, total, loading, error, selectedId, detail, detailLoading, detailError, load, search, inspect, close } = useIncidents()
const { allowed: canRecover, target, pending, uncertain, error: actionError, form, formRef, start, close: closeRecovery, submit } = useIncidentRecovery(async saved => {
  if (saved.action !== 'supplier_review') return load()
  ElMessage.success('核查记录已追加，任务和账单未变更')
  if (selectedId.value === saved.jobId) await inspect(saved.jobId)
})
function saveReview(instance) {
  formRef.value = instance
  return submit()
}
async function copySummary() {
  const text = detail.value?.supplierSummary
  if (!text || !canRecover.value) return
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制脱敏核查信息')
  } catch {
    ElMessage.warning('无法访问剪贴板，请展开核查信息手动复制')
  }
}
const open = computed({ get: () => !!selectedId.value, set: value => { if (!value) close() } })
const actionOpen = computed({ get: () => !!target.value && target.value.action !== 'supplier_review', set: value => { if (!value) closeRecovery() } })
const states = { tracking_paused:'已暂停追踪', submission_unknown:'提交未知', blocked:'编排阻塞', upstream_unknown:'上游未知', upstream_failed:'上游失败', archive_failed:'归档失败', source_expired:'归档源过期', billing_disputed:'费用争议' }
const actionLabels = { retry_archive: '重试归档', requery: '重新查询', close_tracking: '结束追踪并释放名额', confirm_not_accepted: '确认未受理' }
</script>
<template>
  <div class="app-container">
    <header><h2>异常任务</h2><el-button text @click="settings.toggleTheme()">切换主题</el-button></header>
    <p>依据已记录的任务、上游、归档与费用状态定位异常。未知受理不能直接视为失败或免费。</p>
    <el-form inline @submit.prevent>
      <el-form-item label="项目编号"><el-input v-model="filters.projectId" clearable maxlength="19" /></el-form-item>
      <el-form-item label="异常类型"><el-select v-model="filters.state" clearable style="width:180px"><el-option v-for="(label,value) in states" :key="value" :label="label" :value="value" /></el-select></el-form-item>
      <el-form-item><el-button :disabled="!allowed" :loading="loading" @click="search">查询</el-button></el-form-item>
    </el-form>
    <el-alert v-if="!allowed" title="没有运行治理读取权限" type="warning" :closable="false" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table v-loading="loading" :data="rows" empty-text="暂无符合条件的可见异常任务">
      <el-table-column prop="jobId" label="任务编号" min-width="120" /><el-table-column prop="projectId" label="项目编号" min-width="120" />
      <el-table-column label="发起人" min-width="170"><template #default="{row}"><div>{{ row.actorName || row.actorUsername || (row.actorId ? `用户 ${row.actorId}` : '未记录') }}</div><div v-if="row.actorUsername" class="actor-account">{{ row.actorUsername }}</div></template></el-table-column><el-table-column prop="orchestrationState" label="编排阶段" min-width="150" />
      <el-table-column prop="upstreamState" label="上游状态" min-width="120" /><el-table-column prop="billingState" label="费用状态" min-width="120" />
      <el-table-column label="最后已知事实" min-width="300"><template #default="{row}"><div class="incident-fact" :title="row.lastKnownFact">{{ row.lastKnownFact }}</div></template></el-table-column>
      <el-table-column label="创建时间（上海）" width="185"><template #default="{row}">{{ displayTime(row.createTime) }}</template></el-table-column>
      <el-table-column label="操作" fixed="right" width="140" align="center"><template #default="{row}"><el-button text @click="inspect(row.jobId)">查看详情</el-button></template></el-table-column>
    </el-table>
    <el-pagination v-model:current-page="page" :page-size="20" :total="total" layout="total, prev, pager, next" @current-change="load" />
    <el-dialog v-model="open" title="异常任务状态" width="min(900px, 92vw)" destroy-on-close>
      <div v-loading="detailLoading" class="details">
        <p>任务编号：{{ selectedId }}</p>
        <el-alert v-if="detailError" :title="detailError" type="error" :closable="false" />
        <el-button v-if="detailError" text @click="inspect(selectedId)">重新读取</el-button>
        <template v-if="detail">
          <p v-if="detail.nextActionAt">下次后台处理时间（上海）：{{ displayTime(detail.nextActionAt) }}</p>
          <p>{{ detail.lastKnownFact }}</p><p>修订号：{{ detail.revision }} · 最近更新时间：{{ displayTime(detail.updateTime) }}（上海）</p>
          <p>归档：共 {{ detail.archiveSummary.total }} 项，已就绪 {{ detail.archiveSummary.ready }} 项，失败或过期 {{ detail.archiveSummary.failed }} 项，待处理 {{ detail.archiveSummary.pending }} 项。</p>
          <p>证据定位：{{ detail.evidenceRefs.join('、') || '暂无调用证据' }}</p>
          <section v-if="canRecover && (detail.supplierSummary || detail.supplierReviews?.length)" class="supplier">
            <header><strong>供应商核查</strong>
              <div v-if="detail.supplierSummary">
                <el-button @click="copySummary">复制核查信息</el-button>
                <el-button type="primary" :disabled="pending || uncertain" @click="start(detail, 'supplier_review')">添加核查记录</el-button>
              </div>
            </header>
            <details v-if="detail.supplierSummary"><summary>查看脱敏核查信息</summary><pre>{{ detail.supplierSummary }}</pre></details>
            <p v-if="!detail.supplierReviews?.length">暂无核查记录。可复制上方信息向供应商查询，收到回复后再登记。</p>
            <details v-for="(entry, index) in detail.supplierReviews" :key="entry.id" :open="index === 0">
              <summary>{{ displayTime(entry.time) }} · {{ entry.operator }} · {{ acceptanceLabels[entry.review.acceptance] }} · {{ outcomeLabels[entry.review.outcome] }} · {{ chargeLabels[entry.review.charge] }}</summary>
              <p>凭证 {{ entry.evidenceRef }} · 调用 #{{ entry.callId }} <span v-if="entry.review.supplierRequestId"> · 供应商请求号 {{ entry.review.supplierRequestId }}</span></p>
              <p v-if="entry.review.amount">登记扣费 {{ entry.review.currency }} {{ entry.review.amount }} <span v-if="entry.review.refund"> · 退款 {{ entry.review.refund }}</span>（仅供核查）</p>
              <p class="reply">{{ entry.reason }}</p>
              <p v-if="index === 0">{{ reviewAdvice(entry.review) }}</p>
            </details>
          </section>
          <el-button v-if="canRecover && detail.allowedActions.includes('retry_archive')" :disabled="pending || uncertain" @click="start(detail)">重试归档</el-button>
          <el-button v-if="canRecover && detail.allowedActions.includes('requery')" :disabled="pending || uncertain" @click="start(detail, 'requery')">重新查询</el-button>
          <el-button v-if="canRecover && detail.allowedActions.includes('close_tracking')" :disabled="pending || uncertain" @click="start(detail, 'close_tracking')">结束追踪并释放名额</el-button>
          <el-button v-if="canRecover && detail.allowedActions.includes('confirm_not_accepted')" :disabled="pending || uncertain" @click="start(detail, 'confirm_not_accepted')">确认未受理</el-button>
        </template>
      </div>
    </el-dialog>
    <SupplierReviewDrawer v-if="target?.action === 'supplier_review'" :job-id="target.jobId" :form="form"
      :pending="pending" :uncertain="uncertain" :error="actionError" @close="closeRecovery"
      @save="saveReview" @change="values => Object.assign(form, values)" />
    <el-dialog v-model="actionOpen" :title="actionLabels[target?.action] || '异常处理'" width="min(620px, 92vw)" :close-on-click-modal="!pending && !uncertain" :close-on-press-escape="!pending && !uncertain" :show-close="!pending && !uncertain">
      <p v-if="target?.action === 'confirm_not_accepted'">必须引用同一提交的明确拒绝调用证据（provider-call:编号）。确认后结束本地任务，不覆盖原未知调用、不重新生成、不宣称免费或释放费用预占。</p>
      <p v-else-if="target?.action === 'close_tracking'">核实供应商任务已停止或未运行后，结束本地追踪并释放共享名额。此操作不会取消供应商任务，不修改原生成结果与费用，独立归档仍可继续。请填写核查依据。</p>
      <p v-else-if="target?.action === 'requery'">提前调度已有任务核查：提交未知的图片和视频核查本地已保存响应，已有供应商任务编号的视频请求查询接口。不重新提交生成，也不宣称供应商查询免费。</p>
      <p v-else>仅重新调度此任务已有的失败媒体归档，不创建新模型任务。所有失败输出的来源必须仍然有效。</p>
      <p>任务 {{ target?.jobId }} · 修订 {{ target?.revision }}</p>
      <el-form ref="formRef" :model="form" label-position="top" @submit.prevent>
        <el-form-item v-if="target?.action === 'close_tracking'"><el-checkbox v-model="form.acknowledgeSupplierStopped" class="supplier-confirmation" :disabled="pending || uncertain">我已核实供应商任务停止或未运行，可以释放名额</el-checkbox></el-form-item>
        <el-form-item label="处理原因" prop="reason" :rules="[{required:true, whitespace:true, message:'请填写处理原因', trigger:'blur'}]"><el-input v-model="form.reason" type="textarea" maxlength="4000" :disabled="pending || uncertain" /></el-form-item>
        <el-form-item :label="['close_tracking', 'confirm_not_accepted'].includes(target?.action) ? '证据引用（必填）' : '证据引用（可选，如 ticket:123）'" prop="evidenceRef" :rules="['close_tracking', 'confirm_not_accepted'].includes(target?.action) ? [{required:true, whitespace:true, message:'请填写证据引用', trigger:'blur'}] : []"><el-input v-model="form.evidenceRef" maxlength="255" :disabled="pending || uncertain" /></el-form-item>
      </el-form>
      <el-alert v-if="uncertain" title="原处理请求结果尚未确认，请使用原请求重试确认；暂不能修改内容或离开。" type="warning" :closable="false" />
      <el-alert v-if="actionError" :title="actionError" type="error" :closable="false" />
      <template #footer><el-button :disabled="pending || uncertain" @click="closeRecovery">取消</el-button><el-button :loading="pending" :disabled="!canRecover" @click="submit">{{ uncertain ? '重试确认原请求' : '提交处理' }}</el-button></template>
    </el-dialog>
  </div>
</template>
<style scoped>
.supplier { padding:16px; margin:16px 0; border:1px solid var(--el-border-color); border-radius:8px; }
.supplier header { flex-wrap:wrap; gap:10px; }
.supplier details { margin-top:14px; overflow-wrap:anywhere; }
.supplier summary { cursor:pointer; }
.supplier pre,.reply { white-space:pre-wrap; line-height:1.6; user-select:text; }

.incident-fact { display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:3; overflow:hidden; white-space:normal; overflow-wrap:anywhere; line-height:1.5; }
.actor-account { color:var(--el-text-color-secondary); font-size:12px; }
.supplier-confirmation { height:auto; align-items:flex-start; }
.supplier-confirmation :deep(.el-checkbox__label) { white-space:normal; line-height:1.5; }
.supplier-confirmation :deep(.el-checkbox__input) { margin-top:3px; }
header { display:flex; align-items:center; justify-content:space-between; }
p { color:var(--el-text-color-secondary); overflow-wrap:anywhere; }
.el-pagination { margin-top:20px; }
.details { min-height:100px; }
</style>
