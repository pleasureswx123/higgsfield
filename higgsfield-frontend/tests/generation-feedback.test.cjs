const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { runInNewContext } = require('node:vm')
const ts = require('typescript')
const exportsObject = {}
runInNewContext(ts.transpileModule(readFileSync('src/utils/generationFeedback.ts', 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText, { exports: exportsObject, Date })
const { generationFeedback } = exportsObject
const base = { createTime: '2026-11-04T10:00:00Z', orchestrationState: 'accepted', upstreamState: 'not_submitted', archiveSummary: { total: 0, ready: 0, failed: 0, pending: 0 } }
test('平台接收不等于供应商生成，超时不伪造失败并停止无限转圈', () => {
 const queued = generationFeedback(base, Date.parse(base.createTime) + 1000)
 assert.equal(queued.label, '等待启动'); assert.equal(queued.busy, true)
 const delayed = generationFeedback(base, Date.parse(base.createTime) + 120000)
 assert.equal(delayed.label, '请求尚未发出'); assert.equal(delayed.busy, true); assert.equal(delayed.spinning, false)
 assert.match(delayed.description, /尚未向生成服务发送请求/)
 assert.doesNotMatch(delayed.description, /联系管理员/)
 assert.equal(base.orchestrationState, 'accepted')
})
test('生成、保存和完成分开显示；未知结果继续防重复提交', () => {
 assert.equal(generationFeedback({ ...base, orchestrationState: 'running', upstreamState: 'running' }).label, '生成中')
 assert.equal(generationFeedback({ ...base, orchestrationState: 'finished', upstreamState: 'succeeded', archiveSummary: { total: 1, ready: 0, failed: 0, pending: 1 } }).busy, true)
 assert.equal(generationFeedback({ ...base, orchestrationState: 'finished', upstreamState: 'succeeded', archiveSummary: { total: 1, ready: 1, failed: 0, pending: 0 } }).busy, false)
 assert.equal(generationFeedback({ ...base, orchestrationState: 'submission_unknown' }).busy, false)
 assert.equal(generationFeedback({ ...base, upstreamState: 'failed' }).label, '生成失败')
 assert.equal(generationFeedback({ ...base, orchestrationState: 'submitting', requestState: 'awaiting_response' }).label, '等待响应')
 assert.equal(generationFeedback({ ...base, orchestrationState: 'submission_unknown', requestState: 'transport_error' }).label, '结果暂未确认')
 assert.equal(generationFeedback({ ...base, orchestrationState: 'submission_unknown', requestState: 'gateway_timeout' }).label, '供应商网关超时')
})

test('受理后按钮恢复，排队准备生成均不锁住创作入口', () => {
 const { generationSubmissionFeedback: button } = exportsObject
 for (const state of ['accepted', 'preparing', 'submitting', 'running', 'submission_unknown', 'finished']) {
  const result = button({ ...base, orchestrationState: state })
  assert.equal(result.busy, false); assert.equal(result.spinning, false)
 }
})
test('供应商名额与未知占用有明确原因且不持续转圈', () => {
 for (const state of ['accepted', 'preparing']) {
  const paused = generationFeedback({...base, orchestrationState: state, queueReason: 'channel_paused'})
  assert.equal(paused.label, '等待供应商恢复')
  assert.equal(paused.busy, false)
 }
 const full = generationFeedback({ ...base, queueReason: 'capacity_full' })
 assert.equal(full.label, '等待生成名额'); assert.equal(full.spinning, false)
 const unknown = generationFeedback({ ...base, queueReason: 'capacity_unknown' })
 assert.equal(unknown.label, '排队暂时延迟'); assert.equal(unknown.busy, false)
 assert.match(unknown.description, /自动开始/)
})

 test('只显示真实已用时间，结束和未知结果不继续计时，不虚构完成百分比', () => {
 const {generationElapsed: elapsed, generationStage: stage} = exportsObject
 const now = Date.parse(base.createTime) + 65000
 assert.equal(elapsed(base, now), '已等待 1 分 5 秒')
 assert.equal(elapsed({...base, orchestrationState:'submitting'}, now), '已用时 1 分 5 秒')
 assert.equal(elapsed({...base, createTime:'invalid'}, now), '')
 assert.equal(elapsed({...base, orchestrationState:'finished'}, now), '')
 assert.equal(elapsed({...base, orchestrationState:'submission_unknown'}, now), '')
 assert.equal(stage({...base, executionStage:'results_saving', orchestrationState:'submitting'}), 3)
 assert.equal(stage({...base, orchestrationState:'submission_unknown'}), -1)
 const unknown = generationFeedback({...base, orchestrationState:'submission_unknown', requestState:'transport_error'})
 assert.match(unknown.description, /无法确认是否成功或扣费/)
 assert.match(unknown.description, /不会自动重新生成/)
 })

const stepsModule = {}
runInNewContext(ts.transpileModule(readFileSync('src/utils/generationSteps.ts', 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }
}).outputText, { exports: stepsModule, Date })

test('视频预处理异常按环节呈现，核查成功保留历史 502，已受理不再显示等待', () => {
  const upload = { operation: 'upload', beforeSubmit: true, httpStatus: 200, exchanges: [] }
  const register = { operation: 'register', beforeSubmit: true, httpStatus: 502, exchanges: [] }
  const lookup = { operation: 'asset_get', groupAction: 'reconcile', httpStatus: 200, exchanges: [] }
  const detail = { ...base, kind: 'video', orchestrationState: 'preparing',
    diagnostic: { phase: 'prepare', code: 'ASSET_REGISTRATION_CHECKING' },
    execution: { references: [{ ordinal: 0, portrait: true, transfers: [{ mode: 'reuse' }] }], calls: [upload, register, lookup] } }
  const steps = stepsModule.generationSteps(detail)
  assert.equal(steps.length, 6)
  assert.equal(steps[0].label, '已复用')
  assert.equal(steps[1].state, 'active')
  assert.equal(steps[1].calls.length, 2)
  assert.equal(steps[2].calls.length, 0)
  assert.equal(steps[3].state, 'pending')
  detail.orchestrationState = 'blocked'
  detail.diagnostic.code = 'ASSET_REGISTRATION_BLOCKED'
  assert.equal(stepsModule.generationSteps(detail)[1].label, '已停止')
  detail.orchestrationState = 'running'
  detail.upstreamState = 'running'
  detail.diagnostic = null
  detail.execution.calls.push({ operation: 'asset_get', assetStatus: 'Active', ordinals: [0], exchanges: [] },
    { operation: 'video_submit', acceptance: 'accepted', exchanges: [] })
  const active = stepsModule.generationSteps(detail)
  assert.equal(active[1].state, 'recovered')
  assert.equal(active[2].state, 'done')
  assert.equal(active[3].label, '已受理')
  assert.equal(active[4].state, 'active')
})

test('画廊按项目和保存目录展示个人进行中任务，完成后退出占位', () => {
  const task = { ...base, projectId: '34', kind: 'image', id: '1' }
  const rows = [
    task,
    { ...task, id: '2', kind: 'video', folderId: '79', createTime: '2026-11-04T10:01:00Z' },
    { ...task, id: '3', folderId: '80', orchestrationState: 'finished', archiveSummary: { pending: 1 } },
    { ...task, id: '4', orchestrationState: 'submission_unknown' },
    { ...task, id: '5', orchestrationState: 'finished' },
    { ...task, id: '6', upstreamState: 'failed' },
    { ...task, id: '7', projectId: '35' },
    { ...task, id: '8', kind: 'chat' },
    { ...task, id: '9', upstreamState: 'cancelled' },
  ]
  const ids = folder => exportsObject.galleryGenerations(rows, '34', folder).map(row => row.id)
  assert.deepEqual(ids(null), ['2', '1', '3'])
  assert.deepEqual(ids('79'), ['2'])
  assert.deepEqual(ids('80'), ['3'])
  assert.deepEqual(ids('81'), [])
  assert.equal(rows[0].id, '1')
})

test('明确审核拒绝的新旧任务都显示失败及供应商原因', () => {
  const diagnostic = { code: 'ASSET_REGISTRATION_REJECTED', phase: 'prepare', message: '输入视频可能涉及版权限制。' }
  for (const orchestrationState of ['finished', 'blocked']) {
    const task = { ...base, orchestrationState, diagnostic }
    const feedback = generationFeedback(task)
    assert.equal(feedback.label, '生成失败')
    assert.equal(feedback.description, diagnostic.message)
    assert.equal(feedback.spinning, false)
    assert.equal(exportsObject.generationStage(task), -1)
  }
})
