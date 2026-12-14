const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { runInNewContext } = require('node:vm')
const ts = require('typescript'), vue = require('vue')
const { renderToString } = require('vue/server-renderer')
const { parse, compileScript } = require('vue/compiler-sfc')
function compile(source, imports) {
  const exports = {}
  runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText,
    { exports, require: name => imports[name] })
  return exports
}
function component(name, imports) {
  const filename = join(__dirname, '../src/components/projects/', name + '.vue')
  const { descriptor } = parse(readFileSync(filename, 'utf8'), { filename })
  return compile(compileScript(descriptor, { id: name, inlineTemplate: true }).content, { vue, ...imports })
}
const status = component('GenerationStepStatus', { '@tabler/icons-vue': require('@tabler/icons-vue') })
const feedback = compile(readFileSync(join(__dirname, '../src/utils/generationFeedback.ts'), 'utf8'), {})
const timing = component('GenerationTimingSummary', {
  './GenerationStepStatus.vue': status, '@/utils/generationFeedback': feedback, '@/utils/projects': {},
}).default
const time = '2026-12-07T01:00:00Z'
const event = (code, second) => ({ id: code, code, label: code, time: time.replace('00Z', second + 'Z') })
const detail = {
  kind: 'video', orchestrationState: 'running', upstreamState: 'running', createTime: time,
  outputs: [], archiveSummary: { pending: 0, failed: 0, ready: 0 },
  execution: {
    calls: [{ id: '1', operation: 'video_submit', acceptance: 'accepted', exchanges: [] }],
    pollSummary: { firstQueryAt: time.replace('00Z', '01Z'), count: 1 },
    events: [event('accepted', '00'), event('running', '02')],
  },
}
const render = detail => renderToString(vue.createSSRApp(timing, { detail, now: Date.parse(time) + 5000 }))

test('归档失败按各自输出判断是否已恢复', async () => {
  const outputs = ['archived', 'archive_failed'].map((archiveState, ordinal) => ({
    id: String(ordinal), kind: 'video', ordinal, archiveState,
  }))
  const events = outputs.flatMap(output => ['archiving', 'archive_failed'].map((archiveState, index) => ({
    ...event(archiveState, '0' + index), outputId: output.id, archiveState,
  })))
  const html = await render({ ...detail, outputs, execution: { ...detail.execution, events } })
  assert.match(html, /已恢复<\/span><strong>视频 1 · archive_failed/)
  assert.match(html, /需关注<\/span><strong>视频 2 · archive_failed/)
})

test('等待视频时标记查询进行中、显示待保存阶段，后续轮询不覆盖当前步骤', async () => {
  const html = await render(detail)
  assert.match(html, /aria-current="step"/)
  assert.match(html, /等待视频结果/)
  assert.match(html, /未开始[\s\S]*保存生成结果/)
  assert.match(html, /创建任务[\s\S]*已完成[\s\S]*查询任务[\s\S]*处理中/)
})
test('成功与异常结束后不再显示正在执行的阶段', async () => {
  for (const [state, upstream] of [['finished', 'succeeded'], ['blocked', 'failed']]) {
    const html = await render({ ...detail, orchestrationState: state, upstreamState: upstream,
      execution: { ...detail.execution, events: [...detail.execution.events, event(state, '03')] } })
    assert.doesNotMatch(html, /data-state="active"|aria-current="step"/)
    if (state === 'blocked') assert.match(html, /需关注/)
  }
})

test('网关超时后停在人工核查时间，释放名额不能显示为生成完成', async () => {
  const events = [
    event('accepted', '00'), event('submission_unknown', '02'),
    event('manual_review_required', '03'), event('unknown_capacity_released', '04'),
  ]
  const task = { ...detail, kind: 'image', orchestrationState: 'submission_unknown', upstreamState: 'unknown',
    requestState: 'gateway_timeout', executionStage: 'unknown_capacity_released', execution: { events, calls: [] } }
  const html = await render(task)
  assert.match(html, /暂停前耗时[\s\S]*3\.00 秒/)
  assert.match(html, /待核实<\/span><strong>供应商网关超时（HTTP 504）/)
  assert.match(html, /已暂停<\/span><strong>自动核查/)
  assert.match(html, /已完成<\/span><strong>释放平台并发名额/)
  assert.doesNotMatch(html, /需关注|已用时|aria-current="step"/)
  const later = await renderToString(vue.createSSRApp(timing, { detail: task, now: Date.parse(time) + 1e9 }))
  assert.equal(later, html)
})

test('人工恢复核查后继续计时，已确认结果不再提示待核实', async () => {
  const events = [event('accepted', '00'), event('submission_unknown', '01'),
    event('manual_review_required', '02'), event('manual_requery', '03')]
  const task = { ...detail, executionStage: 'manual_requery', execution: { events, calls: [] } }
  const html = await render(task)
  assert.match(html, /已用时/)
  assert.match(html, /已恢复<\/span><strong>自动核查/)
  assert.doesNotMatch(html, /暂停前耗时|请联系管理员/)
  events.push(event('finished', '04'))
  const done = await render({ ...task, orchestrationState: 'finished', upstreamState: 'succeeded' })
  assert.match(done, /已核实/)
  assert.doesNotMatch(done, /待核实|已暂停/)
})

test('历史视频明确拒绝时显示素材原因，暂停后固定为 43.69 秒', async () => {
  const events = [event('accepted', '00'), event('response_received', '12'), event('submission_unknown', '13'),
    event('manual_review_required', '43.692'), event('unknown_capacity_released', '43.710')]
  const task = { ...detail, orchestrationState: 'submission_unknown', upstreamState: 'unknown',
    requestState: 'input_image_privacy_rejected', executionStage: 'unknown_capacity_released',
    execution: { events, calls: [{ operation: 'video_submit', acceptance: 'unknown', httpStatus: 400, finishedAt: time, exchanges: [] }] } }
  const html = await renderToString(vue.createSSRApp(timing, { detail: task, now: Date.parse(time) + 337920000 }))
  assert.match(html, /暂停前耗时[\s\S]*43\.69 秒/)
  assert.match(html, /已拒绝[\s\S]*输入图片未通过隐私审核/)
  assert.doesNotMatch(html, /需关注|待核实|submission_unknown|请联系管理员/)
  assert.equal(feedback.generationFeedback(task).label, '输入图片未通过审核')
})
