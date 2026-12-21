const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

function load(name) {
  const source = fs.readFileSync(path.join(__dirname, '../src/utils', name + '.ts'), 'utf8')
  const result = {}
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports: result, require: load })
  return result
}
const { generationRequestPreview } = load('generationRequestPreview')
test('切换 Eva 和 Nova 丢弃迟到响应，预览开关只控制地址展示，不重启核验', async () => {
  const vue = require('vue')
  const source = fs.readFileSync(path.join(__dirname, '../src/composables/usePreparedReferencePreview.ts'), 'utf8')
  const result = {}, calls = [], timers = []
  let now = Date.now()
  const modules = {
    vue,
    '@/stores/auth': { useAuthStore: () => ({ token: 'test' }) },
    '@/api/generations': { referenceStatus: (payload, signal, includeUrls) => new Promise((resolve, reject) => calls.push({ payload, signal, includeUrls, resolve, reject })) },
  }
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports: result, require: name => modules[name], AbortController,
    Date: class extends Date { static now() { return now } },
    setTimeout: fn => { timers.push(fn); return fn },
    clearTimeout: fn => { const index = timers.indexOf(fn); if (index >= 0) timers.splice(index, 1) } })
  const refs = [{ ordinal: 0, assetVersionId: '144' }, { ordinal: 1, assetVersionId: '194' }]
  const input = vue.ref({ modelVersionId: 'eva', references: refs })
  const show = vue.ref(false), download = vue.ref(true)
  let renewals = 0, preparing = false
  const scope = vue.effectScope()
  const state = scope.run(() => result.usePreparedReferencePreview(() => input.value, () => preparing, () => download.value, () => show.value, () => { renewals++ }))
  const first = timers.shift()()
  input.value = { modelVersionId: 'nova', references: refs }
  show.value = true
  show.value = false
  assert.equal(timers.length, 1)
  const second = timers.shift()()
  assert.equal(calls[1].includeUrls, true)
  assert.ok(calls[0].signal.aborted)
  const ready = refs.map(item => ({ ...item, state: 'ready', url: 'asset://asset-nova' }))
  const response = rows => ({ data: { required: true, rows } })
  calls[1].resolve(response(ready))
  await second
  calls[0].resolve(response([]))
  await first
  assert.equal(state.rows.value[0].url, undefined)
  for (let i = 0; i < 3; i++) {
    show.value = true
    assert.equal(state.rows.value[0].url, 'asset://asset-nova')
    show.value = false
    assert.equal(state.rows.value[0].url, undefined)
    assert.equal(state.label.value, '')
  }
  assert.equal(timers.length, 0)
  assert.equal(renewals, 0)
  assert.equal(calls.length, 2)
  assert.equal(state.status.value, '')
  show.value = true
  download.value = false
  assert.equal(state.rows.value.length, 0)
  assert.ok(state.status.value)
  const closed = timers.shift()()
  assert.equal(calls[2].includeUrls, false)
  calls[2].resolve(response([{ ...refs[0], state: 'failed', reason: '版权限制' }, ready[1]]))
  await closed
  assert.equal(state.label.value, '请更换参考素材')
  for (const open of [false, true, false, true]) {
    show.value = open
    assert.match(state.status.value, /版权限制/)
    assert.equal(state.rows.value[1].url, undefined)
    assert.equal(state.retryable.value, true)
    assert.equal(timers.length, 0)
    assert.equal(calls.length, 3)
    assert.equal(renewals, 0)
  }
  for (const rows of [[], ready.slice(1), [ready[1], ready[1]], [{ ...ready[0], state: 'unknown' }, ready[1]]]) {
    state.refresh()
    const check = timers.shift()()
    calls.at(-1).resolve(response(rows))
    await check
    assert.ok(state.status.value)
  }
  const material = { ...refs[0], referenceKey: 'video', elementRevisionId: '74' }
  const label = result.identifyReference('第 1 项参考素材，查询超时', [refs[1], material],
    new Map([['video', 'cha_GRAY_v1 (PERFORMANCE REFERENCE)']]), {})
  assert.equal(label, '第 1 项参考素材（@cha_GRAY_v1 (PERFORMANCE REFERENCE)），查询超时')
  const beforeManual = renewals
  state.refresh()
  preparing = true
  state.refresh()
  const pendingManual = timers.shift()()
  calls.at(-1).resolve(response(ready))
  await pendingManual
  assert.equal(renewals, beforeManual + 1)
  assert.equal(state.confirmed.value, false)
  assert.equal(state.label.value, '正在核验素材…')
  preparing = false
  const doneManual = timers.shift()()
  calls.at(-1).resolve(response(ready))
  await doneManual
  assert.equal(state.confirmed.value, true)
  const previousRenewals = renewals
  state.recheckStatus()
  const denied = timers.shift()()
  calls.at(-1).reject({ code: 403 })
  await denied
  assert.equal(timers.length, 0)
  state.recheckStatus()
  const unavailable = timers.shift()()
  calls.at(-1).reject({ code: 503 })
  await unavailable
  const expired = timers.shift()()
  calls.at(-1).resolve(response([{ ...refs[0], state: 'expired' }, ready[1]]))
  await expired
  assert.equal(state.retryable.value, true)
  assert.equal(timers.length, 0)
  assert.equal(renewals, previousRenewals)
  preparing = true
  state.refresh()
  state.refresh()
  assert.equal(state.label.value, '正在核验素材…')
  assert.equal(timers.length, 1)
  assert.equal(renewals, previousRenewals)
  preparing = false
  state.recheckStatus()
  for (let i = 0; i < 3; i++) {
    const checking = timers.shift()()
    calls.at(-1).resolve(response([ready[0], { ...refs[1], state: 'unknown', reason: '供应商素材状态查询超时' }]))
    await checking
    assert.equal(state.retryable.value, i === 2)
    assert.equal(state.confirmed.value, false)
  }
  assert.match(state.status.value, /第 2 项参考素材.*查询超时/)
  assert.equal(timers.length, 0)
  state.recheckStatus()
  const incomplete = timers.shift()()
  calls.at(-1).resolve(response([]))
  await incomplete
  const recovered = timers.shift()()
  calls.at(-1).resolve(response(ready))
  await recovered
  assert.equal(state.status.value, '')
  assert.equal(state.confirmed.value, true)
  assert.equal(renewals, previousRenewals)
  download.value = true
  const loaded = timers.shift()()
  calls.at(-1).resolve(response([{ ...ready[0], validUntil: new Date(now + 30 * 86400000).toISOString() }, ready[1]]))
  await loaded
  show.value = false
  show.value = true
  assert.equal(timers.length, 1)
  const beforeExpiry = renewals
  now += 2147483647
  timers.shift()()
  assert.equal(renewals, beforeExpiry)
  assert.equal(state.label.value, '')
  assert.equal(timers.length, 1)
  now += 30 * 86400000 - 2147483647
  timers.shift()()
  assert.equal(state.label.value, '更新地址中…')
  assert.equal(renewals, beforeExpiry + 1)
  assert.equal(state.rows.value.length, 0)
  input.value = undefined
  assert.equal(state.status.value, '')
  scope.stop()
})
test('视频、图片与音频按素材版本展示链接，保留提示词的媒体序号', () => {
  const refs = ['reference_video', 'reference_image', 'reference_audio'].map((mediaRole, ordinal) => ({
    mediaRole, ordinal, assetVersionId: String(100 + ordinal), referenceKey: 'ref' + ordinal,
  }))
  const result = generationRequestPreview({ kind: 'video', requestPreview: { model: 'mm-nova-sd-2.5', native: true } },
    { parameters: {}, prompt: { content: [{ content: [{ type: 'mention', referenceKey: 'ref0' }] }] } },
    refs, false, refs.map(ref => ({ ...ref, compiledOrdinal: ref.ordinal, state: 'ready',
      url: ref.ordinal === 0 ? 'asset://asset-registered' : 'https://provider.example/media/' + ref.assetVersionId })))
  assert.equal(result.content[0].text, '视频 1')
  for (const [i, part] of result.content.slice(1).entries()) {
    assert.equal(part[part.type].url, i === 0 ? 'asset://asset-registered' : 'https://provider.example/media/' + (100 + i))
  }
})
function preview(model, parameters, roles, sample = false, text = '转头') {
  const references = roles.map((mediaRole, ordinal) => ({ mediaRole, ordinal, assetVersionId: String(ordinal), referenceKey: 'ref' + ordinal }))
  return generationRequestPreview({ kind: model === 'mm-imagen2' ? 'image' : 'video', requestPreview: { model, native: true } },
    { parameters, prompt: { content: [{ content: [{ type: 'text', text }] }] } }, references, sample)
}
test('透明背景在文生图与图片编辑预览中保留，旧版不补传', () => {
  for (const roles of [[], ['reference_image']]) {
    for (const output_format of ['png', 'webp']) {
      const result = preview('mm-imagen2', { background: 'transparent', output_format }, roles)
      assert.equal(result.background, 'transparent')
      assert.equal(result.output_format, output_format)
      assert.equal(result.images?.length ?? 0, roles.length)
    }
    assert.equal(preview('mm-imagen2', {}, roles).background, undefined)
  }
})
for (const model of ['mm-eva-sd-2.5', 'mm-nova-sd-2.5']) {
  test(model + ' 混合参考按图片序号引导，纯首尾帧仍走原生用途', () => {
    const result = preview(model, { ratio: '16:9' }, ['reference_video', 'reference_image', 'last_frame', 'reference_audio', 'first_frame'])
    assert.equal(result.ratio, '16:9')
    assert.equal(result.content[0].text, '视频以图片 3作为开始画面，以图片 2作为结束画面。尽量保持对应画面的构图和主体外观一致。\n转头')
    assert.deepEqual(Array.from(result.content.slice(1), item => item.role), ['reference_video', 'reference_image', 'reference_image', 'reference_audio', 'reference_image'])
    const tail = preview(model, {}, ['last_frame'], false, '')
    assert.match(tail.content[0].text, /图片 1作为结束画面/)
    assert.equal(tail.content[1].role, 'reference_image')
    const native = preview(model, {}, ['first_frame', 'last_frame'], false, '')
    assert.equal(native.ratio, 'adaptive')
    assert.deepEqual(Array.from(native.content, item => item.role), ['first_frame', 'last_frame'])
  })
  test(model + ' 编辑与双向延长保留原片和额外图片、视频、音频', () => {
    const roles = ['reference_video', 'reference_image', 'reference_video', 'reference_audio']
    for (const [task, direction, prefix] of [['edit', undefined, '编辑'], ['extend', 'before', '向前延长'], ['extend', 'after', '向后延长']]) {
      const result = preview(model, { omni_reference_task_type: task, extend_direction: direction }, roles)
      assert.equal(result.omni_reference_task_type, task)
      assert.equal(result.content[0].text, prefix + '视频 1。转头')
      assert.deepEqual(Array.from(result.content.slice(1), item => item.role), roles)
    }
  })
  test(model + ' 延长方向与样片', () => {
    for (const [direction, prefix] of [['before', '向前'], ['after', '向后']]) {
      const result = preview(model, { omni_reference_task_type: 'extend', extend_direction: direction, bitrate_mode: 'high' }, ['reference_video'], true)
      assert.equal(result.bitrate_mode, undefined)
      assert.equal(result.omni_reference_task_type, 'extend')
      assert.equal(result.extend_direction, undefined)
      assert.equal(result.content[0].text, prefix + '延长视频 1。转头')
      assert.equal(result.content[1].role, 'reference_video')
      assert.equal(result.resolution, '480p')
      assert.equal(result.draft, true)
    }
  })
}
test('H3 首尾帧随图像画幅，声音和时长保留', () => {
  const result = preview('mm-h3', { ratio: '16:9', duration: 4, audio: false }, ['last_frame'])
  assert.equal(result.ratio, 'adaptive')
  assert.equal(result.generate_audio, false)
  assert.equal(result.duration, 4)
  assert.equal(result.content[1].role, 'last_frame')
})
test('图片编辑尺寸、素材版本链接和 PNG 压缩', () => {
  const result = preview('mm-imagen2', { aspect_ratio: '1:1', resolution: '2K', output_compression: 80 }, ['reference_image', 'reference_image'])
  assert.equal(result.size, '2048x2048')
  assert.equal(result.images.length, 2)
  assert.equal(result.images[0], '[待核对]')
  assert.equal(result.output_compression, undefined)
})
