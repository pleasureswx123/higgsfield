import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { createContext, SourceTextModule, SyntheticModule } from 'node:vm'
import { computed, reactive, ref } from 'vue'
import { webcrypto } from 'node:crypto'

test('模型登记保留连接ID、失败输入和幂等键，权限撤销后不可提交', async () => {
  const calls = [], hooks = {}, user = reactive({ permissions: ['model:write'] })
  const context = createContext({ crypto: webcrypto })
  const mocks = {
    vue: { computed, reactive, ref, onBeforeUnmount: fn => { hooks.unmount = fn } },
    'vue-router': { onBeforeRouteLeave: fn => { hooks.leave = fn } },
    '@/store/modules/user': { default: () => user },
    '@/api/studio/models': {
      renameModelProfile: async (...args) => calls.push({ args }),
      readModelCatalog: () => Promise.reject(new Error('目录读取失败')),
      createModelProfile: (...args) => new Promise((resolve, reject) => calls.push({ args, resolve, reject })),
    },
  }
  const module = new SourceTextModule(await readFile(new URL('../../src/composables/studio/useModelProfileEditor.js', import.meta.url), 'utf8'), { context })
  await module.link(name => new SyntheticModule(Object.keys(mocks[name]), function () {
    for (const [key, value] of Object.entries(mocks[name])) this.setExport(key, value)
  }, { context }))
  await module.evaluate()
  let saved = 0
  const state = module.namespace.useModelProfileEditor(() => { saved++ })
  const flush = () => new Promise(resolve => setImmediate(resolve))
  state.start('9007199254740993')
  state.formRef.value = { validate: async () => true }
  Object.assign(state.form, { code: 'image-model', displayName: ' 图片模型 ', kind: 'image' })
  const first = state.submit(); await state.submit(); await flush()
  assert.equal(calls.length, 1)
  assert.equal(hooks.leave(), false)
  assert.equal(calls[0].args[0].connectionId, '9007199254740993')
  assert.equal(calls[0].args[0].displayName, '图片模型')
  calls[0].reject(new Error('响应丢失')); await first
  assert.equal(state.form.code, 'image-model')
  const retry = state.submit(); await flush()
  assert.equal(calls[1].args[1], calls[0].args[1])
  calls[1].resolve({}); await retry
  assert.equal(saved, 1)
  state.start('2'); user.permissions = []
  await state.submit()
  assert.equal(calls.length, 2)
  user.permissions = ['model:write']
  state.start('2', { id: '51', code: 'mm-eva-sd-2-0', displayName: 'mm-eva-sd-2.0', kind: 'video' })
  state.form.displayName = '国际标准版'
  await state.submit()
  assert.equal(calls[2].args[0], '51')
  assert.deepEqual(Object.keys(calls[2].args[1]), ['displayName'])
  assert.equal(calls[2].args[1].displayName, '国际标准版')
  const live = module.namespace.useModelProfileEditor(() => {}, () => true)
  live.start('2')
  await flush()
  assert.equal(live.catalogError.value, '目录读取失败')
  assert.equal(live.catalog.value.length, 0)
  hooks.unmount()
})
