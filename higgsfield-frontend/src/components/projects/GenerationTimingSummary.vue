<script setup lang="ts">
import GenerationStepStatus, { type StepState } from './GenerationStepStatus.vue'
import { generationStage, preparationFailure, submissionIssue } from '@/utils/generationFeedback'
import { computed } from 'vue'
import type { GenerationSnapshot } from '@/api/generations'
import { archiveTimingText } from '@/utils/archiveProgress'
import { formatProjectDate } from '@/utils/projects'

const props = defineProps<{ detail: GenerationSnapshot; now: number }>()
const pausedAt = computed(() => {
  const task = props.detail
  if (!['submission_unknown', 'running'].includes(task.orchestrationState)) return null
  const events = task.execution?.events ?? []
  const review = events.filter(event => event.code === 'manual_review_required' || event.code === 'manual_requery').at(-1)
  if (review?.code === 'manual_requery' || task.executionStage === 'manual_requery') return null
  return review?.time ?? events.filter(event => event.code === 'unknown_capacity_released').at(-1)?.time ?? null
})
const total = computed(() => {
  const task = props.detail
  const events = task.execution?.events ?? []
  const start = Date.parse(events.find(event => event.code === 'accepted')?.time ?? task.createTime)
  const ended = task.orchestrationState === 'blocked' ||
    (task.orchestrationState === 'finished' && !task.archiveSummary.pending)
  const last = ended && events.filter(event =>
    ['archived', 'archive_failed', 'source_expired', 'finished', 'blocked'].includes(event.code ?? '')
  ).at(-1)
  const end = pausedAt.value ? Date.parse(pausedAt.value) : ended ? (last ? Date.parse(last.time) : NaN) : props.now
  if (!Number.isFinite(end - start) || end < start) return null
  return { label: pausedAt.value ? '暂停前耗时' : ended ? '总耗时' : '已用时', value: elapsed(end - start) }
})
const createCalls = computed(() => (props.detail.execution?.calls ?? []).filter(call => call.operation === 'video_submit'))
const poll = computed(() => props.detail.execution?.pollSummary)
const imageWaits = computed(() => props.detail.execution?.supplierWaits?.filter(wait => wait.operation === 'image') ?? [])
const phase = computed(() => generationStage(props.detail))
const rejected = computed(() => submissionIssue(props.detail))
const generating = computed(() => !pausedAt.value && phase.value >= 0 && phase.value < 3)
const videoTrace = computed(() => props.detail.kind === 'video' && !!props.detail.execution)
function createStatus(call: NonNullable<GenerationSnapshot['execution']>['calls'][number]): StepState {
  if (call.acceptance === 'accepted') return 'done'
  if (call.finishedAt || !generating.value) return 'attention'
  return 'active'
}
function createLabel(call: NonNullable<GenerationSnapshot['execution']>['calls'][number]) {
  if (call.acceptance === 'rejected') return '已拒绝'
  if (call.acceptance !== 'unknown') return
  if (rejected.value && call === createCalls.value.at(-1)) return '已拒绝'
  if (props.detail.orchestrationState === 'submission_unknown') return '待核实'
}
const executionFailure = computed(() => props.detail.upstreamState === 'failed' ? props.detail.executionIssue : undefined)
const pollStatus = computed<StepState>(() => {
  if (executionFailure.value) return 'attention'
  if (poll.value?.resultAt || props.detail.upstreamState === 'succeeded') return 'done'
  if (poll.value?.count) return generating.value ? 'active' : 'attention'
  return 'pending'
})
interface Stage { state?: StepState; statusLabel?: string; id: string; title: string; start: string; end?: string; note: string }
const intervalTitles: Record<string, string> = {
  accepted: '排队等待后台领取', worker_claimed: '启动后台任务', preparing: '校验生成配置',
  references_preparing: '准备参考素材与请求参数', references_ready: '准备提交',
  submitting: '调用生成接口', response_received: '处理供应商响应',
  running: '等待供应商状态更新', results_saving: '处理生成结果',
}
const stages = computed(() => {
  const trace = props.detail.execution
  if (!trace) return []
  const rows: Stage[] = []
  const poll = trace.pollSummary
  const failure = preparationFailure(props.detail)
  const points = trace.events.map(event => ({ ...event }))
  if (rejected.value) {
    for (const point of points) {
      if (point.code === 'submission_unknown') point.label = '供应商拒绝提交'
    }
  }
  if (poll?.firstQueryAt) {
    points.push({ id: 'first-poll', code: 'first_poll', time: poll.firstQueryAt, label: '开始首次查询' })
  }
  if (poll?.resultAt) {
    points.push({ id: 'result-poll', code: 'poll_result', time: poll.resultAt, label: '查到视频结果' })
  }
  points.sort((a, b) => Date.parse(a.time) - Date.parse(b.time))
  // 后台每次核查都会再次领取，阶段耗时只展示首轮起点，逐次证据保留在执行时间线。
  const repeated = new Set<string>()
  const main = points.filter(point => {
    if (point.code && ['worker_claimed', 'references_preparing', 'preparing'].includes(point.code)) {
      if (repeated.has(point.code)) return false
      repeated.add(point.code)
    }
    return true
  }).filter(point => !point.outputId && point.code !== 'usage.updated' &&
    !(point.code === 'running' && poll?.firstQueryAt &&
      Date.parse(point.time) >= Date.parse(poll.firstQueryAt) && (!poll.resultAt || Date.parse(point.time) < Date.parse(poll.resultAt))))
  const refusalPoint = rejected.value && (main.find(item => item.code === 'submission_unknown') ?? main.find(item => item.code === 'finished'))
  for (const [index, point] of main.entries()) {
    const next = main[index + 1]
    const code = point.code || ''
    const named = intervalTitles[code]
    if (rejected.value && point === refusalPoint) {
      rows.push({ id: point.id, start: point.time, state: 'attention', statusLabel: '已拒绝',
        title: rejected.value.title, note: rejected.value.message })
    } else if (failure && (code === 'blocked' || code === 'finished')) {
      rows.push({ id: point.id, start: point.time, state: 'attention', statusLabel: '生成失败',
        title: '参考素材未通过供应商审核', note: failure.message })
    } else if (executionFailure.value && code === 'finished') {
      rows.push({ id: point.id, start: point.time, state: 'attention', statusLabel: '生成失败',
        title: executionFailure.value.title, note: executionFailure.value.message })
    } else if (code === 'submission_unknown') {
      const timeout = props.detail.requestState === 'gateway_timeout'
      const resolved = ['succeeded', 'failed', 'cancelled'].includes(props.detail.upstreamState)
      rows.push({ id: point.id, start: point.time, state: resolved ? 'recovered' : 'attention',
        statusLabel: resolved ? '已核实' : '待核实',
        title: timeout ? '供应商网关超时（HTTP 504）' : point.label,
        note: resolved ? '后续已确认供应商状态。' : '未取得生成结果，是否扣费尚未确认，请勿重复提交。' })
    } else if (code === 'manual_review_required') {
      const resumed = main.slice(index + 1).some(item => item.code === 'manual_requery')
      rows.push({ id: point.id, start: point.time, state: resumed ? 'recovered' : 'attention',
        statusLabel: resumed ? '已恢复' : '已暂停', title: '自动核查', note: pausedAt.value && !resumed && !rejected.value
          ? '请联系管理员向供应商核实生成结果和费用。平台不会自动重新生成。' : '' })
    } else if (code === 'unknown_capacity_released') {
      rows.push({ id: point.id, start: point.time, title: '释放平台并发名额', note: '' })
    } else if (next && (named || code === 'first_poll' || code === 'poll_result')) {
      let title = named || '记录生成结果'
      if (code === 'first_poll') title = next.code === 'poll_result' ? '等待视频结果' : '查询视频状态'
      if (next.code === 'first_poll' && code === 'running') title = '等待首次查询'
      rows.push({ id: point.id, title, start: point.time, end: next.time,
        note: code === 'first_poll' && next.code === 'poll_result' ? '首次查询至查到成片，含查询间隔' : point.label + ' → ' + next.label })
    } else {
      const issue = ['blocked', 'task.problem'].includes(code) ||
        (!next && (props.detail.upstreamState === 'failed' || props.detail.upstreamState === 'cancelled'))
      const active = !next && generating.value && (named || code === 'first_poll' || code === 'poll_result')
      rows.push({ id: point.id, title: code === 'finished' ? '生成任务执行结束' :
        active ? (named || (code === 'first_poll' ? '等待视频结果' : '记录生成结果')) : point.label,
        state: issue ? 'attention' : active ? 'active' : 'done', start: point.time, note: '' })
    }
  }
  for (const output of props.detail.outputs) {
    const events = points.filter(point => point.outputId === output.id)
    const name = { image: '图片', video: '视频', text: '文本' }[output.kind] +
      (props.detail.outputs.length > 1 ? ' ' + (output.ordinal + 1) : '')
    for (const [index, point] of events.entries()) {
      const next = events[index + 1]
      const waiting = point.archiveState === 'not_started'
      const saving = point.archiveState === 'archiving'
      const failureState = output.archiveState === 'archived' ? 'recovered' : 'attention'
      const failed = (state?: string | null) => state === 'archive_failed' || state === 'source_expired'
      if ((waiting || saving) && next) {
        rows.push({ id: point.id, title: waiting ? '等待保存' + name : '保存' + name,
          state: failed(next.archiveState) ? failureState : 'done',
          start: point.time, end: next.time,
          note: (saving && next.archiveState === 'archived' && output.kind === 'video' && archiveTimingText(output.archiveProgress))
            || point.label + ' → ' + next.label })
      } else {
        rows.push({ id: point.id, title: name + ' · ' + point.label,
          state: failed(point.archiveState) ? failureState :
            !next && (waiting || saving) && output.archiveState === point.archiveState ? 'active' : 'done', start: point.time, note: '' })
      }
    }
  }
  for (const point of points.filter(item => item.code === 'usage.updated')) {
    rows.push({ id: point.id, title: point.label, start: point.time, note: '' })
  }
  return rows.sort((a, b) => Date.parse(a.start) - Date.parse(b.start))
})
const upcoming = computed(() => {
  if (!generating.value) return []
  const titles = []
  if (phase.value === 0) titles.push('准备素材与请求参数')
  if (phase.value < 2) titles.push('调用生成接口')
  if (videoTrace.value && !poll.value?.count && pollStatus.value !== 'done') titles.push('查询视频结果')
  if (props.detail.kind !== 'chat' && !props.detail.outputs.length) titles.push('保存生成结果')
  return titles
})
function elapsed(ms: number) {
  if (ms < 1000) return ms + ' 毫秒'
  const centiseconds = Math.round(ms / 10)
  const minutes = Math.floor(centiseconds / 6000)
  const seconds = ((centiseconds % 6000) / 100).toFixed(2)
  return (minutes ? minutes + ' 分 ' : '') + seconds + ' 秒'
}
function timestamp(value: string, other: string) {
  const date = new Date(value)
  const clock = date.toLocaleTimeString('zh-CN', { hour12: false })
  const precise = Math.abs(date.getTime() - Date.parse(other)) < 1000 && other !== value
    ? clock + '.' + String(date.getMilliseconds()).padStart(3, '0') : clock
  return date.toDateString() === new Date(other).toDateString() ? precise : formatProjectDate(value).split(' ')[0] + ' ' + precise
}
</script>

