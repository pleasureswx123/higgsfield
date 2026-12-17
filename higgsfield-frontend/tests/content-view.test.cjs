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


test('宽度连续变化时，完整行铺满，尾行可留白，同行等高且最多放大 15%', () => {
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
          if (!used) height = value / ratios[index]
          assert.ok(Math.abs(value / ratios[index] - height) < 0.001)
          assert.ok(height <= target * 1.15 + 0.001)
          used += (used ? 6 : 0) + value
          assert.ok(used <= width + 0.001)
          if (Math.abs(used - width) < 0.001) used = 0
        })
        if (used) assert.ok(Math.abs(height - target) < 0.001)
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


test('全部素材与 S0040 往返时三张竖图保持当前档位，单张素材也不拉伸', () => {
  const mixed = [16 / 9, 16 / 9, 1, 1, 1, 1, 1, 1, 1]
  for (let size = 1; size <= 8; size++) {
    const target = output.contentCardWidth(size) + 60
    const before = output.galleryCardWidths(mixed, 1270, target)
    for (const count of [1, 3]) {
      const widths = output.galleryCardWidths(Array(count).fill(0.75), 1270, target)
      assert.deepEqual(Array.from(widths), Array(count).fill(target * 0.75))
    }
    assert.deepEqual(output.galleryCardWidths(mixed, 1270, target), before)
  }
})

test('等高画廊在放大上限内铺满，超限后按原尺寸左对齐', () => {
  assert.deepEqual(Array.from(output.galleryCardWidths([1, 1], 558, 240)), [276, 276])
  assert.deepEqual(Array.from(output.galleryCardWidths([1, 1], 559, 240)), [240, 240])
})
