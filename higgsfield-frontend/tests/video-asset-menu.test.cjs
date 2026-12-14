const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { runInNewContext } = require('node:vm')
const vue = require('vue')
const ts = require('typescript')

test('从项目视频目录选择支持操作的模型，允许待预检模型并排除已阻断模型', async () => {
  const source = readFileSync(join(__dirname, '../src/composables/useVideoAssetMenu.ts'), 'utf8')
  const model = { kind: 'video', availability: { available: false, reasonCode: 'GENERATION_PREFLIGHT_REQUIRED' },
    referenceRules: { roles: { reference_audio: { maxCount: 1 }, reference_image: { maxCount: 2 }, reference_video: { maxCount: 2 }, last_frame: { maxCount: 1 } } },
    parametersSchema: { properties: { omni_reference_task_type: { enum: ['edit'] } } },
    videoReferenceMode: { adaptiveFrameRatio: true } }
  const pages = [[{ ...model, availability: { available: false, reasonCode: 'PROJECT_READ_ONLY' } }], [model]]
  const exports = {}
  const calls = []
  runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText, {
    exports, AbortController,
    require(id) {
      if (id === 'vue') return vue
      if (id.includes('stores/auth')) return { useAuthStore: () => ({ token: 'test' }) }
      if (id.includes('api/creation')) return { async getModelCatalog(query) {
        calls.push(query.kind)
        return { rows: pages[query.pageNum - 1], total: 2 }
      } }
      throw Error(id)
    },
  })
  const open = vue.ref(true)
  const menu = exports.useVideoAssetMenu(() => '34', () => open.value)
  await new Promise(resolve => setImmediate(resolve))
  assert.deepEqual(calls, ['video', 'video'])
  assert.equal(vue.toRaw(menu.modelFor('edit')), model)
  assert.equal(vue.toRaw(menu.modelFor()), model)
  assert.equal(menu.modelFor('extend'), undefined)
  for (const mediaType of ['image', 'video', 'audio'])
    assert.equal(vue.toRaw(menu.referenceFor({ mediaType })), model)
  assert.equal(menu.referenceFor({ mediaType: 'document' }), undefined)
  model.referenceRules.roles.reference_audio.maxCount = 0
  assert.equal(menu.referenceFor({ mediaType: 'audio' }), undefined)
  open.value = false
  await vue.nextTick()
  assert.equal(menu.modelFor(), undefined)
})
