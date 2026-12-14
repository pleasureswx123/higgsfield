<script setup>
import { computed, ref, reactive, watch } from 'vue'
import { cancelQueuedTest } from '@/api/studio/credentials'
import TestProgress from './TestProgress.vue'
import { useTestEvidence } from '@/composables/studio/useTestEvidence'
import { useTestCapacityRelease } from '@/composables/studio/useTestCapacityRelease'
const props = defineProps({ imageTest: Object, testId: { type: String, default: '' }, kind: { type: String, default: 'image' }, credentialVersionId: { type: String, default: '' }, modelVersionId: { type: String, default: '' }, costCenterId: { type: String, default: '' }, submissionError: { type: String, default: '' }, submitting: Boolean, submissionUncertain: Boolean, hideEntry: Boolean })
const emit = defineEmits(['ready', 'start'])
const preparing = ref(false)
const inspecting = ref('')
const cancelling = ref(false)
watch(() => props.testId, () => { inspecting.value = '' })
const testId = computed(() => preparing.value ? '' : inspecting.value || props.testId)
// 重新测试预览只读取新请求，不混入上一次测试的响应。
const evidenceProps = reactive({
  get imageTest() { return props.imageTest },
  get previewOnDemand() { return !!props.imageTest && !preparing.value },
  get testId() { return testId.value },
  get credentialVersionId() { return props.credentialVersionId },
  get modelVersionId() { return props.modelVersionId },
  get costCenterId() { return props.costCenterId },
})
watch(() => props.testId, (value, old) => { if (value && value !== old) preparing.value = false })
const { runtime, detail, preview, loading, error, copied, videoUrl, health, refresh, copy, loadVideo } = useTestEvidence(evidenceProps, emit)
const capacity = useTestCapacityRelease(() => testId.value, refresh)
const sections = ref(['request', 'response'])
const evidence = computed(() => testId.value ? detail.value : preview.value)
const imageSummary = computed(() => {
  const req = evidence.value?.request
  if (!req?.url?.includes('/v1/content/models/image/') || !req.body) return ''
  const body = req.body
  return [body.images?.length ? `图片编辑 · ${body.images.length} 张参考图` : '文生图',
    body.size, body.quality, body.output_format?.toUpperCase(),
    ({ auto: '自动背景', opaque: '不透明背景', transparent: '透明背景' })[body.background],
    `生成 ${body.n ?? 1} 张`].filter(Boolean).join(' · ')
})
const waiting = computed(() => !!testId.value && (!detail.value || String(detail.value.testState) === '0'))
const waitingMessage = computed(() => {
  if (!detail.value) return '正在读取测试记录…'
  if (detail.value.startedAt) return '后台已开始执行，正在等待响应…'
  if (detail.value.queueReason === 'capacity_unknown') return '测试已排队，后台正在核对可用名额，稍后会自动开始。'
  if (detail.value.queueReason === 'capacity_full') return '测试排队中，正在等待可用的供应商名额。'
  return '测试已登记，等待后台执行。'
})
const hasResponse = computed(() => !!(detail.value?.submissionResponse || detail.value?.response))
const responseProgress = computed(() => {
  const response = detail.value?.latestPoll?.response
  const status = response?.task?.status ?? response?.status
  if (['succeeded', 'completed'].includes(status)) {
    return detail.value.videoArchiveIssue
      ? '视频已生成，下载保存未完成，后台正在重试归档。'
      : '视频已生成，正在下载并保存…'
  }
  return status === 'running' ? '供应商正在生成视频…' : '已收到响应，正在等待处理结果…'
})
watch(hasResponse, value => {
  if (value && !preparing.value && !sections.value.includes('response')) sections.value.push('response')
})
watch(testId, value => { if (value) sections.value = ['response'] })
const json = value => JSON.stringify(value, null, 2)
const localClock = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
})
function localTime(value, fallback = '—') {
  if (!value) return fallback
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? localClock.format(date) : fallback
}
function elapsedTime(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return '—'
  const minutes = Math.floor(seconds / 60)
  const remainder = Number((seconds % 60).toFixed(3))
  return minutes ? `${minutes} 分 ${remainder} 秒` : `${remainder} 秒`
}
const poll = computed(() => testId.value ? detail.value?.pollRequest : preview.value?.pollPreview?.request)
const pollCurl = computed(() => testId.value ? detail.value?.pollCurl : preview.value?.pollPreview?.curl)
const open = ref(false)
const unsent = computed(() => detail.value?.storedDiagnostic?.transport === 'not_sent')
async function cancelQueued() {
  if (cancelling.value || !detail.value?.queueReason) return
  cancelling.value = true
  try { await cancelQueuedTest(testId.value); await refresh() }
  catch (cause) { await refresh(); error.value = cause?.message || '撤回结果待确认，请刷新详情' }
  finally { cancelling.value = false }
}
function show() { inspecting.value = ''; preparing.value = false; open.value = true; refresh() }
function prepare() { preparing.value = true; sections.value = props.kind === 'video' ? ['request', 'poll'] : ['request']; open.value = true; refresh() }
const canStart = computed(() => preparing.value && runtime.value?.ready && preview.value?.request && !loading.value && !error.value && !props.submitting && !props.submissionUncertain)
function start() { if (canStart.value) emit('start') }
defineExpose({ show, prepare })
</script>
<template>
  <section class="test-evidence">
    <el-alert v-if="!hideEntry" :title="runtime?.message || '正在确认测试服务状态…'" :type="runtime?.ready ? 'success' : 'info'" :closable="false" show-icon />
    <div v-if="!hideEntry && !runtime?.ready" class="evidence-entry"><el-button text @click="health">刷新服务状态</el-button></div>
    <el-drawer v-model="open" :title="preparing ? '确认测试内容 · 尚未提交' : '测试详情 · 请求与响应'" size="min(860px, 95vw)" append-to-body>
    <el-alert v-if="waiting && detail?.videoArchiveIssue === 'DOWNLOAD_HOST_UNCONFIRMED' && detail.videoArchiveHost"
      title="视频已生成，待确认下载域名" type="warning" :closable="false" show-icon>
      <p>下载域名：<code>{{ detail.videoArchiveHost }}</code></p>
      <p>请向供应商核实此域名，再由运维加入视频下载允许清单并重启测试工作器。后台将继续归档本次视频。</p>
    </el-alert>
    <TestProgress v-else-if="submitting || (waiting && hasResponse && !error)" :message="submitting ? '正在提交测试…' : responseProgress" />
    <el-alert v-else-if="testId && detail && !waiting && !error" :title="String(detail.testState) === '1' ? '测试已完成，结果已自动更新' : unsent ? (detail.blockingTestId ? '本次测试已停止排队，未向供应商发送。核查占位测试后可重新预览。' : '测试已结束，未向供应商发送。') : '测试未通过，请查看下方响应和诊断'" :type="String(detail.testState) === '1' ? 'success' : 'warning'" :closable="false" show-icon />
    <el-alert v-if="submissionError" :title="submissionError" type="error" :closable="false" />
    <el-button v-if="detail?.blockingTestId" @click="inspecting = detail.blockingTestId">查看占位测试 #{{ detail.blockingTestId }}</el-button>
    <el-button v-if="inspecting" @click="inspecting = ''">返回测试 #{{ props.testId }}</el-button>
    <el-button v-if="detail?.queueReason && capacity.allowed.value" :loading="cancelling" @click="cancelQueued">撤回排队测试</el-button>
    <p v-if="detail?.capacityReleasedAt && detail.storedDiagnostic?.acceptance === 'unknown'">本地名额已于 {{ localTime(detail.capacityReleasedAt) }} 释放。原调用结果和费用请以供应商记录为准。</p>
    <section v-if="testId && detail?.capacityReviewRequired && !preparing">
      <el-alert title="供应商结果待核查。保护期内保留本地名额；如已确认供应商结束，可提前释放。" type="warning" :closable="false" />
      <p v-if="detail.releaseAfter">本地名额最早于 {{ localTime(detail.releaseAfter) }} 自动回收。供应商结果和费用仍需核查。</p>
      <el-form v-if="capacity.allowed.value" label-position="top" :disabled="capacity.pending.value || capacity.uncertain.value">
        <el-form-item label="核查原因"><el-input v-model="capacity.form.reason" type="textarea" maxlength="4000" /></el-form-item>
        <el-form-item label="证据引用（如 ticket:123）"><el-input v-model="capacity.form.evidenceRef" maxlength="255" /></el-form-item>
        <el-checkbox v-model="capacity.form.acknowledgeSupplierStopped" class="supplier-confirmation">我已核实供应商任务停止或未运行，可以释放名额</el-checkbox>
      </el-form>
      <el-alert v-if="capacity.error.value" :title="capacity.error.value" type="error" :closable="false" />
      <el-button v-if="capacity.allowed.value" type="primary" :loading="capacity.pending.value" @click="capacity.submit">{{ capacity.uncertain.value ? '确认原释放请求' : '核查完成，释放名额' }}</el-button>
    </section>
    <div class="evidence-toolbar"><strong>{{ preparing ? '待发送请求' : '请求与响应' }}</strong><el-button text :loading="loading" @click="refresh">刷新</el-button><el-button v-if="!runtime?.ready" text @click="health">检查服务状态</el-button></div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <p v-if="!testId && !costCenterId">请先选择下方的测试费用归属，即可查看待发送请求。</p>
    <p v-if="imageSummary">{{ imageSummary }}</p>
    <el-collapse v-model="sections">
      <el-collapse-item name="request" :title="preparing && kind === 'video' ? '1. 创建视频任务（POST）' : testId ? '1. 实际发送的请求 Request' : '1. 待发送的请求 Request（尚未调用供应商）'">

        <p v-if="testId">{{ detail?.requestSource === 'saved' ? '发送前保存的实际请求快照。' : detail?.requestSource === 'reconstructed_hash_verified' ? '历史请求重建后已核对摘要一致。' : detail?.queueReason ? '测试尚未发送，开始执行后将在这里显示请求。' : '暂无已保存的请求快照。' }}</p>
        <pre v-if="evidence?.request">{{ json(evidence.request) }}</pre>
        <details v-if="evidence?.curl"><summary>查看 / 复制 cURL</summary><el-button @click="copy(evidence.curl)">{{ copied === evidence.curl ? '已复制' : '复制 cURL' }}</el-button>
          <p>密钥为占位符。查看和复制不收费；替换密钥后自行执行会再次生成并可能收费。</p><pre>{{ evidence.curl }}</pre>
        </details>
      </el-collapse-item>
      <el-collapse-item v-if="!preparing" name="response" :title="kind === 'video' ? '2. 创建视频任务的响应 Response' : '2. 供应商响应 Response'">
        <p v-if="!testId">尚未发送请求，暂无真实响应。</p>
        <template v-else>
          <TestProgress v-if="waiting && !hasResponse && !error" :message="waitingMessage" />
          <p v-else>HTTP：{{ detail?.pollRequest ? (detail?.submissionHttpStatus ?? '历史记录未保存') : (detail?.httpStatus ?? '尚无响应') }}</p>
          <p v-if="detail?.taskId">供应商任务 ID：{{ detail.taskId }}。创建成功后仍需等待视频生成完成。</p>
          <pre v-if="hasResponse || !waiting">{{ detail?.submissionResponse ? json(detail.submissionResponse) : detail?.response && !detail?.pollRequest ? json(detail.response) : unsent ? '未发送，无供应商响应。' : '尚无已保存的供应商响应。' }}</pre>
        </template>
      </el-collapse-item>
      <el-collapse-item v-if="kind === 'video'" name="poll" :title="preparing ? '2. 轮询视频任务（GET）' : '3. 查询视频任务 Request / Response（最新一次）'">
        <pre v-if="poll">{{ json(poll) }}</pre>
        <details v-if="pollCurl"><summary>查看 / 复制 cURL</summary><el-button @click="copy(pollCurl)">{{ copied === pollCurl ? '已复制' : '复制 cURL' }}</el-button>
          <p>将密钥占位符替换为供应商 API Key，即可查询任务状态。</p><pre>{{ pollCurl }}</pre>
        </details>
        <p v-if="!testId">创建成功后，用返回的任务 ID 替换 &lt;TASK_ID&gt;；后台自动查询，无需手动执行。</p>
        <p v-else>最新查询 HTTP：{{ detail?.latestPoll?.httpStatus ?? (detail?.pollRequest ? detail?.httpStatus : null) ?? '尚未记录' }} · 查询耗时：{{ elapsedTime(detail?.latestPoll?.elapsedSeconds) }} · 收到响应（本地时间）：{{ localTime(detail?.latestPoll?.receivedAt) }}</p>
        <pre v-if="!preparing">{{ detail?.pollRequest && detail?.response ? json(detail.response) : detail?.latestPoll ? json(detail.latestPoll.response) : '暂无查询响应。' }}</pre>
      </el-collapse-item>
    </el-collapse>
    <p v-if="!preparing" class="evidence-note">响应已脱敏，图片 Base64 和临时签名地址已省略。</p>
    <template v-if="testId && detail">
      <dl class="test-timing" aria-label="测试时间">
        <div><dt>开始（本地时间）</dt><dd>{{ localTime(detail.startedAt, unsent ? '未执行' : '等待执行') }}</dd></div>
        <div><dt>完成（本地时间）</dt><dd>{{ localTime(detail.finishedAt, '尚未完成') }}</dd></div>
        <div><dt>总耗时</dt><dd>{{ elapsedTime(detail.elapsedSeconds) }}</dd></div>
      </dl>
      <el-alert v-if="!unsent && detail.storedDiagnostic?.issue && detail.storedDiagnostic.issue !== 'NONE'" type="warning" :closable="false" :title="`测试诊断：${detail.storedDiagnostic.issue}`" />
      <h4>生成结果与实际用量</h4><p v-if="waiting">完成后将在这里自动显示生成结果和实际用量。</p><img v-if="detail.preview" :src="detail.preview" alt="本次测试返回的图片" />
      <el-button v-if="detail.hasVideo && !videoUrl" @click="loadVideo">播放已归档的视频</el-button><video v-if="videoUrl" :src="videoUrl" controls />
      <p v-if="detail.currentValidation?.upstreamState === 'succeeded' && !detail.hasVideo">供应商已生成，正在归档；归档失败单独重试，不重新生成。</p>
      <pre v-if="Object.keys(detail.usage || {}).length">{{ json(detail.usage) }}</pre>
      <p v-if="unsent">本次测试未调用供应商，无生成费用。</p>
      <p v-else-if="detail.costVisibility === 'hidden'">费用明细仅向有费用查看权限的管理员开放。</p>
      <p v-else>实际采购费用：{{ detail.billing?.amount != null ? `${detail.billing.amount} ${detail.billing.currency}` : '等待实际用量与费用结算，不代表免费' }}</p>
    </template>
    <template #footer>
      <span v-if="preparing" class="footer-cost">开始后按实际用量计费</span>
      <el-button :disabled="submitting" @click="open = false">{{ preparing && !submissionUncertain ? '暂不测试' : '返回配置' }}</el-button>
      <el-button v-if="preparing" type="primary" :loading="submitting" :disabled="!canStart" @click="start">开始测试（{{ kind === 'video' ? '生成 1 个视频' : '生成 1 张图片' }}）</el-button>
    </template>
    </el-drawer>
  </section>