<template>
  <section v-if="videoTrace" class="request-overview" aria-label="视频接口耗时">
    <h3>视频接口耗时</h3>
    <div v-if="!createCalls.length" class="api-step"><strong>创建任务</strong><GenerationStepStatus v-if="phase < 2 && phase >= 0" state="pending" /><b v-else>暂无调用记录</b></div>
    <div v-for="(call, index) in createCalls" :key="call.id" class="api-step">
      <strong>创建任务<template v-if="createCalls.length > 1"> · 第 {{ index + 1 }} 次</template></strong><GenerationStepStatus :state="createStatus(call)" :label="createLabel(call)" />
      <template v-for="(exchange, attempt) in call.exchanges" :key="attempt">
        <b>{{ exchange.timingsMs?.total != null ? elapsed(exchange.timingsMs.total) : exchange.finishedAt ? '耗时未记录' : '等待响应' }}</b>
        <span>{{ exchange.responseBodyAt && call.acceptance === 'accepted' ? '开始调用至收完创建响应，取得任务编号' : '从开始调用至本次请求结束' }}</span>
      </template>
      <b v-if="!call.exchanges.length">暂无请求耗时记录</b>
    </div>
    <div class="api-step">
      <strong>查询任务</strong><GenerationStepStatus :state="pollStatus" :label="executionFailure ? '生成失败' : undefined" />
      <b v-if="executionFailure">{{ executionFailure.title }}</b>
      <b v-else-if="poll?.count">{{ poll.resultWaitMs != null ? elapsed(poll.resultWaitMs) : '尚无成功结果记录' }}</b>
      <span v-if="poll?.count">共查询 {{ poll.count }} 次<template v-if="poll.resultWaitMs != null"> · 首次查询至取得视频地址，含查询间隔</template></span>
    </div>
  </section>
  <section v-for="(wait, index) in imageWaits" :key="index" class="request-overview" aria-label="图片请求耗时">
    <h3>图片请求耗时<template v-if="imageWaits.length > 1"> · 第 {{ index + 1 }} 次</template></h3>
    <p>从生成请求发送完成时开始计时</p>
    <dl>
      <div v-if="wait.headersMs != null"><dt>收到接口响应头</dt><dd>{{ elapsed(wait.headersMs) }}</dd></div>
      <div v-if="wait.bodyMs != null"><dt>收完本次接口响应</dt><dd>{{ elapsed(wait.bodyMs) }}</dd></div>
    </dl>
    <p v-if="wait.bodyMs == null">{{ wait.sent ? (wait.finished ? '调用已结束，缺少完整响应记录' : '等待完整响应') : '尚无发送完成时间记录' }}<template v-if="wait.elapsedMs != null"> · {{ elapsed(wait.elapsedMs) }}</template></p>
  </section>
  <section v-if="stages.length || upcoming.length" class="stage-panel" aria-label="阶段耗时">
    <header class="stage-heading"><h3>阶段耗时</h3>
      <div v-if="total" class="total"><span>{{ total.label }}</span><b>{{ total.value }}</b></div>
    </header>
    <ol>
      <li v-for="stage in stages" :key="stage.id" :data-state="stage.state || 'done'" :aria-current="stage.state === 'active' ? 'step' : undefined">
        <div class="stage-caption"><div class="stage-title"><GenerationStepStatus :state="stage.state || 'done'" :label="stage.statusLabel" /><strong>{{ stage.title }}</strong></div><span v-if="stage.note">{{ stage.note }}</span></div>
        <div class="stage-value"><b v-if="stage.end">{{ elapsed(Date.parse(stage.end) - Date.parse(stage.start)) }}</b>
          <span>{{ timestamp(stage.start, stage.end || stage.start) }}<template v-if="stage.end"> – {{ timestamp(stage.end, stage.start) }}</template></span>
        </div>
      </li>
      <li v-for="title in upcoming" :key="title" data-state="pending"><div class="stage-title"><GenerationStepStatus state="pending" /><strong>{{ title }}</strong></div></li>
    </ol>
  </section>
