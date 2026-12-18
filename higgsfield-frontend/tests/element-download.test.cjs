const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs'),
  { join } = require('node:path'),
  { runInNewContext } = require('node:vm')
const ts = require('typescript'),
  vue = require('vue')
const tick = () => new Promise(setImmediate)
function utility(name) {
  const exports = {}
  runInNewContext(ts.transpileModule(readFileSync(join(__dirname, '../src/utils', name + '.ts'), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports, TextEncoder, require: id => id === './assetFormats' ? formats : require(id) })
  return exports
}
const formats = utility('assetFormats')
const archive = utility('elementArchive')
async function unpack(blob) {
  const { ZipReader, BlobReader, TextWriter } = require('@zip.js/zip.js')
  const reader = new ZipReader(new BlobReader(blob))
  try {
    const files = []
    for (const file of await reader.getEntries()) files.push([file.filename, await file.getData(new TextWriter(), { checkSignature: true, useWebWorkers: false })])
    return files
  } finally { await reader.close() }
}
async function send(h, index, type) {
  for (let i = 0; !h.calls[index] && i < 100; i++) await tick()
  assert.ok(h.calls[index], h.state.message.value || '未发起媒体读取')
  if (!type) h.calls[index].reject(new Error('无下载权限'))
  else h.calls[index].resolve(new Blob([String(index)], { type }))
}
function setup() {
  const exports = {},
    calls = [],
    reads = [],
    anchors = [],
    changed = [],
    hooks = {},
    timers = new Map(),
    blobs = [], revoked = []
  const auth = vue.reactive({ token: 'one', user: { permissions: ['asset:download'] } }),
    allowed = vue.ref(true)
  const rows = [
    { id: '9007199254740993', projectId: '99', currentRevisionId: '901', name: '主/角', alias: 'char_小雨_v1' },
    { id: '2', projectId: '99', currentRevisionId: '902', name: '场景', alias: 'scene_小屋' },
  ]
  let urlId = 0,
    timer = 0
  const details = {}
  for (const item of rows)
    details[item.id] = {
      element: { ...item },
      currentRevision: {
        id: item.currentRevisionId,
        media: [
          { assetVersionId: item.id === '2' ? '201' : '101', ordinal: 0 },
          { assetVersionId: item.id === '2' ? '202' : '102', ordinal: 1 },
        ],
      },
    }
  runInNewContext(
    ts.transpileModule(
      readFileSync(join(__dirname, '../src/composables/useElementDownload.ts'), 'utf8'),
      { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } },
    ).outputText,
    {
      exports,
      Error,
      AbortController,
      URL: {
        createObjectURL: blob => { blobs.push(blob); return `blob:${++urlId}` },
        revokeObjectURL: (url) => revoked.push(url),
      },
      setTimeout: (fn) => {
        timers.set(++timer, fn)
        return timer
      },
      clearTimeout: (id) => timers.delete(id),
      document: {
        createElement: () => ({
          click() {
            anchors.push({ href: this.href, name: this.download })
          },
        }),
      },
      require(id) {
        if (id === 'vue')
          return {
            ...vue,
            onActivated: (fn) => {
              hooks.activate = fn
            },
            onDeactivated: (fn) => {
              hooks.deactivate = fn
            },
            onBeforeUnmount: (fn) => {
              hooks.close = fn
            },
          }
        if (id === 'vue-router')
          return {
            onBeforeRouteLeave: (fn) => {
              hooks.leave = fn
            },
            onBeforeRouteUpdate: (fn) => {
              hooks.update = fn
            },
          }
        if (id.includes('stores/auth')) return { useAuthStore: () => auth }
        if (id.includes('assetFormats')) return formats
        if (id.includes('elementArchive')) return archive
        return {
          readElement: async (id, signal) => {
            reads.push({ id, signal })
            return { data: details[id] }
          },
          readMedia: (...args) =>
            new Promise((resolve, reject) => calls.push({ args, resolve, reject })),
        }
      },
    },
  )
  const scope = vue.effectScope(),
    state = scope.run(() =>
      exports.useElementDownload(
        () => allowed.value,
        (ids) => changed.push([...ids]),
      ),
    )
  return {
    state,
    rows,
    details,
    calls,
    reads,
    anchors,
    blobs,
    changed,
    hooks,
    auth,
    allowed,
    timers,
    revoked,
    close() {
      hooks.close()
      scope.stop()
    },
  }
}
test('单素材直接按元素 ID 和序号下载，保留版本授权', async () => {
  const h = setup()
  const rev = h.details[h.rows[0].id].currentRevision
  rev.media.length = 1
  rev.mediaType = 'video'
  const run = h.state.download([h.rows[0]])
  await tick()
  assert.equal(h.calls[0].args[5], rev.id)
  assert.equal(h.calls[0].args[1], true)
  assert.equal(h.hooks.leave(), false)
  h.calls[0].args[3](68)
  assert.equal(h.state.loadedBytes.value, 68)
  await send(h, 0, 'video/mp4')
  await run
  assert.equal(h.anchors[0].name, 'char_小雨_v1_01.mp4')
  assert.equal(await h.blobs[0].text(), '0')
  assert.deepEqual(h.changed, [[h.rows[0].id]])
  for (const release of h.timers.values()) release()
  assert.equal(h.revoked.length, 1)
  h.close()
})