</template>
<style scoped>
.test-timing {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 170px), 1fr));
  gap: 12px 20px;
  margin: 16px 0;
  padding: 14px 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: var(--el-fill-color-light);
}
.test-timing dt { color: var(--el-text-color-secondary); font-size: 12px; }
.test-timing dd { margin: 5px 0 0; color: var(--el-text-color-primary); font-size: 14px; font-variant-numeric: tabular-nums; }
.supplier-confirmation { height:auto; align-items:flex-start; margin:8px 0 12px; }
.supplier-confirmation :deep(.el-checkbox__label) { white-space:normal; line-height:1.5; }
.supplier-confirmation :deep(.el-checkbox__input) { margin-top:3px; }
.test-evidence { margin-bottom: 20px; } .test-evidence:empty { display: none; } .footer-cost { display: inline-block; margin-right: 16px; font-size: 13px; color: var(--el-text-color-secondary); } .evidence-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin: 16px 0; } p { color: var(--el-text-color-secondary); line-height: 1.7; } pre { white-space: pre-wrap; overflow-wrap: anywhere; padding: 14px; border-radius: 8px; background: var(--el-fill-color-light); color: var(--el-text-color-primary); max-height: 280px; overflow: auto; } img, video { max-width: 100%; max-height: 360px; object-fit: contain; } summary { cursor: pointer; color: var(--el-color-primary); margin: 12px 0; } .evidence-note { font-size: 12px; }
</style>
