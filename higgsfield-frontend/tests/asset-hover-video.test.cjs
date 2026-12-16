const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { runInNewContext } = require('node:vm')
const ts = require('typescript')

const code = ts.transpileModule(
  readFileSync(join(__dirname, '../src/composables/useAssetHoverVideo.ts'), 'utf8'),
  { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } },
).outputText

function setup() {
  const timers = new Map()
  const exports = {}
  const noop = () => {}
  runInNewContext(code, {
    exports, AbortController,
    URL: { createObjectURL: () => 'blob:preview', revokeObjectURL: noop },
    require: id => ({
      vue: { ref: value => ({ value }), watch: noop, onBeforeUnmount: noop, onDeactivated: noop },
      '@/api/assets': { readMedia: async () => ({}) },
      '@/stores/auth': { useAuthStore: () => ({ token: 'test' }) },
    })[id],
    setTimeout(fn, delay) { timers.set(fn, delay); return fn },
    clearTimeout(fn) { timers.delete(fn) },
  })
  const hover = exports.useAssetHoverVideo(() => '1', () => true)
  const video = {
    paused: true, currentTime: 0, duration: 10, readyState: 4, seeking: false,
    play() { this.paused = false; return Promise.resolve() },
    pause() { this.paused = true },
  }
  const event = (timeStamp, clientX, clientY = 40) => ({
    timeStamp, clientX, clientY, pointerType: 'mouse',
    currentTarget: { getBoundingClientRect: () => ({ left: 0, width: 200 }) },
  })
  async function run(delay) {
    for (const [fn, ms] of timers) if (ms === delay) {
      timers.delete(fn)
      await fn()
    }
  }
  async function start() {
    hover.start(event(0, 130))
    hover.move(event(100, 150))
    await run(180)
    hover.player.value = video
    hover.seek()
  }
  return { hover, video, event, run, start }
}

test('移入从头播放，连续横移无需停顿，停止后从最新位置继续播放', async () => {
  const { hover, video, event, run, start } = setup()
  await start()
  hover.move(event(200, 160))
  assert.equal(video.currentTime, 0)
  assert.equal(video.paused, false)
  hover.move(event(260, 180))
  assert.equal(video.currentTime, 9)
  assert.equal(video.paused, true)
  video.seeking = true
  video.readyState = 1
  hover.move(event(280, 80))
  hover.move(event(300, 40))
  assert.equal(hover.progress.value, 0.2)
  video.seeking = false
  video.readyState = 4
  hover.seek()
  assert.equal(video.currentTime, 2)
  await run(160)
  assert.equal(video.paused, false)
})

test('轻微偏移和纵向移动不跳转，离开后不再续播', async () => {
  const { hover, video, event, run, start } = setup()
  await start()
  hover.move(event(600, 154))
  hover.move(event(650, 165, 95))
  assert.equal(video.currentTime, 0)
  assert.equal(video.paused, false)
  hover.move(event(700, 100, 95))
  assert.equal(video.currentTime, 5)
  hover.stop()
  await run(160)
  assert.equal(video.paused, true)
  assert.equal(hover.url.value, '')
  assert.equal(hover.progress.value, null)
})
