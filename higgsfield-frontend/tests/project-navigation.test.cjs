const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { runInNewContext } = require('node:vm')
const ts = require('typescript'), vue = require('vue')
const tick = () => new Promise(resolve => setImmediate(resolve))
class ApiError extends Error {
  constructor(code, errorCode) {
    super('加载异常')
    this.code = code
    this.errorCode = errorCode
  }
}
function setup(getProjects, getProject) {
  const exports = {}, hooks = {}, auth = vue.reactive({ token: 'one', user: { permissions: ['project:read'] } })
  const route = vue.reactive({ query: { hidden: 'true', pinned: 'true', collectionId: '9007199254740993', page: '2' } })
  let replaced
  if (getProject) Object.assign(route, { name: 'project-detail', params: { id: '7' }, query: { tab: 'generations' } })
  runInNewContext(ts.transpileModule(readFileSync(join(__dirname, '../src/composables/useProjects.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText, {
    exports, AbortController, Error, require(id) {
      if (id === '@/utils/listFeedback') return require('./list-feedback-helper.cjs')
      if (id === '@/api/client') return { ApiError }
      if (id === 'vue') return { ...vue, onActivated: fn => { hooks.activate = fn }, onDeactivated: fn => { hooks.deactivate = fn }, onBeforeUnmount: fn => { hooks.unmount = fn } }
      if (id === '@/stores/projectUpdates') return { useProjectUpdatesStore: () => vue.reactive({ revision: 0 }) }
      if (id === '@/stores/auth') return { useAuthStore: () => auth }
      if (id === 'vue-router') return { useRoute: () => route, useRouter: () => ({ replace: async value => { replaced = value } }) }
      return { getProjects, getProject }
    },
  })
  const scope = vue.effectScope(), state = scope.run(() => getProject ? exports.useProjectDetail() : exports.useProjects())
  return { state, hooks, auth, route, replaced: () => replaced, close: () => { hooks.unmount(); scope.stop() } }
}
test('无权访问或已删除的项目链接替换为首页，清除已缓存项目', async () => {
  for (const error of [new ApiError(500, 'RESOURCE_NOT_FOUND'), new ApiError(403), new ApiError(404)]) {
    const c = setup(null, async () => { throw error })
    c.state.project.value = { id: '7' }
    await c.hooks.activate()
    assert.equal(c.replaced(), '/home')
    assert.equal(c.state.project.value, null)
    assert.equal(c.state.error.value, '')
    c.close()
  }
})

test('会话过期和暂时加载失败不跳首页，重试成功保留生成记录页', async () => {
  for (const code of [0, 401, 500, 504]) {
    let first = true
    const c = setup(null, async id => {
      if (first) throw new ApiError(code)
      return { data: { id } }
    })
    await c.hooks.activate()
    assert.equal(c.state.error.value, '加载异常')
    first = false
    await c.state.load()
    assert.equal(c.state.project.value.id, '7')
    assert.equal(c.route.query.tab, 'generations')
    assert.equal(c.replaced(), undefined)
    c.close()
  }
})

test('离开项目后迟到的拒绝响应不会将当前页面带回首页', async () => {
  let reject
  const c = setup(null, () => new Promise((_, fail) => { reject = fail }))
  const pending = c.hooks.activate()
  c.hooks.deactivate()
  reject(new ApiError(403))
  await pending
  assert.equal(c.replaced(), undefined)
  c.close()
})
test('导航筛选恢复路由并忽略已停用的集合筛选，切换筛选重置页码', async () => {
  let query
  const c = setup(async value => { query = value; return { rows: [], total: 0 } })
  c.hooks.activate(); await tick()
  assert.equal(query.hidden, true); assert.equal(query.pinned, true)
  assert.equal(query.collectionId, undefined); assert.equal(query.pageNum, 2)
  c.state.hidden.value = false; c.state.pinned.value = false; c.state.applyFilters()
  assert.equal(c.replaced().query.page, '1'); assert.equal(c.replaced().query.hidden, undefined)
  assert.equal(c.replaced().query.collectionId, undefined)
  c.close()
})
test('退出与卸载使旧项目列表请求失效', async () => {
  let resolve, signal
  const c = setup((query, current) => { signal = current; return new Promise(done => { resolve = done }) })
  c.hooks.activate(); c.state.rows.value = [{ id: 'old' }]; c.state.total.value = 20
  c.auth.token = ''
  assert.equal(signal.aborted, true); assert.equal(c.state.rows.value.length, 0); assert.equal(c.state.total.value, 0)
  resolve({ rows: [{ id: 'late' }], total: 1 }); await tick()
  assert.equal(c.state.rows.value.length, 0)
  c.auth.token = 'two'; const latest = resolve; c.close()
  latest({ rows: [{ id: 'after-unmount' }], total: 1 }); await tick()
  assert.equal(c.state.rows.value.length, 0)
})

test('隐藏最后一项导致页码越界时保留筛选并回到最后有效页', async () => {
  const c = setup(async () => ({ rows: [], total: 20 }))
  c.hooks.activate(); await tick()
  assert.equal(c.replaced().query.page, '1')
  assert.equal(c.replaced().query.hidden, 'true')
  assert.equal(c.replaced().query.pinned, 'true')
  assert.equal(c.replaced().query.collectionId, undefined)
  assert.equal(c.state.total.value, 20)
  assert.equal(c.state.rows.value.length, 0)
  c.close()
})
