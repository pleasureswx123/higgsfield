<script setup lang="ts">
import { archiveFailureText } from '@/utils/archiveProgress'
import { studioMessage } from '@/utils/studioMessage'
import GenerationStepStatus from './GenerationStepStatus.vue'
import { generationSteps } from '@/utils/generationSteps'
import ReferenceThumbnail from './ReferenceThumbnail.vue'
import type { GenerationOutput, GenerationSnapshot } from '@/api/generations'
import { formatProjectDate } from '@/utils/projects'
import { computed } from 'vue'
import { Button } from '@/components/ui/button'
async function copyCurl(command: string) {
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(command)
    else {
      const field = document.createElement('textarea')
      field.value = command
      field.style.position = 'fixed'
      field.style.opacity = '0'
      const parent = document.activeElement?.parentElement ?? document.body
      parent.appendChild(field)
      try {
        field.select()
        if (!document.execCommand('copy')) throw new Error()
      } finally { field.remove() }
    }
    studioMessage.success('已复制 cURL')
  } catch {
    studioMessage.info('请选中下方命令并手动复制')
  }
}
const props = defineProps<{ detail: GenerationSnapshot; outputs: GenerationOutput[]; execution: NonNullable<GenerationSnapshot['execution']> }>()
const materials = computed(() => {
  const counts = new Map<string, number>()
  return (props.execution.references ?? []).map(ref => {
    const kind = ref.mediaType === 'video' ? '视频' : ref.mediaType === 'audio' ? '音频' : '图片'
    const number = (counts.get(kind) ?? 0) + 1
    counts.set(kind, number)
    return { ...ref, label: kind + ' ' + number }
  })
})
const reuseCount = computed(() => materials.value.filter(ref =>
  ref.transfers.length && ref.transfers.every(item => item.mode === 'reuse')).length)
const steps = computed(() => generationSteps(props.detail))
const assetLabels: Record<string, string> = { Active: '已可用', Processing: '审核中', Failed: '审核失败', Expired: '已过期', Deleted: '已删除' }
const outcomes: Record<string, string> = { resolved: '已获取素材组', found: '已找回素材 ID', missing: '未找到匹配的素材', unknown: '查询结果未确认', ambiguous: '无法唯一匹配，已停止重试' }
function archiveText(output: GenerationOutput) {
  if (output.archiveState === 'archived') return '已归档'
  if (output.archiveState === 'source_expired') return '视频链接已过期，请联系管理员恢复下载地址。'
  if (output.archiveState === 'archive_failed') {
    const failure = archiveFailureText(output)
    if (failure) return failure
    const reason = ({ timeout: '下载超时', network: '下载网络异常', invalid_response: '视频响应异常', storage_or_state: '写入或校验失败' } as Record<string,string>)[output.archiveProgress?.errorCode || ''] || '保存失败'
    return reason + (output.archiveNextRetryAt ? '，下次重试 ' + time(output.archiveNextRetryAt) : '，请联系管理员检查存储并重试归档，无需重新生成。')
  }
  return output.archiveState === 'archiving' ? '正在下载并校验' : '等待保存'
}
function downloadCurl(request: NonNullable<GenerationOutput['downloadRequests']>[number], sourceUrl?: string) {
  const url = (sourceUrl || '{{VIDEO_URL}}').replaceAll("'", "'\\''")
  return "curl --request GET '" + url + "' --header 'Accept-Encoding: identity'" +
    (request.range ? " --header 'Range: " + request.range + "'" : '') +
    (request.conditional ? " --header 'If-Range: {{ETAG}}'" : '')
}
function eventText(event: NonNullable<GenerationSnapshot['execution']>['events'][number]) {
  const output = props.outputs.find(item => item.id === event.outputId)
  if (!output) return event.label
  const name = output.kind === 'video' ? '视频' : output.kind === 'image' ? '图片' : '文本'
  if (event.archiveState === 'not_started') return `供应商已生成${name}，平台已取得结果`
  if (event.archiveState === 'archiving') return `后台开始保存${name}结果`
  if (event.archiveState === 'archived') {
    const { width, height, format } = output.actualMetadata
    const spec = [format?.toUpperCase(), width && height ? `${width} × ${height}` : ''].filter(Boolean).join(' · ')
    return `${name}已归档${spec ? ' · ' + spec : ''}`
  }
  return event.label
}
const operations: Record<string, string> = { image: '图片生成', video_submit: '视频生成', video_poll: '查询视频状态', upload: '上传参考素材', register: '注册参考素材', asset_get: '查询参考素材' }
const acceptance: Record<string, string> = { accepted: '供应商已受理', rejected: '供应商已拒绝', unknown: '结果未确认', not_applicable: '无需受理判断' }
const transport: Record<string, string> = { timeout: '等待响应超时', network_error: '网络连接异常', response: '已收到响应' }
function duration(value: number) { if (value >= 60000) return Math.floor(value / 60000) + ' 分 ' + Math.floor(value % 60000 / 1000) + ' 秒'
  return value < 1000 ? `${value.toFixed(0)} ms` : `${(value / 1000).toFixed(2)} 秒` }
