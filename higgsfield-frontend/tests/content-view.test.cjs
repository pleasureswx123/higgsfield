const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { runInNewContext } = require('node:vm')
const ts = require('typescript')
const output = {}
runInNewContext(ts.transpileModule(readFileSync(join(__dirname, '../src/utils/contentView.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText,
  { exports: output, Intl, Date, Map, Number, Math })

test('上海跨日分组保留当前页每条记录、字符串大整数和组内顺序', () => {
  const rows = [
    { id: '9007199254740993', createTime: '2026-10-27T16:00:00Z' },
    { id: '2', createTime: '2026-10-27T15:59:59Z' },
    { id: '3', createTime: '2026-10-27T17:00:00Z' },
    { id: '4', createTime: '无日期' },
  ]
  const groups = output.groupContentByDate(rows, true)
  assert.equal(groups.length, 3)
  assert.equal(groups[0].key, '2026-10-28'); assert.equal(groups[1].key, '2026-10-27')
  assert.equal(groups[0].rows[0], rows[0]); assert.equal(groups[0].rows[1], rows[2])
  assert.equal(groups[2].label, '日期未知')
  assert.equal(groups.reduce((sum, group) => sum + group.rows.length, 0), rows.length)
  assert.equal(output.groupContentByDate(rows, false)[0].rows, rows)
  assert.equal(output.groupContentByDate([], true).length, 0)
})
test('卡片尺寸有界递增且默认值保留原200像素基线', () => {
  assert.equal(output.contentCardWidth(), 200)
  assert.equal(output.contentCardWidth(NaN), 200)
  assert.equal(output.contentCardWidth(-99), output.contentCardWidth(1))
  assert.equal(output.contentCardWidth(99), output.contentCardWidth(8))
  for (let size = 2; size <= 8; size++) assert.ok(output.contentCardWidth(size) > output.contentCardWidth(size - 1))
})


test('宽度连续变化时，素材和回收站每一行都铺满，图片保持同行等高', () => {
  const wide = 16 / 9
  const groups = [
    [wide, wide, 1, wide, wide, wide, wide, wide, wide, 0.8, 2.35, 0.8, wide],
    [wide, wide, 4 / 3, wide, 1, 0.8, wide],
    [1.78, 1, 2.35, 1.5],
    [1.5],
  ]
  for (const ratios of groups) {
    for (let width = 320.25; width <= 1920; width += 2.5) {
      for (const target of [200, 240, 260, 340]) {
        const widths = output.galleryCardWidths(ratios, width, target)
        assert.equal(widths.length, ratios.length)
        let used = 0, height = 0
        widths.forEach((value, index) => {
          if (!used) height = (value - 2) / ratios[index]
          assert.ok(Math.abs((value - 2) / ratios[index] - height) < 0.001)
          used += (used ? 6 : 0) + value
          assert.ok(used <= width + 0.001)
          if (Math.abs(used - width) < 0.001) used = 0
        })
        assert.equal(used, 0)
      }
    }
  }
})

test('截图中的连续横屏素材自动分行，避免最后一行孤立放大', () => {
  const wide = 16 / 9
  const widths = output.galleryCardWidths(Array(6).fill(wide), 1116, 240)
  assert.deepEqual(Array.from(widths), Array(6).fill(368))
  assert.equal(output.galleryCardWidths([1], 0, 240).length, 0)
  assert.ok(output.galleryCardWidths([0, NaN, Infinity], 900, 240).every(Number.isFinite))
})
