const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { runInNewContext } = require('node:vm')
const ts = require('typescript')

test('悬浮消息按类型去重，关闭后可以再次提示', () => {
  const calls = [], exports = {}
  const source = readFileSync(join(__dirname, '../src/utils/studioMessage.ts'), 'utf8')
  runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText,
    { exports, require: () => ({ ElMessage: options => calls.push(options) }) })
  const { studioMessage } = exports
  studioMessage.success('已保存')
  studioMessage.error('断网')
  studioMessage.error('断网')
  assert.deepEqual(calls.map(item => [item.duration, item.showClose, item.offset]), [[2000, false, 24], [5000, true, 24]])
  calls[1].onClose()
  studioMessage.error('断网')
  assert.equal(calls.length, 3)
})