const phases: Record<string, string> = { 'connection.connect_tcp': '建立连接', 'connection.start_tls': '安全握手', 'send_request_headers': '发送请求头', 'send_request_body': '发送请求体', 'receive_response_headers': '等待响应头', 'receive_response_body': '接收响应正文', total: '调用总耗时' }
function phaseName(key: string) { return phases[key] || phases[key.replace(/^http(11|2)\./, '')] }
function time(value: string | null) {
  if (!value) return '尚未记录'
  return `${formatProjectDate(value)}:${new Date(value).getSeconds().toString().padStart(2, '0')}`
}
</script>
<template>
  <section class="execution-trace" aria-label="生成执行过程">
    <details v-if="materials.length" class="fold" :open="materials.some(item => item.rejection)">
      <summary>参考素材 <span>{{ materials.length }} 项<span v-if="reuseCount"> · 已复用 {{ reuseCount }} 项</span></span></summary>
      <div v-for="ref in materials" :key="ref.ordinal" class="material-row">
        <div class="reference-name" :class="{ rejected: ref.rejection }">
          <ReferenceThumbnail v-if="ref.assetVersionId && ref.mediaType !== 'audio'" class="material-thumb" :version-id="ref.assetVersionId" :alt="ref.label" passive :allow-original="ref.mediaType === 'image'" />
          <strong>{{ ref.label }}<span v-if="ref.rejection" class="trace-warning"><br />未通过</span></strong>
        </div>
        <div><p v-if="ref.rejection" class="trace-warning">{{ ref.rejection.name }} {{ ref.rejection.reason }}</p>
          <span v-if="!ref.transfers.length">暂无传输记录</span>
          <p v-for="(item, index) in ref.transfers" :key="index">
            {{ item.mode === 'reuse' ? '已复用' : item.mode === 'inline' ? '随请求发送' : '单独上传' }}
            <template v-if="item.mode !== 'reuse'"> · {{ item.bytes == null ? '大小未确认' : item.bytes.toLocaleString() + ' 字节' }} · {{ item.mode === 'inline' ? '整个请求' : '上传' }} {{ item.durationMs == null ? '耗时未记录' : duration(item.durationMs) }}</template>
          </p>
        </div>
      </div>
    </details>

    <details v-if="execution.events.length" class="fold"><summary>执行时间线 <span>{{ execution.events.length }} 个节点</span></summary>
      <table class="timeline">
        <thead><tr><th>时间</th><th>事件</th></tr></thead>
        <tbody><tr v-for="(event, index) in execution.events" :key="event.id">
          <td><time :datetime="event.time" :data-studio-hint="time(event.time)">
            <small v-if="!index || time(event.time).split(' ')[0] !== time(execution.events[index - 1]!.time).split(' ')[0]">{{ time(event.time).split(' ')[0] }}</small>
            {{ time(event.time).split(' ').at(-1) }}
          </time></td>
          <td>{{ eventText(event) }}</td>
        </tr></tbody>
      </table>
    </details>
    <p v-if="detail.kind === 'video' && !detail.diagnostic && ['accepted','preparing'].includes(detail.orchestrationState)" class="muted">
      任务已保存。后台会等待素材准备完成，再提交视频生成，无需再次点击。
    </p>
    <details v-for="(step, index) in steps" :key="step.title" class="fold pipeline">
      <summary><strong>{{ index + 1 }} · {{ step.title }}</strong>
        <small v-if="step.calls.length">{{ step.calls.reduce((sum, call) => sum + call.exchanges.length, 0) }} 次调用</small>
        <GenerationStepStatus :state="step.state" :label="step.label" />
      </summary>
      <p v-if="step.note" class="muted">{{ step.note }}</p>
      <p v-if="!step.calls.length && index !== 5" class="muted">本环节暂无独立接口调用记录。</p>
      <template v-if="index === 5">
        <p v-if="!outputs.length" class="muted">取得视频后自动下载、校验并保存。写入 NAS 为本地操作，无 HTTP 请求。</p>
        <div v-for="output in outputs" :key="output.id" class="call-evidence">
          <p>视频 {{ output.ordinal + 1 }} · {{ archiveText(output) }}</p>
          <p v-if="output.archiveProgress?.bytes" class="muted">已下载 {{ output.archiveProgress.bytes.toLocaleString() }} 字节</p>
          <details v-for="(request, n) in output.downloadRequests" :key="n">
            <summary>GET · {{ request.range || '下载视频' }} <span>{{ request.httpStatus || request.error || '等待响应' }}</span></summary>
            <p>{{ time(request.startedAt) }} · {{ output.sourceUrl ? '临时下载链接可能已过期。' : '请在 Apifox 填入有效的视频地址。' }}{{ request.conditional ? '请补充原文件 ETag。' : '' }}</p>
            <Button type="button" size="sm" variant="outline" @click="copyCurl(downloadCurl(request, output.sourceUrl))">复制 cURL</Button>
            <pre>{{ downloadCurl(request, output.sourceUrl) }}</pre>
            <pre>{{ JSON.stringify(request, null, 2) }}</pre>
          </details>
          <p v-if="!output.downloadRequests?.length" class="muted">暂无可查看的下载请求。写入 NAS 为本地操作。</p>
        </div>
      </template>
      <details v-for="call in step.calls" :key="call.id" class="call-evidence">
        <summary>
          <strong>{{ call.groupAction === 'resolve' ? '获取素材组' : call.groupAction === 'reconcile' ? '核查素材组' : operations[call.operation] || '供应商调用' }}
            {{ materials.filter(item => call.ordinals?.includes(item.ordinal)).map(item => item.label).join('、') }}
            <small>{{ call.beforeSubmit ? '生成前准备' : call.preparation ? '预处理' : '任务创建后' }} · {{ time(call.startedAt) }}</small>
          </strong>
          <span :class="{ 'trace-warning': (call.httpStatus ?? 0) >= 400 || call.issue }">{{ call.httpStatus ? 'HTTP ' + call.httpStatus : call.finishedAt ? '未收到响应' : '等待响应' }}</span>
        </summary>
        <p v-if="call.urlExpired" class="trace-warning">注册时临时链接已失效，需重新上传。</p>
        <p v-if="call.assetStatus">素材状态 · {{ assetLabels[call.assetStatus] || call.assetStatus }}</p>
        <p v-if="call.expiresAt">临时链接有效至 {{ time(call.expiresAt) }}{{ Date.parse(call.expiresAt) <= Date.now() ? '（已过期）' : '' }}</p>
        <p v-if="call.outcome">{{ outcomes[call.outcome] }}</p>
        <p v-if="call.file" class="muted">{{ call.file.mimeType }} · {{ call.file.byteSize }} 字节 · SHA-256 {{ call.file.sha256 }}</p>
      <p class="muted"><template v-if="['video_submit','image'].includes(call.operation)">{{ acceptance[call.acceptance] }} · </template>调用 {{ call.id }}</p>
      <p class="muted">开始：{{ time(call.startedAt) }}<br />结束：{{ time(call.finishedAt) }}</p>
      <p v-if="!call.exchanges.length" class="muted">未记录请求正文及响应正文，不能据此确认供应商已收到请求。</p>
      <div v-for="(exchange, exchangeIndex) in call.exchanges" :key="exchangeIndex">
        <p>{{ exchange.finishedAt ? transport[exchange.transport || ''] || '调用结束' : exchange.requestSentAt ? '请求已发送，等待响应' : '正在准备或发送请求' }}<span v-if="exchange.httpStatus"> · HTTP {{ exchange.httpStatus }}</span></p>
        <p v-if="exchange.uploadIssue === 'UPLOAD_REJECTED'" class="trace-warning">供应商拒绝上传。{{ exchange.uploadReason || '请检查文件格式、大小及供应商权限。' }}</p>
        <p v-else-if="exchange.uploadIssue === 'UPLOAD_ADDRESS_UNUSABLE'" class="trace-warning">供应商返回的文件信息或临时地址不可用。</p>
        <p v-else-if="exchange.uploadIssue === 'UPLOAD_RESULT_UNKNOWN'" class="trace-warning">未能确认素材上传结果。</p>
        <p v-if="exchange.uploadEndpoint" class="muted">上传接口：{{ exchange.uploadEndpoint }}</p>
        <p v-if="exchange.gatewaySessionId" class="muted">网关追踪编号（Gw-Session-Id）：{{ exchange.gatewaySessionId }}</p>
        <p v-if="exchange.diagnostic?.exceptionType === 'RemoteProtocolError'" class="trace-warning">连接在完整响应返回前中断，无法确认生成结果。</p>
        <p v-if="exchange.diagnostic?.exceptionType" class="muted">异常类型：{{ exchange.diagnostic.exceptionType }}<span v-if="exchange.diagnostic.receivedBytes != null"> · 已接收 {{ exchange.diagnostic.receivedBytes }} 字节</span></p>
        <p class="muted">请求发送完成：{{ time(exchange.requestSentAt || null) }}<br />响应正文接收完成：{{ time(exchange.responseBodyAt || null) }}</p>
        <dl v-if="exchange.timingsMs" class="trace-timings"><template v-for="(value, key) in exchange.timingsMs" :key="key"><div v-if="phaseName(key)"><dt>{{ phaseName(key) }}</dt><dd>{{ duration(value) }}</dd></div></template></dl>
        <p v-if="exchange.issue" class="muted">诊断代码：{{ exchange.issue }}</p>
        <p v-if="exchange.diagnostic?.failedPhase" class="trace-warning">失败环节：{{ phaseName(exchange.diagnostic.failedPhase) || exchange.diagnostic.failedPhase }}</p>
        <p v-if="exchange.httpStatus && exchange.httpStatus >= 400" class="trace-warning">本次请求失败 · HTTP {{ exchange.httpStatus }}。可展开响应查看网关返回的原因。</p>
        <p v-if="exchange.endpoint" class="endpoint">{{ exchange.method }} {{ exchange.endpoint }}</p>
        <p v-if="exchange.curl && ['register','video_submit','image'].includes(call.operation)" class="muted">复制不会发送请求。手动执行可能重复注册或产生费用。</p>
        <Button v-if="exchange.curl" type="button" size="sm" variant="outline" @click="copyCurl(exchange.curl)">复制 cURL</Button>
        <details v-if="exchange.curl"><summary>查看 cURL</summary>
          <p v-if="call.operation === 'upload'" class="muted">导入后请为 file 选择原文件或对应上传副本。</p>

          <p class="muted">发送前请填写 API_KEY。<template v-if="exchange.curl.includes('{{MEDIA_URL_')">部分历史链接无法还原，请替换对应的媒体变量。</template><template v-else>临时媒体链接仅在有效期内可用。</template></p>

          <pre>{{ exchange.curl }}</pre>
        </details>
        <details v-if="exchange.diagnostic"><summary>网络诊断 · 错误码与响应头</summary><pre>{{ JSON.stringify(exchange.diagnostic, null, 2) }}</pre></details>
        <details><summary>Request · 实际请求</summary><p class="muted">凭据已隐藏。临时媒体链接请勿外传。</p><p v-if="exchange.requestBodyBytes != null">正文大小：{{ exchange.requestBodyBytes }} 字节</p><p v-if="exchange.requestBodySha256">正文 SHA-256：{{ exchange.requestBodySha256 }}</p><pre>{{ JSON.stringify({ method: exchange.method, url: exchange.endpoint, headers: exchange.headers, body: exchange.request }, null, 2) }}</pre></details>
        <details><summary>Response · 实际响应</summary><p class="muted">临时媒体链接可能已过期。无法还原或无权查看的地址仍隐藏。</p><pre v-if="exchange.response != null">{{ JSON.stringify(exchange.response, null, 2) }}</pre><p v-else class="muted">尚未记录响应正文</p></details>
      </div>
    </details>
    </details>
    <p v-if="execution.events.length >= 200" class="muted">时间线展示最近 200 个执行节点。</p>
  </section>
