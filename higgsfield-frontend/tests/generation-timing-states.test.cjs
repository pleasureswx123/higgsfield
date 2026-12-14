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
  '@/utils/archiveProgress': compile(readFileSync(join(__dirname, '../src/utils/archiveProgress.ts'), 'utf8'), {}),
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

test('提示词拒绝在历史任务和新任务中给出一致建议，未知回执保留核查提示', async () => {
  const submissionIssue = { code: 'INPUT_TEXT_PROMPT_REQUIRED', title: '缺少文本提示词', message: '请补充提示词，若已填写，请联系管理员核对模型参数。' }
  for (const historical of [true, false]) {
    const task = { ...detail, submissionIssue, orchestrationState: historical ? 'submission_unknown' : 'finished',
      upstreamState: historical ? 'unknown' : 'failed',
      execution: { events: [event('accepted', '00'), event(historical ? 'submission_unknown' : 'finished', '02')],
        calls: [{ operation: 'video_submit', acceptance: historical ? 'unknown' : 'rejected', httpStatus: 400, finishedAt: time, exchanges: [] }] } }
    assert.equal(feedback.generationFeedback(task).label, submissionIssue.title)
    const html = await render(task)
    assert.match(html, /已拒绝[\s\S]*缺少文本提示词[\s\S]*补充提示词/)
    assert.doesNotMatch(html, /待核实|需关注/)
    if (historical) {
      const pending = await render({ ...task, submissionIssue: undefined })
      assert.match(pending, /待核实[\s\S]*请勿重复提交/)
      assert.doesNotMatch(pending, /已拒绝/)
    }
  }
})

test('隐私拒绝保留多张图片编号及具体建议', async () => {
  const submissionIssue = { title: '第 3 张参考图、第 4 张参考图未通过隐私审核', message: '供应商认为这两张图片可能包含真人。请更换图片。' }
  const task = { ...detail, submissionIssue, orchestrationState: 'submission_unknown', upstreamState: 'unknown',
    execution: { events: [event('accepted', '00'), event('submission_unknown', '02')], calls: [] } }
  assert.equal(feedback.generationFeedback(task).label, submissionIssue.title)
  assert.match(await render(task), /第 3 张参考图、第 4 张参考图未通过隐私审核[\s\S]*可能包含真人/)
})

test('查询确认视频编辑参数错误后，显示失败原因而非拒绝或待核实', async () => {
  const executionIssue = { code: 'VIDEO_EDIT_PARAMETER_CONSTRAINT', title: '视频编辑参数不符合要求',
    message: '模型识别到本次任务为视频编辑，输出比例和时长必须跟随原视频。\n\n请将画面比例调整为「自适应」，生成时长调整为「自动」，或切换到「编辑视频」模式后重新生成。' }
  const task = { ...detail, executionIssue, orchestrationState: 'finished', upstreamState: 'failed',
    execution: { ...detail.execution, events: [event('accepted', '00'), event('running', '01'), event('finished', '04')] } }
  assert.equal(feedback.generationFeedback(task).label, executionIssue.title)
  const html = await render(task)
  assert.match(html, /查询任务[\s\S]*生成失败[\s\S]*视频编辑参数不符合要求[\s\S]*必须跟随原视频。[\s\S]*「自适应」[\s\S]*「自动」[\s\S]*「编辑视频」/)
  assert.doesNotMatch(html, /需关注|尚无成功结果记录|已拒绝|生成任务执行结束/)
  assert.doesNotMatch(await render({ ...task, upstreamState: 'succeeded' }), /视频编辑参数不符合要求/)
})

const archive = compile(readFileSync(join(__dirname, '../src/utils/archiveProgress.ts'), 'utf8'), {})
test('保存视频显示最近速度和剩余时间，缺少总量时不猜进度', () => {
  const progress = { stage: 'downloading', bytes: 19040000, totalBytes: 28000000, bytesPerSecond: 1260000 }
  assert.equal(archive.archiveProgressText(progress), '正在下载成片 68%')
  assert.match(archive.archiveTransferText(progress), /19.04 MB .*28.00 MB .*1.26 MB\/s .*8 秒/)
  assert.doesNotMatch(archive.archiveTransferText({ ...progress, totalBytes: null }), /预计/)
  assert.doesNotMatch(archive.archiveTransferText({ ...progress, bytesPerSecond: 0 }), /预计/)
  assert.match(archive.archiveProgressText({ stage: 'verifying' }), /校验/)
})
test('历史视频不推算分项耗时，新记录显示并行耗时', () => {
  const old = { stage: 'complete', bytes: 27093415, elapsedSeconds: 514.088 }
  assert.equal(archive.archiveTimingText(old), '27.09 MB · 平均 52.7 KB/s')
  assert.match(archive.archiveTimingText({ ...old, networkSeconds: 500, writeSeconds: 1, verifySeconds: 0.35 }),
    /网络接收 500.00 秒.*存储写入 1.00 秒.*同时进行.*\n文件校验 0.35 秒/)
})
