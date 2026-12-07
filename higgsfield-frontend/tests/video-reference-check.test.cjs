const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { runInNewContext } = require('node:vm')
const vue = require('vue')
const ts = require('typescript')

test('选择图片立即拦截，切换模型后丢弃旧结果，失败可重新检查', async () => {
  const source = readFileSync(join(__dirname, '../src/composables/useVideoReferenceCheck.ts'), 'utf8')
  const exports = {}, checks = [], auth = vue.reactive({ token: 'test' })
  runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText, {
    exports, AbortController, Error, clearTimeout, setTimeout: fn => setTimeout(fn, 0),
    require(id) {
      if (id === 'vue') return vue
      if (id.includes('stores/auth')) return { useAuthStore: () => auth }
      if (id.includes('api/generations')) return { checkVideoReferences: () => new Promise(resolve => checks.push(resolve)) }
      throw Error(id)
    },
  })
  const input = vue.ref({ modelVersionId: '1' })
  const state = exports.useVideoReferenceCheck(() => input.value)
  const tick = () => new Promise(resolve => setTimeout(resolve, 10))
  assert.ok(state.block.value)
  await tick()
  input.value = { modelVersionId: '2' }
  await tick()
  checks[0]({ data: { issues: [], adapted: [] } })
  await tick()
  assert.ok(state.checking.value)
  checks[1]({ data: { issues: ['分镜.png 无法解码'], adapted: [] } })
  await tick()
  assert.equal(state.block.value, '分镜.png 无法解码')
  state.retry()
  await tick()
  checks[2]({ data: { issues: [], adapted: ['分镜.png'] } })
  await tick()
  assert.equal(state.block.value, '')
  assert.match(state.notice.value, /自动适配的副本，原素材保留/)
  input.value = undefined
  assert.equal(state.notice.value, '')
})
