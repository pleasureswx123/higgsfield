const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { runInNewContext } = require('node:vm')
const ts = require('typescript')
const exportsForTest = {}
const source = readFileSync(require('node:path').join(__dirname, '../src/utils/billing.ts'), 'utf8')
runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText, { exports: exportsForTest })

test('金额显示保留高精度，未知值不转换为零', () => {
  const format = exportsForTest.formatBillingDecimal
  assert.equal(format('9007199254740993.1234567890'), '9007199254740993.123456789')
  assert.equal(format('12.3930000000'), '12.393')
  assert.equal(format('100'), '100')
  assert.equal(format('0.0000000000'), '0')
  for (const value of [null, undefined, '', 'NaN', '1e3']) assert.equal(format(value), '待确认')
})

test('超额预算保留负号且不丢精度', () => {
  assert.equal(exportsForTest.formatBudgetDecimal('-0.0000000001'), '-0.0000000001')
  assert.equal(exportsForTest.formatBudgetDecimal('-9007199254740993.10'), '-9007199254740993.1')
  assert.equal(exportsForTest.formatBudgetDecimal('-0.000'), '0')
})

function describe(lines, options = {}) {
  return exportsForTest.describeTaskBilling({
    platform: { currency: 'USD' }, adjustment: '0', usage: { subjects: [] }, ...options,
    lines: lines.map((line, i) => ({ id: String(i), quantity: '0', amount: '0', unitQuantity: '1', ...line })),
  })
}

test('按秒和图片阶梯展示历史价格，零用量仅列一次', () => {
  const result = describe([
    { itemCode: 'output_seconds', quantity: '8.000', unitPrice: '0.13', amount: '1.04' },
    { itemCode: 'input_images', formulaTemplate: 'tiered', quantityFrom: '0', quantityTo: '5.000', unitPrice: '0' },
    { itemCode: 'input_images', formulaTemplate: 'tiered', quantityFrom: '5.000', quantityTo: null, unitPrice: '0.04' },
  ], { requestedSeconds: 4 })
  assert.equal(result.rules[1].rate, '免费')
  assert.match(result.rules[2].label, /第 6 张起/)
  assert.equal(result.details.length, 2)
  assert.equal(result.details[0].amount, '1.04')
  assert.match(result.durationNote, /4 秒.*8 秒/)
  assert.doesNotMatch(result.durationNote, /参考/)
})

test('视频输入输出时长作为说明，计费总量仍取自账单', () => {
  const result = describe([{ itemCode: 'output_seconds', quantity: '8', unitPrice: '0.13', amount: '1.04' }], {
    requestedSeconds: 4, usage: { subjects: [{ inputSeconds: '4', generatedSeconds: '4' }] },
  })
  assert.match(result.durationNote, /输入 4 秒，输出 4 秒.*8 秒计费/)
  assert.equal(result.details.length, 1)
  assert.equal(result.details[0].amount, '1.04')
})

test('拆分 Token 计价保留基数、金额精度和负调整', () => {
  const result = describe(['text_input', 'image_input', 'output'].map(itemCode => ({
    itemCode, unitQuantity: '1000000', quantity: '9007199254740993', unitPrice: '0.001', amount: '9007199.2547409930',
  })), { adjustment: '-0.01' })
  assert.match(result.formula, /文本输入 Token ÷ 1000000 × 单价.*图片输入 Token.*输出 Token.*费用调整/)
  assert.equal(result.details[0].amount, '9007199.254740993')
  assert.equal(result.adjustment, '-0.01')
})

test('免费和付费阶梯都已使用时保留两行，旧记录不猜测档位', () => {
  const result = describe([
    { itemCode: 'input_images', quantity: '5', unitPrice: '0' },
    { itemCode: 'input_images', quantity: '1', unitPrice: '0.04', amount: '0.04' },
  ])
  assert.equal(result.details.length, 2)
  assert.doesNotMatch(result.formula, /第 6 张/)
  assert.equal(describe([{ itemCode: 'output_seconds', quantity: '4', unitPrice: '1' }], { requestedSeconds: -1 }).durationNote, '')
})

test('Seedance 明确失败按模型规则不收费，保留真实金额和争议状态', () => {
  const task = { kind: 'video', billingVisibility: 'visible', model: { displayName: 'Seedance 2.5 · 国际版 Eva' },
    upstreamState: 'failed', outputs: [], archiveSummary: { total: 0, failed: 0 },
    billing: { platform: { amount: null, state: 'pending' }, lines: [], adjustment: '0.00' } }
  const policy = (changes = {}, rejected = false) => exportsForTest.seedanceBillingPolicy({ ...task, ...changes }, rejected)
  assert.equal(policy().expectedFree, true)
  assert.match(policy().rule, /仅对成功生成的视频计费/)
  const unknown = { upstreamState: 'unknown', orchestrationState: 'submission_unknown' }
  assert.equal(policy(unknown, true).expectedFree, true)
  assert.equal(policy(unknown).expectedFree, false)
  assert.match(policy(unknown).note, /暂时无法判断/)
  const archive = policy({ upstreamState: 'succeeded', archiveSummary: { total: 1, failed: 1 } })
  assert.equal(archive.expectedFree, false)
  assert.match(archive.note, /保存失败/)
  for (const change of [{ platform: { state: 'disputed', amount: null } }, { platform: { state: 'confirmed', amount: '1.2' } },
    { lines: [{ amount: '1.2' }] }, { adjustment: '1' }])
    assert.equal(policy({ billing: { ...task.billing, ...change } }).expectedFree, false)
  for (const changes of [{ kind: 'image' }, { billingVisibility: 'hidden' }, { billingVisibility: 'unavailable' },
    { model: { displayName: 'MiniMax H3' } }, { model: { displayName: 'Seedance 2.50' } }])
    assert.equal(policy(changes), undefined)
  assert.equal(task.billing.platform.amount, null)
})