</template>
<style scoped>
.pipeline > summary { gap:10px; padding:6px 4px; }
.pipeline strong { font-weight:500; min-width:0; }
.pipeline small { display:block; color:var(--muted-foreground); font-size:11px; font-weight:400; }
.pipeline p { overflow-wrap:anywhere; }
.pipeline .endpoint { font-family:monospace; }
.pipeline > summary > :deep(.step-status) { margin-left:auto; }
.call-evidence > summary > span { flex-shrink:0; }

.execution-trace { margin:4px 0 0; color:var(--foreground); font-size:12px; line-height:1.55; font-variant-numeric:tabular-nums; }
h3 { margin:0; font-size:13px; font-weight:600; }
.muted,.material-row > div,summary > span,time,.timeline th,.trace-timings dt { color:var(--muted-foreground); }
.fold,.call-evidence { border-top:1px solid var(--border); }
summary { display:flex; align-items:center; gap:8px; min-height:40px; cursor:pointer; font-size:13px; font-weight:500; list-style:none; padding:2px 4px; }
summary::-webkit-details-marker { display:none; }
summary::after { content:''; width:6px; height:6px; flex:none; margin-left:auto; margin-right:3px; border:solid var(--muted-foreground); border-width:0 1.5px 1.5px 0; transform:rotate(-45deg); }
details[open] > summary::after { transform:rotate(45deg); }
summary > span { margin-left:auto; font-size:12px; font-weight:400; }
summary:has(> span)::after { margin-left:4px; }
summary:hover { background:var(--surface-raised); }
summary:focus-visible { outline:2px solid var(--el-color-primary); outline-offset:-2px; }
.material-row { display:grid; grid-template-columns:minmax(75px,1fr) 2fr; gap:12px; padding:6px 10px; border-bottom:1px solid var(--border); }
.reference-name { display:flex; align-items:center; gap:8px; color:var(--foreground); }
.material-thumb { width:44px; height:32px; flex:0 0 44px; border-radius:4px; font-size:10px; }
.poll-note { margin:2px 8px 12px; line-height:1.7; }
.material-row { align-items:center; }
.material-row strong { font-weight:500; }
.material-row p { margin:0; }
.fold[open] { padding-bottom:10px; }
.timeline { width:100%; border-collapse:collapse; font-size:12px; }
.timeline th,.timeline td { text-align:left; padding:8px 10px; }
.timeline th { background:var(--surface-raised); font-weight:500; }
.timeline td { border-bottom:1px solid var(--border); }
.timeline td:first-child { width:1%; white-space:nowrap; }
.timeline td:first-child { width:12.5em; }
.timeline time small { font-size:inherit; }
@media(max-width:540px) { .timeline td:first-child { width:7em; } .timeline time small { display:block; } }

.timeline tr:last-child td { border:0; }
.execution-trace > h3 { border-top:1px solid var(--border); padding:12px 4px 5px; }
.call-evidence { padding-inline:8px; }
.call-evidence > summary { padding-inline:4px; }
.call-evidence p { margin:5px 4px; overflow-wrap:anywhere; }
.call-evidence details { border-top:1px solid var(--border); }
.call-evidence details > summary { font-size:12px; min-height:32px; }
.trace-warning { color:var(--el-color-warning); }
.rejected .material-thumb { outline:2px solid var(--el-color-warning); }
.material-row .trace-warning { overflow-wrap:anywhere; }
.trace-timings { padding:6px 10px; background:var(--surface-raised); border-radius:6px; }
.trace-timings > div { display:flex; justify-content:space-between; gap:12px; padding:3px 0; }
.trace-timings dd { margin:0; }
pre { white-space:pre-wrap; overflow-wrap:anywhere; max-height:280px; overflow:auto; padding:10px; background:var(--surface); border:1px solid var(--border); border-radius:6px; }
</style>
