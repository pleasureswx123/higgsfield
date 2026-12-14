const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

function load(name) {
  const source = fs.readFileSync(path.join(__dirname, '../src/utils', name + '.ts'), 'utf8')
  const result = {}
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports: result, require: load })
  return result
}
const { generationRequestPreview } = load('generationRequestPreview')
function preview(model, parameters, roles, sample = false, text = '转头') {
  const references = roles.map((mediaRole, ordinal) => ({ mediaRole, ordinal, assetVersionId: String(ordinal), referenceKey: 'ref' + ordinal }))
  return generationRequestPreview({ kind: model === 'mm-imagen2' ? 'image' : 'video', requestPreview: { model, native: true } },
    { parameters, prompt: { content: [{ content: [{ type: 'text', text }] }] } }, references, sample)
}
test('透明背景在文生图与图片编辑预览中保留，旧版不补传', () => {
  for (const roles of [[], ['reference_image']]) {
    for (const output_format of ['png', 'webp']) {
      const result = preview('mm-imagen2', { background: 'transparent', output_format }, roles)
      assert.equal(result.background, 'transparent')
      assert.equal(result.output_format, output_format)
      assert.equal(result.images?.length ?? 0, roles.length)
    }
    assert.equal(preview('mm-imagen2', {}, roles).background, undefined)
  }
})
for (const model of ['mm-eva-sd-2.5', 'mm-nova-sd-2.5']) {
  test(model + ' 延长方向与样片', () => {
    for (const [direction, prefix] of [['before', '向前'], ['after', '向后']]) {
      const result = preview(model, { omni_reference_task_type: 'extend', extend_direction: direction, bitrate_mode: 'high' }, ['reference_video'], true)
      assert.equal(result.bitrate_mode, undefined)
      assert.equal(result.omni_reference_task_type, 'extend')
      assert.equal(result.extend_direction, undefined)
      assert.equal(result.content[0].text, prefix + '延长视频 1。转头')
      assert.equal(result.content[1].role, 'reference_video')
      assert.equal(result.resolution, '480p')
      assert.equal(result.draft, true)
    }
  })
}
test('H3 首尾帧随图像画幅，声音和时长保留', () => {
  const result = preview('mm-h3', { ratio: '16:9', duration: 4, audio: false }, ['last_frame'])
  assert.equal(result.ratio, 'adaptive')
  assert.equal(result.generate_audio, false)
  assert.equal(result.duration, 4)
  assert.equal(result.content[1].role, 'last_frame')
})
test('图片编辑尺寸、脱敏引用和 PNG 压缩', () => {
  const result = preview('mm-imagen2', { aspect_ratio: '1:1', resolution: '2K', output_compression: 80 }, ['reference_image', 'reference_image'])
  assert.equal(result.size, '2048x2048')
  assert.equal(result.images.length, 2)
  assert.equal(result.images[0], '[图片 1地址已脱敏]')
  assert.equal(result.output_compression, undefined)
})
