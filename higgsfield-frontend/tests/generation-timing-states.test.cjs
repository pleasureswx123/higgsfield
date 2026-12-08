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
