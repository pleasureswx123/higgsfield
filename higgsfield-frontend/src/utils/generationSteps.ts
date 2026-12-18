import type { GenerationSnapshot } from '@/api/generations'
import type { StepState } from '@/components/projects/GenerationStepStatus.vue'

type Call = NonNullable<GenerationSnapshot['execution']>['calls'][number]
export function generationSteps(detail: GenerationSnapshot) {
  const trace = detail.execution
  const calls = trace?.calls ?? []
  const refs = trace?.references ?? []
  const portraits = refs.filter(ref => ref.portrait)
  const reused = refs.filter(ref => ref.transfers.some(item => item.mode === 'reuse'))
  const submit = calls.filter(call => call.operation === 'video_submit')
  const checking = calls.filter(call => call.operation === 'asset_get' && !call.groupAction)
  const preparing = ['accepted', 'preparing'].includes(detail.orchestrationState)
  const blocked = (detail.orchestrationState === 'blocked' || detail.diagnostic?.code === 'ASSET_REGISTRATION_REJECTED')
    && detail.upstreamState === 'not_submitted' && detail.diagnostic?.phase !== 'submit'
  const diagnosis = detail.diagnostic
  const code = diagnosis?.code ?? ''
  const ready = submit.length > 0 || detail.executionStage === 'references_ready'
  const stopped = detail.orchestrationState === 'submission_unknown' || detail.upstreamState === 'failed'
  const steps: { title: string; state: StepState; label: string; calls: Call[]; note: string }[] = []
  function step(title: string, items: Call[], done: boolean, active: boolean, label: string, note = '', attention = false) {
    const recovered = done && items.some(c => c.urlExpired || (c.httpStatus ?? 0) >= 400 || c.exchanges.some(e => e.transport === 'timeout'))
    const state = attention ? 'attention' : recovered ? 'recovered' : done ? 'done' : active ? 'active' : 'pending'
    steps.push({ title, state, label: recovered ? '已恢复' : label, calls: items, note })
  }
  if (detail.kind !== 'video') {
    step('供应商调用', calls, false, false, '调用记录')
    return steps
  }
  const uploads = calls.filter(c => c.operation === 'upload')
  const registration = calls.filter(c => c.operation === 'register' || c.groupAction)
  const portrait = portraits.length > 0 || registration.length > 0 || checking.length > 0
  const needUpload = !!(refs.length || uploads.length)
  const waitingUpload = /^(UPLOAD_|PROVIDER_UPLOAD)/.test(code)
  const waitingRegistration = code.startsWith('ASSET_REGISTRATION') && !code.endsWith('REJECTED')
  const waitingStatus = code.startsWith('ASSET_') && !waitingRegistration
  const working = detail.orchestrationState === 'preparing'
  const last = calls.at(-1)
  const target = waitingUpload ? 0 : waitingRegistration ? 1 : waitingStatus ? 2 :
    last?.operation === 'asset_get' && !last.groupAction ? 2 : last?.operation === 'register' || last?.groupAction ? 1 : 0
  const status = (index: number) => blocked && target === index ? '已停止' : ''
  const allSent = refs.length > 0 && refs.every(ref => {
    const lastUpload = uploads.filter(c => c.ordinals?.includes(ref.ordinal)).at(-1)
    return reused.includes(ref) || (!!lastUpload?.expiresAt && !lastUpload.issue && Date.parse(lastUpload.expiresAt) > Date.now())
  })
  const uploaded = needUpload && (ready || (allSent && !waitingUpload))
  step('上传参考素材', uploads, uploaded, working && !ready && target === 0 && needUpload,
    status(0) || (!needUpload ? '无需上传' : waitingUpload && !blocked ? '等待上传' :
      uploaded && reused.length === refs.length && refs.length ? '已复用' : ''),
    reused.length ? '已复用 ' + reused.length + ' 份素材的有效链接或已注册身份。' : '', blocked && target === 0)
  const registered = portrait && (ready || (!waitingRegistration && portraits.length > 0 &&
    portraits.every(ref => checking.some(c => c.ordinals?.includes(ref.ordinal)))))
  const available = portrait && (ready || (portraits.length > 0 && !waitingRegistration &&
    portraits.every(ref => checking.filter(c => c.ordinals?.includes(ref.ordinal)).at(-1)?.assetStatus === 'Active')))
  step('注册人物素材', registration, registered, working && !ready && target === 1,
    status(1) || (!portrait ? '无需注册' : waitingRegistration ? '核查中' : ''),
    registration.some(c => c.groupAction === 'reconcile') ? '已按原素材组核查注册结果，可展开查看每次调用。' : '',
    blocked && target === 1)
  step('查询素材状态', checking, available, working && !available && target === 2,
    status(2) || (!portrait ? '无需查询' : !ready && code === 'ASSET_PROCESSING' ? '审核中' : ''),
    portrait ? '所有人物素材可用后才会提交视频生成。' : '', blocked && target === 2)
  const accepted = submit.some(c => c.acceptance === 'accepted') || ['queued','running','succeeded'].includes(detail.upstreamState)
  step('创建视频任务', submit, accepted, detail.orchestrationState === 'submitting',
    accepted ? '已受理' : submit.some(c => c.acceptance === 'rejected') ? '已拒绝' : stopped ? '需核实' : '', preparing ? '任务已保存，素材准备期间无需重复提交。' : '', stopped && !accepted)
  const polls = calls.filter(c => c.operation === 'video_poll')
  const paused = diagnosis?.code === 'MEDIA_MANUAL_REVIEW_REQUIRED'
  step('查询生成进度', polls, detail.upstreamState === 'succeeded', detail.orchestrationState === 'running' && !paused,
    paused ? '需核查' : detail.upstreamState === 'queued' ? '排队中' : detail.upstreamState === 'running' ? '生成中' : '',
    '', !!paused || (stopped && accepted))
  const { failed, pending, ready: saved } = detail.archiveSummary
  step('下载并归档到 NAS', [], !!saved && !failed && !pending, !!pending,
    failed ? '保存异常' : saved && !pending ? '已归档' : '', '', !!failed)
  return steps
}
