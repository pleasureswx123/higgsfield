const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { runInNewContext } = require('node:vm')
const ts = require('typescript')
const vue = require('vue')
const source = readFileSync(join(__dirname, '../src/composables/useAssetQuickActions.ts'), 'utf8')
const code = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText

function setup(clipboard, readMedia) {
  const allowed = vue.ref(true), messages = [], exports = {}
  const route = { path: '/projects/34', query: { draft: '177', folder: '74' } }
  const modules = {
    vue: { ...vue, onDeactivated() {}, onBeforeUnmount() {} },
    'vue-router': { useRouter: () => ({
      currentRoute: { value: route },
      resolve: ({ path, query }) => ({ href: query ? path + '?' + new URLSearchParams(query) : path }),
    }) },
    '@/api/assets': { readMedia },
    '@/stores/auth': { useAuthStore: () => ({ token: 'test' }) },
    '@/utils/studioMessage': { studioMessage: { success: m => messages.push(m), error: m => messages.push(m) } },
  }
  runInNewContext(code, {
    require: key => modules[key], exports, URL, AbortController, navigator: { clipboard },
    window: { location: { href: 'https://studio.example/projects/34?draft=177' } },
    ClipboardItem: class { constructor(data) { this.data = data } },
  })
  return { allowed, messages, actions: exports.useAssetQuickActions(() => route.path, () => allowed.value) }
}

test('文档链接保留项目阅读器，不携带个人草稿和目录', async () => {
  let result
  const { actions } = setup({ writeText: value => { result = value } })
  await actions.copyLink({ id: '71', mediaType: 'document' })
  assert.equal(result, 'https://studio.example/projects/34?tab=folders&asset=71')
})

test('媒体链接只含固定版本，不带项目参数和登录凭证', async () => {
  let result
  const { actions } = setup({ writeText: value => { result = value } })
  for (const mediaType of ['image', 'video', 'audio']) {
    await actions.copyLink({ id: '71', mediaType, currentVersionId: '9007199254740993' })
    assert.equal(result, 'https://studio.example/media/9007199254740993')
  }
})

test('浏览器不提供剪贴板时显示可手动复制的链接', async () => {
  const { actions } = setup()
  await actions.copyLink({ id: '71', mediaType: 'image', currentVersionId: '101' })
  assert.equal(actions.manualLink.value, 'https://studio.example/media/101')
})

test('复制使用当前版本原图，撤销权限时中止读取并清除忙碌状态', async () => {
  let signal, resolve, result
  const { actions, allowed, messages } = setup({
    write: async ([item]) => { result = await item.data['image/png'] },
  }, (version, download, current) => {
    assert.equal(version, '101')
    assert.equal(download, true)
    signal = current
    return new Promise(done => { resolve = done })
  })
  const asset = { currentVersionId: '101' }
  const first = actions.copyImage(asset)
  assert.equal(actions.copying.value, true)
  allowed.value = false
  assert.equal(signal.aborted, true)
  resolve(new Blob(['old'], { type: 'image/png' }))
  await first
  assert.equal(actions.copying.value, false)
  assert.equal(result, undefined)
  assert.deepEqual(messages, [])
  allowed.value = true
  const second = actions.copyImage(asset)
  const blob = new Blob(['new'], { type: 'image/png' })
  resolve(blob)
  await second
  assert.equal(result, blob)
  assert.equal(actions.copying.value, false)
})