test('多素材解包校验排序、中文原名、同名和 JPEG 扩展名', async () => {
  const h = setup()
  const rev = h.details[h.rows[0].id].currentRevision
  rev.media.reverse()
  rev.sourceAssets = { 101: { name: '小雨.jpeg' }, 102: { name: '小雨.jpeg' } }
  const run = h.state.download([h.rows[0], h.rows[0]])
  await send(h, 0, 'image/jpeg')
  await send(h, 1, 'image/jpeg')
  await run
  assert.equal(h.calls[0].args[0], '101')
  assert.equal(h.anchors.length, 1, h.state.message.value)
  assert.equal(h.anchors[0].name, 'char_小雨_v1.zip')
  assert.deepEqual(await unpack(h.blobs[0]), [['char_小雨_v1/01_小雨.jpeg','0'],['char_小雨_v1/02_小雨.jpeg','1']])
  h.close()
})

test('批量下载仅交付一个 ZIP，目录避重，来源不可见时不暴露内部编号', async () => {
  const h = setup()
  const [a, b] = h.rows.map(row => h.details[row.id])
  a.element.alias = '角色/A'
  b.element.alias = '角色:A'
  a.currentRevision.media.length = 1
  a.currentRevision.sourceAssets = { 101: { name: '../图.png' } }
  b.currentRevision.mediaType = 'audio'
  const run = h.state.download(h.rows)
  await send(h, 0, 'image/png')
  await send(h, 1, 'audio/wav')
  await send(h, 2, 'audio/wav')
  await run
  assert.equal(h.anchors.length, 1, h.state.message.value)
  assert.match(h.anchors[0].name, /^元素下载_\d{8}_\d{6}\.zip$/)
  assert.deepEqual(await unpack(h.blobs[0]), [
    ['角色_A/01_.._图.png','0'], ['角色_A_2/01_素材.wav','1'], ['角色_A_2/02_素材.wav','2'],
  ])
  assert.deepEqual(h.changed, [h.rows.map(row => row.id)])
  h.close()
})

test('任一媒体失败不交付残包，重试重新读取完整内容', async () => {
  const h = setup()
  const run = h.state.download([h.rows[0]])
  await send(h, 0, 'image/png')
  await send(h, 1)
  await run
  assert.equal(h.anchors.length, 0)
  assert.deepEqual(h.changed, [])
  assert.match(h.state.message.value, /无下载权限/)
  const retry = h.state.download([h.rows[0]])
  await send(h, 2, 'image/png')
  await send(h, 3, 'image/png')
  await retry
  assert.equal(h.anchors.length, 1)
  assert.equal((await unpack(h.blobs[0])).length, 2)
  h.close()
})

test('修订变化、无媒体或类型不匹配都不下载', async () => {
  const h = setup()
  h.details[h.rows[0].id].currentRevision.id = '999'
  await h.state.download(h.rows)
  assert.match(h.state.message.value, /元素已变化/)
  const rev = h.details['2'].currentRevision
  rev.mediaType = 'audio'
  const run = h.state.download([h.rows[1]])
  await send(h, 0, 'video/mp4')
  await run
  assert.match(h.state.message.value, /媒体类型不符/)
  rev.media = []
  await h.state.download([h.rows[1]])
  assert.match(h.state.message.value, /没有可下载素材/)
  assert.equal(h.anchors.length, 0)
  h.close()
})
test('停止、缓存停用、撤权和账号变化阻断迟到文件及后续下载', async () => {
  const h = setup()
  let run = h.state.download(h.rows)
  await tick()
  h.state.stop()
  assert.equal(h.calls[0].args[2].aborted, true)
  h.calls[0].resolve({ type: 'image/png' })
  await run
  assert.equal(h.calls.length, 1)
  assert.equal(h.anchors.length, 0)
  run = h.state.download(h.rows)
  await tick()
  h.hooks.deactivate()
  h.calls[1].resolve({ type: 'image/png' })
  await run
  await h.state.download(h.rows)
  assert.equal(h.calls.length, 2)
  h.hooks.activate()
  run = h.state.download(h.rows)
  await tick()
  h.allowed.value = false
  h.calls[2].resolve({ type: 'image/png' })
  await run
  assert.equal(h.anchors.length, 0)
  h.allowed.value = true
  run = h.state.download(h.rows)
  await tick()
  h.auth.token = 'two'
  h.calls[3].resolve({ type: 'image/png' })
  await run
  assert.equal(h.state.message.value, '')
  assert.deepEqual(h.changed, [])
  assert.equal(h.state.pending.value, false)
  h.close()
})
