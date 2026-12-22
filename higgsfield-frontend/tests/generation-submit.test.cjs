const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { runInNewContext } = require('node:vm')
const ts = require('typescript')
const vue = require('vue')

function harness(recovery, onReferenceRejected) {
  if (!recovery) {
    recovery = {}
    runInNewContext(ts.transpileModule(readFileSync(require('node:path').join(__dirname,
      '../src/utils/generationRecovery.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText,
      { exports: recovery, structuredClone })
  }
  const auth = vue.reactive({ token: 'one', user: { permissions: [] } })
  const exports = {},
    calls = [],
    hooks = {},
    input = vue.ref({ projectId: '1', kind: 'image', modelVersionId: '2', parameters: { n: 1 } })
  let keys = 0
  const source = readFileSync(
    require('node:path').join(__dirname, '../src/composables/useGenerationSubmit.ts'),
    'utf8',
  )
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText
  const pending = (type, ...args) =>
    new Promise((resolve, reject) => calls.push({ type, args, resolve, reject }))
  runInNewContext(compiled, {
    exports,
    Error,
    AbortController,
    Date,
    crypto: { randomUUID: () => String(++keys) },
    window: { addEventListener() {}, removeEventListener() {} },
    require: (name) =>
      name.includes('utils/generationRecovery') ? recovery : name.includes('stores/auth')
        ? { useAuthStore: () => auth }
        : name === 'vue'
          ? {
              ...vue,
              onBeforeUnmount: (fn) => {
                hooks.unmount = fn
              },
              onActivated: (fn) => {
                hooks.activate = fn
              },
              onDeactivated: (fn) => {
                hooks.deactivate = fn
              },
            }
          : name === 'vue-router'
            ? {
                onBeforeRouteLeave: (fn) => {
                  hooks.leave = fn
                },
                onBeforeRouteUpdate: (fn) => {
                  hooks.update = fn
                },
              }
            : {
                validateGeneration: (...args) => pending('validate', ...args),
                submitGeneration: (...args) => pending('submit', ...args),
              },
  })
  const scope = vue.effectScope()
  const state = scope.run(() => exports.useGenerationSubmit(() => input.value, undefined, onReferenceRejected))
  return {
    recovery,
    state,
    auth,
    input,
    calls,
    hooks,
    cleanup() {
      hooks.unmount()
      scope.stop()
    },
  }
}
const valid = () => ({
  valid: true,
  estimateVisibility: 'hidden',
  issues: [],
  estimateToken: 'quote',
  expiresAt: new Date(Date.now() + 60000).toISOString(),
})

test('估价仅在明确可见时展示，隐藏金额不影响合法预检提交', async () => {
  const h = harness()
  let checking = h.state.check()
  h.calls[0].resolve({ data: { ...valid(), estimate: { amount: '99.00', currency: 'CNY' } } })
  await checking
  assert.equal(h.state.visibleEstimate.value, undefined)
  const sending = h.state.submit()
  assert.equal(h.calls[1].type, 'submit')
  h.calls[1].resolve({ data: { id: '10' } })
  await sending
  checking = h.state.check()
  h.calls[2].resolve({ data: { ...valid(), estimateVisibility: 'visible', estimate: { amount: '0.00', currency: 'CNY' } } })
  await checking
  assert.equal(h.state.visibleEstimate.value.amount, '0.00')
  h.auth.user.permissions = ['changed']
  assert.equal(h.state.visibleEstimate.value, undefined)
  checking = h.state.check()
  h.calls[3].resolve({ data: { ...valid(), estimateVisibility: 'visible' } })
  await checking
  assert.equal(h.state.visibleEstimate.value, undefined)
  h.cleanup()
})

test('输入变化使旧预检失效，迟到结果不能重新开放生成', async () => {
  const h = harness()
  const check = h.state.check()
  h.input.value.parameters.n = 2
  assert.equal(h.calls[0].args[1].aborted, true)
  h.calls[0].resolve({ data: valid() })
  await check
  assert.equal(h.state.quote.value, undefined)
  await h.state.submit()
  assert.equal(h.calls.length, 1)
  h.cleanup()
})

test('不明提交保留原请求和键，阻止离开及重复点击，成功后可打开任务', async () => {
  const h = harness()
  const check = h.state.check()
  h.calls[0].resolve({ data: valid() })
  await check
  const first = h.state.submit()
  await h.state.submit()
  assert.equal(h.calls.length, 2)
  assert.equal(h.hooks.leave(), false)
  h.calls[1].reject(Object.assign(new Error('网络中断'), { code: 0 }))
  await first
  assert.equal(h.state.uncertain.value, true)
  await h.state.check()
  assert.equal(h.calls.length, 2)
  const retry = h.state.submit()
  assert.deepEqual(h.calls[2].args, h.calls[1].args)
  h.calls[2].resolve({ data: { id: '88' } })
  await retry
  assert.equal(h.state.acceptedId.value, '88')
  assert.equal(h.state.quote.value, undefined)
  assert.equal(h.hooks.leave(), true)
  await h.state.submit()
  assert.equal(h.calls.length, 3)
  h.cleanup()
})

test('无需估价凭据即可提交，明确业务拒绝后重新校验', async () => {
  const h = harness()
  const check = h.state.check()
  h.calls[0].resolve({ data: { valid: true, issues: [], normalizedParameters: {}, estimateVisibility: 'hidden' } })
  await check
  const submit = h.state.submit()
  assert.equal(h.calls[1].type, 'submit')
  assert.equal(h.calls[1].args[0].estimateToken, undefined)
  h.calls[1].reject(Object.assign(new Error('模型已停用'), { code: 601 }))
  await submit
  assert.equal(h.state.quote.value, undefined)
  assert.equal(h.state.uncertain.value, false)
  h.cleanup()
})

test('切换账号丢弃旧预检与迟到受理结果，不允许旧账号重试', async () => {
  const h = harness()
  let checking = h.state.check()
  h.auth.token = 'two'
  h.calls[0].resolve({ data: valid() })
  await checking
  assert.equal(h.state.quote.value, undefined)
  await h.state.submit()
  assert.equal(h.calls.length, 1)
  checking = h.state.check()
  h.calls[1].resolve({ data: valid() })
  await checking
  const sending = h.state.submit()
  h.auth.token = 'three'
  h.calls[2].resolve({ data: { id: 'old' } })
  await sending
  assert.equal(h.state.acceptedId.value, undefined)
  assert.equal(h.state.locked.value, false)
  await h.state.submit()
  assert.equal(h.calls.length, 3)
  h.cleanup()
})

test('缓存停用禁止新提交，408与处理中业务错误恢复后仍重试原目标原键', async () => {
  const h = harness()
  h.input.value.targetElementId = '9007199254740993'
  const checking = h.state.check()
  h.calls[0].resolve({ data: valid() })
  await checking
  let sending = h.state.submit()
  h.hooks.deactivate()
  h.calls[1].reject(Object.assign(new Error('超时'), { code: 408 }))
  await sending
  assert.equal(h.state.uncertain.value, true)
  assert.equal(h.hooks.update({ fullPath: '/p?tab=x' }, { fullPath: '/p?tab=y' }), false)
  await h.state.submit()
  assert.equal(h.calls.length, 2)
  h.input.value.targetElementId = '2'
  h.hooks.activate()
  sending = h.state.submit()
  assert.deepEqual(h.calls[2].args, h.calls[1].args)
  h.calls[2].reject(
    Object.assign(new Error('处理中'), { code: 601, errorCode: 'IDEMPOTENCY_IN_PROGRESS' }),
  )
  await sending
  assert.equal(h.state.uncertain.value, true)
  sending = h.state.submit()
  assert.deepEqual(h.calls[3].args, h.calls[1].args)
  h.calls[3].resolve({ data: { id: '88' } })
  await sending
  assert.equal(h.state.acceptedId.value, '88')
  h.cleanup()
})

test('权限变化和缓存停用使未提交估价失效，必须重新预检', async () => {
  const h = harness()
  let checking = h.state.check()
  h.calls[0].resolve({ data: valid() })
  await checking
  h.auth.user.permissions = ['changed']
  await h.state.submit()
  assert.equal(h.calls.length, 1)
  checking = h.state.check()
  h.hooks.deactivate()
  assert.equal(h.calls[1].args[1].aborted, true)
  h.calls[1].resolve({ data: valid() })
  await checking
  h.hooks.activate()
  await h.state.submit()
  assert.equal(h.calls.length, 2)
  assert.equal(h.state.quote.value, undefined)
  h.cleanup()
})

test('组件卸载后重新进入项目，保留原生成请求与键直到确认结果', async () => {
  const first = harness()
  const checking = first.state.check()
  first.calls[0].resolve({ data: valid() }); await checking
  const sending = first.state.submit()
  const original = first.calls[1].args
  first.cleanup()
  const reopened = harness(first.recovery)
  assert.equal(reopened.state.uncertain.value, true)
  reopened.input.value.parameters.n = 9
  await reopened.state.check()
  assert.equal(reopened.calls.length, 0)
  first.calls[1].reject(Object.assign(new Error('响应丢失'), { code: 0 })); await sending
  const retry = reopened.state.submit()
  assert.deepEqual(JSON.parse(JSON.stringify(reopened.calls[0].args)), JSON.parse(JSON.stringify(original)))
  reopened.calls[0].resolve({ data: { id: '9007199254740993' } }); await retry
  assert.equal(reopened.state.acceptedId.value, '9007199254740993')
  assert.equal(reopened.recovery.readGenerationRecovery('one', '1'), undefined)
  reopened.cleanup()
})

test('旧组件迟到成功清除同一请求，其他登录会话不能读取待确认数据', async () => {
  const first = harness()
  const checking = first.state.check()
  first.calls[0].resolve({ data: valid() }); await checking
  const sending = first.state.submit(); first.cleanup()
  first.calls[1].resolve({ data: { id: 'done' } }); await sending
  const reopened = harness(first.recovery)
  assert.equal(reopened.state.uncertain.value, false)
  reopened.recovery.saveGenerationRecovery('one', '1', { key: 'pending', data: { projectId: '1' } })
  assert.equal(reopened.recovery.readGenerationRecovery('two', '1'), undefined)
  assert.equal(reopened.recovery.readGenerationRecovery('one', '1'), undefined)
  reopened.cleanup()
})


test('相同图片任务未决时先停在预检，明确选择新建才提交', async () => {
  const h = harness()
  const run = h.state.generate()
  h.calls[0].resolve({ data: { ...valid(), unresolvedJobId: '30' } })
  await run
  assert.equal(h.calls.length, 1)
  assert.equal(h.state.quote.value.unresolvedJobId, '30')
  await h.state.submit()
  await h.state.submit('29')
  assert.equal(h.calls.length, 1)
  const sending = h.state.submit('30')
  assert.equal(h.calls[1].args[0].confirmedUnknownJobId, '30')
  assert.equal(h.calls[1].type, 'submit')
  h.calls[1].resolve({ data: { id: '31' } })
  await sending
  h.cleanup()
})

test('点击生成自动检查并提交，重复点击不会新增请求', async () => {
  const h = harness()
  const running = h.state.generate()
  await h.state.generate()
  assert.equal(h.calls.length, 1)
  h.calls[0].resolve({ data: valid() })
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(h.calls.length, 2)
  assert.equal(h.calls[1].type, 'submit')
  h.calls[1].resolve({ data: { id: '100' } })
  await running
  assert.equal(h.state.acceptedId.value, '100')
  assert.equal(h.state.sameAsAccepted.value, true)
  h.input.value = { ...h.input.value, draftId: '12', draftRevision: '2' }
  assert.equal(h.state.sameAsAccepted.value, true)
  h.input.value = { ...h.input.value, parameters: { n: 2 } }
  assert.equal(h.state.sameAsAccepted.value, false)
  assert.equal(h.state.generating.value, false)
  h.cleanup()
})

test('自动检查未通过不会提交任务', async () => {
  const h = harness()
  const running = h.state.generate()
  h.calls[0].resolve({ data: { valid: false, issues: [{ message: '预算不足' }] } })
  await running
  assert.equal(h.calls.length, 1)
  assert.equal(h.state.quote.value.valid, false)
  h.cleanup()
})

test('自动检查期间输入变化不会提交旧请求', async () => {
  const h = harness()
  const running = h.state.generate()
  h.input.value.parameters.n = 2
  h.calls[0].resolve({ data: valid() })
  await running
  assert.equal(h.calls.length, 1)
  assert.equal(h.state.generating.value, false)
  h.cleanup()
})

test('样片成片报价绑定原版本，切换清晰度及素材后重算，旧目录迟到不能覆盖', async () => {
  const pending = []
  function load(path, imports) {
    const source = readFileSync(require('node:path').join(__dirname, '../src/' + path + '.ts'), 'utf8')
    const exports = {}
    runInNewContext(ts.transpileModule(source, {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText, { exports, require: name => imports[name], AbortController })
    return exports
  }
  const { useSampleEstimate } = load('composables/useSampleEstimate', {
    vue,
    '@/api/creation': { getModelCatalog: () => new Promise(resolve => pending.push(resolve)) },
    '@/utils/seedanceEstimate': load('utils/seedanceEstimate', { './seedanceVideoSize': load('utils/seedanceVideoSize') }),
  })
  const rate = (resolution, has_video_input, unitPrice) => ({
    dimensions: { resolution, has_video_input }, platformRate: { unitPrice, unitQuantity: 1000000, currency: 'USD' },
  })
  const sample = vue.reactive({ id: '37', projectId: '34', model: { versionId: '5' },
    sampleEstimate: { ratio: '16:9', duration: 5, references: [] } })
  const resolution = vue.ref('1080p')
  const enabled = vue.ref(true)
  const scope = vue.effectScope()
  try {
    const { quote } = scope.run(() => useSampleEstimate(() => sample, () => resolution.value, () => enabled.value))
    const nova = { versionId: '5', supportsVideoSample: true, availableVariants: [
      rate('1080p', false, 11.51), rate('4k', false, 4.64), rate('4k', true, 2.85),
    ] }
    pending.shift()({ rows: [{ ...nova, versionId: '6', availableVariants: [] }, nova], total: 2 })
    await new Promise(resolve => setImmediate(resolve))
    assert.equal(quote.value.label, '预计 US$2.82')
    resolution.value = '4k'
    assert.equal(quote.value.label, '预计 US$4.55')
    sample.sampleEstimate.references.push({ role: 'reference_video' })
    assert.match(quote.value.label, /时长未知/)
    sample.sampleEstimate.references[0].seconds = '5'
    assert.equal(quote.value.label, '预计 US$5.54')
    assert.match(quote.value.steps.join(' '), /1,944,000.*5\.54 USD/)
    sample.model.versionId = '6'
    await vue.nextTick()
    sample.model.versionId = '7'
    await vue.nextTick()
    pending.pop()({ rows: [], total: 0 })
    pending.pop()({ rows: [{ ...nova, versionId: '7' }], total: 1 })
    await new Promise(resolve => setImmediate(resolve))
    assert.match(quote.value.label, /暂无报价/)
    enabled.value = false
    await vue.nextTick()
    assert.equal(quote.value.label, '')
    assert.equal(pending.length, 0)
  } finally { scope.stop() }
})

test('样片按清晰度和格式独立提交、查看和重试，兼容未标明格式的旧 MP4', async () => {
  const source = readFileSync(require('node:path').join(__dirname, '../src/composables/useSampleFinal.ts'), 'utf8')
  const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
  const exported = {}, requests = [], opened = []
  const api = {
    async submitGeneration(payload, key) {
      requests.push({ payload, key })
      return { data: { id: String(requests.length) } }
    },
  }
  runInNewContext(compiled, { exports: exported, require: name => name === 'vue' ? vue : api })
  const sample = vue.reactive({ id: '123', projectId: '34', model: { versionId: '9' }, sampleFinals: [] })
  const controls = exported.useSampleFinal(() => sample, id => opened.push(id))
  assert.equal(controls.outputFormat.value, 'mp4')
  for (const [quality, format] of [['1080p', 'mp4'], ['4k', 'mp4'], ['1080p', 'mov'], ['4k', 'mov']]) {
    controls.resolution.value = quality
    controls.outputFormat.value = format
    assert.equal(controls.previous.value, undefined)
    const before = requests.length
    await controls.submit()
    assert.equal(requests.length, before + 1)
    const { payload, key } = requests.at(-1)
    assert.equal(payload.videoStage, 'final')
    assert.equal(payload.sourceJobId, sample.id)
    assert.equal(payload.modelVersionId, sample.model.versionId)
    assert.deepEqual({ ...payload.parameters }, { resolution: quality, output_format: format })
    assert.equal(payload.references.length, 0)
    assert.equal(payload.prompt.content.length, 0)
    assert.ok(key.includes(quality))
    sample.sampleFinals.push({ id: opened.at(-1), resolution: quality, outputFormat: format === 'mov' ? format : undefined, failed: false })
    await controls.submit()
    assert.equal(requests.length, before + 1)
    assert.equal(opened.at(-1), sample.sampleFinals.at(-1).id)
  }
  const final = sample.sampleFinals.at(-1)
  assert.equal(new Set(requests.map(item => item.key)).size, 4)
  final.inProgress = false
  const before = requests.length
  await controls.submit()
  assert.equal(requests.length, before)
  assert.equal(opened.at(-1), final.id)
  final.failed = true
  await controls.submit()
  assert.equal(requests.length, before + 1)
  assert.equal(requests.at(-1).key, `sample-final-123-4k-mov-${final.id}`)
  controls.outputFormat.value = 'mp4'
  await controls.submit()
  assert.equal(requests.length, before + 1)
  assert.equal(opened.at(-1), '2')
})

test('提交时素材失效只触发素材复核，不重放生成请求', async () => {
  for (const errorCode of ['REFERENCE_NOT_READY', 'REFERENCE_CHECK_FAILED', 'REFERENCE_ROUTE_CHANGED']) {
    let refreshed = 0
    const h = harness(undefined, () => refreshed++)
    const check = h.state.check()
    h.calls[0].resolve({ data: valid() })
    await check
    const submit = h.state.submit()
    h.calls[1].reject(Object.assign(new Error('请重新检查素材'), { code: 601, errorCode }))
    await submit
    assert.equal(refreshed, 1)
    assert.equal(h.state.referenceError.value, '请重新检查素材')
    assert.equal(h.state.error.value, '')
    assert.equal(h.state.uncertain.value, false)
    assert.equal(h.state.quote.value, undefined)
    assert.deepEqual(h.calls.map(call => call.type), ['validate', 'submit'])
    h.cleanup()
  }
})