</template>

<style scoped>
.stage-caption > span { white-space: pre-line; }
.request-overview { margin-bottom:12px; padding:14px 16px; border:1px solid var(--border); border-radius:10px; }
.request-overview h3 { margin:0; }
.request-overview p { margin:3px 0 0; font-size:12px; color:var(--muted-foreground); }
.request-overview dl { margin:10px 0 0; display:flex; flex-wrap:wrap; gap:8px 24px; }
.request-overview dl:empty { display:none; }
.request-overview dl > div { display:flex; flex-wrap:wrap; align-items:baseline; gap:4px 8px; }
.request-overview dt { font-size:12px; color:var(--muted-foreground); }
.request-overview dd { margin:0; font-size:13px; font-weight:550; font-variant-numeric:tabular-nums; }
.api-step { display:grid; grid-template-columns:1fr auto; align-items:baseline; gap:3px 12px; padding-top:10px; }
.api-step + .api-step { margin-top:10px; border-top:1px solid var(--border); }
.api-step b { grid-column:2; text-align:right; font-variant-numeric:tabular-nums; }
.api-step > .step-status { grid-column:2; justify-self:end; }
.api-step > span:not(.step-status) { grid-column:1 / -1; }
.stage-heading,.total { display:flex; align-items:baseline; gap:8px; }
.stage-heading { justify-content:space-between; flex-wrap:wrap; margin-bottom:9px; }
.stage-heading h3 { margin:0; }
.total { font-variant-numeric:tabular-nums; }
.stage-panel { border:1px solid var(--border); background:var(--surface); border-radius:10px; padding:14px 16px; }
h3 { margin:0 0 9px; font-size:13px; font-weight:600; }
ol { margin:0; padding:0; list-style:none; }
li { display:flex; justify-content:space-between; align-items:baseline; gap:12px; position:relative; padding:8px 0 8px 16px; }
li { padding:7px 8px; border-radius:6px; }
li[aria-current="step"] { background:color-mix(in srgb,var(--primary) 10%,var(--surface)); }
li[data-state="pending"] strong { color:var(--muted-foreground); font-weight:400; }
.stage-title { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.stage-caption,.stage-value { display:grid; gap:3px; }
.stage-value { text-align:right; font-variant-numeric:tabular-nums; }
strong,b { font-size:13px; font-weight:550; line-height:1.6; }
span { font-size:12px; line-height:1.55; color:var(--muted-foreground); }
</style>
