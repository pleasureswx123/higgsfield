const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { runInNewContext } = require('node:vm')
const ts = require('typescript')
const vue = require('vue')

function setup() {
  let menu
  const exports = {}
  const code = readFileSync(join(__dirname, '../src/composables/useElementCommands.ts'), 'utf8')
  runInNewContext(ts.transpileModule(code, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, {
    exports, window: {},
    require: id => id === 'vue'
      ? { ...vue, provide: (_, value) => { menu = value } }
      : { useEventListener() {} },
  })
  const selected = vue.ref(['a', 'c'])
  const rows = ['a', 'b', 'c', 'd'].map(id => ({ id, allowedActions: ['element:remove', 'element:copy', 'element:edit'] }))
  const calls = []
  const scope = vue.effectScope()
  const dock = scope.run(() => exports.useElementCommands({
    pinned: id => id === 'a', rows: () => rows,
    togglePin: id => calls.push('固定-' + id),
    duplicate: row => calls.push('副本-' + row.id), enabled: () => true,
    permissions: () => ['element:create', 'element:remove', 'element:copy', 'element:edit'],
    selection: { selected, allSelected: vue.ref(false) },
    remove: row => calls.push(row.id),
    removeSelected: () => calls.push([...selected.value]),
    copy: items => calls.push(Array.from(items, item => item.id)),
  }))
  return { rows, selected, calls, menu, dock, scope }
}

test('单项固定、取消固定和副本操作只作用于当前目标，多选菜单隐藏单项命令', () => {
  const { menu, rows, calls, selected, scope } = setup()
  assert.equal(menu.items(rows[0]).some(item => /固定|副本/.test(item.label)), false)
  selected.value = []
  menu.items(rows[0]).find(item => item.label === '取消固定').run()
  menu.items(rows[1]).find(item => item.label === '固定').run()
  menu.items(rows[1]).find(item => item.label === '创建副本').run()
  assert.deepEqual(calls, ['固定-a', '固定-b', '副本-b'])
  rows[1].allowedActions = []
  assert.equal(menu.items(rows[1]).some(item => item.label === '创建副本'), false)
  scope.stop()
})

test('未选行的命令仅作用于当前目标，构建命令本身不修改选择', () => {
  const { rows, selected, calls, menu, scope } = setup()
  const commands = menu.items(rows[1])
  commands.find(item => item.danger).run()
  commands.find(item => item.label === '复制到').run()
  assert.deepEqual(calls, ['b', ['b']])
  assert.deepEqual([...selected.value], ['a', 'c'])
  scope.stop()
})

test('已选行与悬浮栏操作相同，范围选择覆盖中间项，权限不足时不显示批量删除', () => {
  const { rows, selected, calls, menu, dock, scope } = setup()
  menu.items(rows[0]).find(item => item.danger).run()
  dock.value.find(item => item.danger).run()
  assert.deepEqual(calls, [['a', 'c'], ['a', 'c']])
  selected.value = ['a']
  menu.range('d')
  assert.deepEqual([...selected.value], ['a', 'b', 'c', 'd'])
  rows[1].allowedActions = []
  assert.equal(menu.items(rows[0]).some(item => item.danger), false)
  scope.stop()
})

test('混选无删除权限的元素或权限未返回时隐藏删除命令', () => {
  const { rows, menu, scope } = setup()
  rows[2].allowedActions = []
  assert.equal(menu.items(rows[0]).some(item => item.danger), false)
  delete rows[1].allowedActions
  assert.equal(menu.items(rows[1]).some(item => item.danger), false)
  scope.stop()
})

test('制作人仅能编辑和移动本人元素，缺少对象授权或混选时禁用', () => {
  const { rows, menu, selected, scope } = setup()
  const editable = row => menu.items(row).some(item => item.label === '编辑元素')
  rows[2].allowedActions = []
  assert.equal(menu.items(rows[0]).some(item => item.label === '移动到'), false)
  selected.value = []
  assert.equal(editable(rows[0]), true)
  assert.equal(menu.items(rows[0]).some(item => item.label === '移动到'), false)
  assert.equal(editable(rows[2]), false)
  delete rows[1].allowedActions
  assert.equal(editable(rows[1]), false)
  assert.equal(menu.items(rows[1]).some(item => item.label === '复制到'), false)
  scope.stop()
})
