const { test } = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { runInNewContext } = require('node:vm')
const { webcrypto } = require('node:crypto')
const ts = require('typescript')
const vue = require('vue')

test('时长提示识别带风格的成片描述，忽略局部镜头与时间点', () => {
  const source = readFileSync(require('node:path').join(__dirname, '../src/utils/requestedVideoSeconds.ts'), 'utf8')
  const helpers = {}
  runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports: helpers })
  assert.equal(helpers.requestedVideoSeconds('创作一段30秒的写实真人短片：在第27秒落座。'), 30)
  assert.equal(helpers.requestedVideoSeconds('拍摄一段5秒的镜头，然后制作写实真人短片。'), undefined)
})

function harness(api = {}, confirm = () => true, autoSave = false) {
  const folder = vue.ref(null)
  const auth = vue.reactive({ token: 'one', user: { permissions: [] } })
  const exported = {},
    calls = [],
    hooks = {}
  const source = readFileSync(
    require('node:path').join(__dirname, '../src/composables/useCreationDraft.ts'),
    'utf8',
  )
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const mocks = {
    '@/stores/auth': { useAuthStore: () => auth },
    '@/utils/promptDocument': promptHelpers(),
    '@/utils/modelTransition': transitionHelpers(),
    vue: {
      ...vue,
      onBeforeUnmount: (fn) => {
        hooks.unmount = fn
      },
      onActivated: (fn) => {
        hooks.activate = fn
      },
      onDeactivated: (fn) => {
        hooks.deactivate = fn
      },
    },
    'vue-router': {
      onBeforeRouteUpdate: (fn) => {
        hooks.update = fn
      },
      onBeforeRouteLeave: (fn) => {
        hooks.leave = fn
      },
    },
    '@/api/creation': {
      getModelCatalog: async () => ({ rows: [], total: 0 }),
      getCreationDrafts: async () => ({ rows: [], total: 0 }),
      saveCreationDraft: async (...args) => {
        calls.push(args)
        return {
          data: {
            id: '1',
            revision: String(calls.length),
            projectId: '9',
            kind: args[2],
            body: args[3],
          },
        }
      },
      ...api,
    },
  }
  runInNewContext(compiled, {
    exports: exported,
    require: (name) => mocks[name],
    crypto: webcrypto,
    AbortController,
    setTimeout, clearTimeout,
    window: { confirm, addEventListener() {}, removeEventListener() {} },
  })
  const state = exported.useCreationDraft('9', () => folder.value, { autoSave })
  vue.watch(state.replaceConfirmationOpen, open => {
    if (open) state.confirmReplacement(confirm())
  }, { flush: 'sync' })
  state.formRef.value = { validate: async () => true }
  return { state, auth, calls, hooks, folder }
}

test('同一用户自动登录换发令牌时保留未保存的创作提示词', () => {
  const { state, auth, hooks } = harness()
  auth.user.user = { userId: '9' }
  state.prompt.value = '保留这个镜头的自然光'
  auth.token = 'renewed'
  assert.equal(state.prompt.value, '保留这个镜头的自然光')
  hooks.unmount()
})

const validImage = { mimeType: 'image/png', byteSize: '1024', width: 1280, height: 720 }
const validVideo = { ...validImage, mimeType: 'video/mp4', videoCodec: 'h264', frameRate: 24, audioCodecs: [], seconds: 2 }

test('标准版草稿可混合添加30张图和10段视频，任一类型超限即提示', () => {
  const { appendCandidate } = referenceHelpers()
  const model = { videoReferenceMode: { adaptiveFrameRatio: true, maxReferenceImages: 30 },
    referenceRules: { maxTotal: 50, roles: {
      reference_image: { maxCount: 30, mediaTypes: ['image'] },
      reference_video: { maxCount: 10, mediaTypes: ['video'] },
    } } }
  let draft = []
  const add = (role, id) => appendCandidate(draft, { kind: 'asset', assetVersionIds: [String(id)],
    allowedMediaRoles: [role], files: { [id]: role === 'reference_video' ? validVideo : validImage } }, role, model)
  for (let id = 1; id <= 30; id++) draft = add('reference_image', id)
  for (let id = 31; id <= 40; id++) draft = add('reference_video', id)
  assert.equal(draft.length, 40)
  assert.throws(() => add('reference_image', 41), /最多 30 张/)
  assert.throws(() => add('reference_video', 41), /已选参考视频 10 段，加入后将有 11 段，最多 10 段.*移除 1 段参考视频/)
})

test('普通参考图与人物图共享模型目录下发的张数上限', () => {
  const { appendCandidate } = referenceHelpers()
  const model = { videoReferenceMode: { maxReferenceImages: 2, adaptiveFrameRatio: true },
    referenceRules: { maxTotal: 8, roles: { reference_person: { maxCount: 2, mediaTypes: ['image'] } } } }
  const current = [{ referenceKey: '1', assetVersionId: '1', mediaRole: 'reference_image' }]
  const person = { kind: 'asset', files: { 2: validImage, 3: validImage }, assetVersionIds: ['2'], allowedMediaRoles: ['reference_person'] }
  const accepted = appendCandidate(current, person, 'reference_person', model)
  assert.equal(accepted.length, 2)
  assert.throws(() => appendCandidate(accepted, { ...person, assetVersionIds: ['3'] }, 'reference_person', model), /最多 2 张/)
})

test('先选首帧再加可选尾帧；同图可用于两帧，替换首帧时顺序稳定', () => {
  const { appendCandidate } = referenceHelpers()
  const rule = { mediaTypes: ['image'], maxCount: 1 }
  const model = { videoReferenceMode: { adaptiveFrameRatio: true }, referenceRules: { maxTotal: 2, roles: { first_frame: rule, last_frame: rule } } }
  const pic = { kind: 'asset', files: { 11: validImage, 12: validImage }, assetVersionIds: ['11'], allowedMediaRoles: ['first_frame', 'last_frame'] }
  assert.throws(() => appendCandidate([], pic, 'last_frame', model), /先选择首帧/)
  const first = appendCandidate([], pic, 'first_frame', model)
  const both = appendCandidate(first, pic, 'last_frame', model)
  assert.equal(both.map(item => item.mediaRole).join(','), 'first_frame,last_frame')
  const { selectCandidate } = referenceHelpers()
  const newPic = { ...pic, assetVersionIds: ['12'] }
  assert.throws(() => selectCandidate(both, newPic, 'first_frame', model, [first[0].referenceKey]), /移除对应提及/)
  const replacement = selectCandidate(both, newPic, 'first_frame', model)
  assert.equal(replacement.map(item => item.assetVersionId).join(','), '12,11')
})

test('首尾帧自动跟随首帧画幅，移除后恢复原比例', async () => {
  const { state } = harness()
  await new Promise(setImmediate)
  state.selected.value = { videoReferenceMode: { adaptiveFrameRatio: true } }
  state.parameters.value = { ratio: '16:9' }
  state.references.value = [{ mediaRole: 'first_frame' }]
  assert.equal(state.body.value.parameters.ratio, 'adaptive')
  state.references.value = [{ mediaRole: 'first_frame' }, { mediaRole: 'last_frame' }]
  assert.equal(state.body.value.parameters.ratio, 'adaptive')
  state.references.value = [{ mediaRole: 'first_frame' }, { mediaRole: 'reference_video' }]
  assert.equal(state.body.value.parameters.ratio, '16:9')
  state.references.value = [{ mediaRole: 'last_frame' }]
  assert.equal(state.body.value.parameters.ratio, '16:9')
  state.references.value = [{ mediaRole: 'reference_image' }]
  assert.equal(state.body.value.parameters.ratio, '16:9')
})

test('完成后清空输入并保留参数及历史草稿，保存中不清理', async () => {
  const { state, hooks } = harness()
  await new Promise(setImmediate)
  state.prompt.value = '木工工作室'
  state.parameters.value = { quality: 'high' }
  state.folderId.value = '9'
  state.references.value = [{ referenceKey: '1', assetVersionId: '19', mediaRole: 'reference_image', ordinal: 0 }]
  const old = { id: '7', body: { prompt: '历史正文' } }
  state.draft.value = old
  state.saving.value = true
  assert.equal(state.clearCompletedInput(), false)
  assert.equal(state.prompt.value, '木工工作室')
  state.saving.value = false
  assert.equal(state.clearCompletedInput(), true)
  assert.equal(state.prompt.value, '')
  assert.equal(state.references.value.length, 0)
  assert.equal(state.parameters.value.quality, 'high')
  assert.equal(state.body.value.folderId, '9')
  assert.equal(state.draft.value, null)
  assert.equal(old.body.prompt, '历史正文')
  assert.equal(state.dirty.value, false)
  hooks.unmount()
})

test('载入参数取消替换时保留已自动保存的输入和引用', async () => {
  let reads = 0, confirms = 0
  const { state, hooks } = harness({ getCreationDraft: async () => { reads++; throw new Error('不应读取') } }, () => { confirms++; return false })
  await new Promise(setImmediate)
  state.prompt.value = '需要保留的输入'
  state.references.value = [{ referenceKey: '1', assetVersionId: '19', mediaRole: 'reference_image', ordinal: 0 }]
  await state.save()
  await state.openDraft('88')
  assert.equal(confirms, 1)
  assert.equal(reads, 0)
  assert.equal(state.prompt.value, '需要保留的输入')
  assert.equal(state.references.value[0].assetVersionId, '19')
  hooks.unmount()
})

test('创作参数按类型分页，切换清空旧列表并拒绝迟到响应', async () => {
  const requests = []
  const { state, hooks } = harness({ getCreationDrafts: params => new Promise(resolve => requests.push({ params, resolve })) })
  assert.equal(requests[0].params.kind, 'image')
  state.draftPage.value = 3
  state.changeKind('video')
  const video = requests.at(-1)
  assert.equal(video.params.kind, 'video')
  assert.equal(video.params.pageNum, 1)
  assert.equal(state.drafts.value.length, 0)
  video.resolve({ rows: [{ id: 'v', kind: 'video' }], total: 1 })
  await new Promise(setImmediate)
  requests[0].resolve({ rows: [{ id: 'i', kind: 'image' }], total: 30 })
  await new Promise(setImmediate)
  assert.equal(state.drafts.value[0].id, 'v')
  assert.equal(state.draftTotal.value, 1)
  state.changeKind('image')
  assert.equal(state.drafts.value.length, 0)
  assert.equal(requests.at(-1).params.kind, 'image')
  hooks.unmount()
})

test('Seedance 旧草稿去掉历史码率后自动更新原修订，再次打开不重复保存', async (t) => {
  const parameters = { ratio: '16:9', duration: 5, resolution: '720p', generate_audio: true }
  const references = ['video', 'audio', 'image'].map((type, ordinal) => ({
    referenceKey: String(ordinal + 1), assetVersionId: ['98', '97', '99'][ordinal],
    mediaRole: 'reference_' + type, ordinal,
  }))
  const prompt = { schemaVersion: 1, type: 'doc', content: [{ type: 'paragraph', content: [
    { type: 'text', text: '五声鼓点，鼓槌起落。' }, { type: 'mention', referenceKey: '3' },
  ] }] }
  let record = {
    id: '207', projectId: '9', kind: 'video', revision: '1', references,
    body: { modelVersionId: '6', folderId: '74', sourceJobId: '42', prompt,
      parameters: { ...parameters, bitrate_mode: 'standard' } },
  }
  let writes = 0
  const { state, hooks } = harness({
    getModelCatalog: async () => ({ rows: [{ kind: 'video', versionId: '6',
      menuMeta: { aliases: ['mm-eva-sd-2.5'] }, referenceRules: { roles: {} },
      parametersSchema: { properties: {} } }], total: 1 }),
    getCreationDraft: async () => ({ data: record }),
    saveCreationDraft: async (draft, projectId, kind, body, key, refs) => {
      writes++
      record = { ...draft, projectId, kind, body, references: refs, revision: '2' }
      return { data: record }
    },
  }, () => true, true)
  t.after(hooks.unmount)
  await state.openDraft('207')
  assert.equal(state.dirty.value, true)
  await new Promise(resolve => setTimeout(resolve, 1050))
  assert.equal(writes, 1)
  assert.equal(state.draft.value.id, '207')
  assert.equal(state.draft.value.revision, '2')
  assert.deepEqual(JSON.parse(JSON.stringify(record.body)), {
    schemaVersion: 1, modelVersionId: '6', folderId: '74', sourceJobId: '42', prompt, parameters,
  })
  assert.deepEqual(JSON.parse(JSON.stringify(record.references)), references)
  assert.equal(state.dirty.value, false)
  await state.openDraft('207')
  assert.equal(state.dirty.value, false)
  assert.equal(writes, 1)
})

test('新视频草稿默认 Eva，打开已有 Nova 草稿及刷新目录时保留原版本', async () => {
  const video = (versionId, displayName, alias) => ({
    versionId, displayName, kind: 'video', menuMeta: { aliases: [alias] },
    parametersSchema: { properties: {} }, defaultParameters: {}, referenceRules: { roles: {}, maxTotal: 0 },
  })
  const nova = video('11', 'Seedance 2.5 · 国内版 Nova', 'mm-nova-sd-2.5')
  const eva = video('12', 'Seedance 2.5 · 国际版 Eva', 'mm-eva-sd-2.5')
  const { state, hooks } = harness({
    getModelCatalog: async ({ kind }) => ({ rows: kind === 'video' ? [nova, eva] : [], total: 2 }),
    getCreationDraft: async () => ({ data: {
      id: '88', projectId: '9', kind: 'video', revision: '1',
      body: { modelVersionId: nova.versionId, parameters: {}, prompt: { content: [] } }, references: [],
    } }),
  })
  state.changeKind('video')
  await new Promise(setImmediate)
  assert.equal(state.selected.value.versionId, eva.versionId)
  await state.openDraft('88')
  assert.equal(state.selected.value.versionId, nova.versionId)
  assert.equal(state.dirty.value, false)
  state.newDraft()
  await new Promise(setImmediate)
  assert.equal(state.selected.value.versionId, eva.versionId)
  assert.equal(state.dirty.value, false)
  hooks.unmount()
})

test('自动选择默认模型、空格和图片视频切换不新增空草稿', async () => {
  const model = {
    versionId: '1', kind: 'image', displayName: 'mm-imagen2', menuMeta: { aliases: [] },
    defaultParameters: { seed: 3 }, parametersSchema: { properties: { seed: { type: 'integer' } } },
    referenceRules: { maxTotal: 2, roles: {} },
  }
  const { state, calls, hooks } = harness({ getModelCatalog: async () => ({ rows: [model], total: 1 }) }, () => true, true)
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(state.selected.value.versionId, '1')
  assert.equal(state.dirty.value, false)
  state.prompt.value = ' \n\t '
  await state.save(true)
  await state.save()
  state.changeKind('video')
  await state.save(true)
  state.changeKind('image')
  await state.save(true)
  assert.equal(calls.length, 0)
  assert.equal(state.dirty.value, false)
  state.setParameter('seed', 0)
  await state.save(true)
  assert.equal(calls.length, 0)
  state.prompt.value = '雨夜街头'
  await state.save(true)
  assert.equal(calls.length, 1)
  assert.equal(calls[0][3].parameters.seed, 0)
  hooks.unmount()
})

test('仅参考素材不保存，已有草稿清空正文不覆盖已保存内容', async () => {
  const { state, calls, hooks } = harness()
  state.references.value = [{ referenceKey: '1', assetVersionId: '99', elementRevisionId: null, mediaRole: 'reference_image', ordinal: 0 }]
  await state.save(true)
  await state.save()
  assert.equal(calls.length, 0)
  state.prompt.value = '雨夜街头'
  await state.save(true)
  assert.equal(calls.length, 1)
  state.prompt.value = '  '
  await state.save(true)
  await state.save()
  assert.equal(calls.length, 1)
  hooks.unmount()
})

test('保存后重置脏状态，后续编辑更新同一草稿且保留精确参数类型', async () => {
  const { state, calls } = harness()
  assert.equal(state.dirty.value, false)
  state.prompt.value = '测试提示词'
  assert.equal(state.dirty.value, true)
  await state.save()
  assert.equal(state.dirty.value, false)
  state.setParameter('audio', false)
  state.setParameter('seed', 0)
  await state.save()
  assert.equal(calls[1][0].id, '1')
  assert.equal(calls[1][3].parameters.audio, false)
  assert.equal(calls[1][3].parameters.seed, 0)
  state.setParameter('seed', undefined)
  assert.equal('seed' in state.parameters.value, false)
})

test('未知结果重试冻结请求和幂等键，即使外部输入变化也不另建草稿', async () => {
  const attempts = []
  const { state } = harness({
    saveCreationDraft: async (...args) => {
      attempts.push(args)
      throw new Error('离线')
    },
  })
  state.prompt.value = '保留输入'
  await state.save()
  await state.save()
  assert.equal(attempts[0][4], attempts[1][4])
  assert.equal(state.prompt.value, '保留输入')
  assert.equal(state.dirty.value, true)
  state.prompt.value = '新的输入'
  await state.save()
  assert.equal(attempts[1][4], attempts[2][4])
  assert.equal(JSON.stringify(attempts[0]), JSON.stringify(attempts[2]))
  assert.equal(state.locked.value, true)
})

test('长提示词按后端节点上限分段，不截断换行或Unicode字符', async () => {
  const { state, calls } = harness()
  state.prompt.value = '文'.repeat(21000) + '\n' + '😀'.repeat(2000)
  await state.save()
  const nodes = calls[0][3].prompt.content[0].content
  assert.equal(nodes.map((node) => node.text).join(''), state.prompt.value)
  assert.ok(nodes.every((node) => [...node.text].length <= 20000))
})

test('重新打开再保存完整保留富文本、引用与回填上下文', async () => {
  const full = {
    id: '8',
    projectId: '9',
    kind: 'image',
    revision: '4',
    updateTime: '2026-10-27T00:00:00Z',
    body: {
      schemaVersion: 1,
      modelVersionId: '7',
      parameters: { seed: 0 },
      folderId: '3',
      targetElementId: '4',
      sourceJobId: '9007199254740993',
      returnContext: { route: 'project-elements', projectId: '9', elementId: '4' },
      prompt: {
        schemaVersion: 1,
        type: 'doc',
        content: [
          {
            type: 'paragraph',
            content: [
              { type: 'text', text: '带格式', marks: [{ type: 'bold' }] },
              { type: 'mention', referenceKey: '2' },
            ],
          },
        ],
      },
    },
    references: [
      {
        referenceKey: '2',
        assetVersionId: '5',
        elementRevisionId: '6',
        mediaRole: 'reference_image',
        ordinal: 0,
      },
    ],
  }
  const { state, calls } = harness({ getCreationDraft: async () => ({ data: full }) })
  await state.openDraft('8')
  assert.equal(state.richPrompt.value, true)
  assert.equal(state.missingModel.value, true)
  assert.equal(state.dirty.value, false)
  await state.save()
  const savedBody = JSON.parse(JSON.stringify(calls[0][3]))
  assert.deepEqual(savedBody, full.body)
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0][5])), full.references)
  assert.equal(calls[0][0].revision, '4')
})

test('跨项目详情拒绝打开，读取失败保留当前提示词', async () => {
  const { state } = harness({
    getCreationDraft: async () => ({ data: { projectId: 'other-project' } }),
  })
  state.prompt.value = '本地未保存内容'
  await state.openDraft('8')
  assert.equal(state.prompt.value, '本地未保存内容')
  assert.equal(state.draft.value, null)
  assert.equal(state.opening.value, false)
  assert.match(state.error.value, /不属于当前项目/)
})

function transitionHelpers() {
  const source = readFileSync(require('node:path').join(__dirname, '../src/utils/modelTransition.ts'), 'utf8')
  const exported = {}
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  runInNewContext(compiled, { exports: exported })
  return exported
}

function referenceHelpers() {
  const source = readFileSync(
    require('node:path').join(__dirname, '../src/utils/draftReferences.ts'),
    'utf8',
  )
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const exported = {}
  runInNewContext(compiled, { exports: exported })
  return exported
}

function promptHelpers() {
  const source = readFileSync(
    require('node:path').join(__dirname, '../src/utils/promptDocument.ts'),
    'utf8',
  )
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const exported = {}
  runInNewContext(compiled, { exports: exported })
  return exported
}

test('提及插入与移除更新保护键，保存保留原文本格式和固定引用', async () => {
  const { insertPromptNode, editPrompt } = promptHelpers()
  const { state, calls } = harness()
  state.references.value = [
    {
      referenceKey: '12',
      assetVersionId: '99',
      elementRevisionId: null,
      mediaRole: 'reference_image',
      ordinal: 0,
    },
  ]
  const original = {
    schemaVersion: 1,
    type: 'doc',
    content: [
      {
        type: 'paragraph',
        content: [{ type: 'text', text: '普通 @ 文本', marks: [{ type: 'bold' }] }],
      },
    ],
  }
  state.promptDocument.value = insertPromptNode(original, 0, 0, {
    type: 'mention',
    referenceKey: '12',
  })
  assert.equal(state.protectedReferenceKeys.value[0], '12')
  assert.equal(original.content[0].content.length, 1)
  await state.save()
  assert.equal(calls[0][3].prompt.content[0].content[0].marks[0].type, 'bold')
  assert.equal(calls[0][3].prompt.content[0].content[1].referenceKey, '12')
  assert.equal(calls[0][5][0].assetVersionId, '99')
  state.promptDocument.value = editPrompt(state.promptDocument.value, (body) =>
    body.content[0].content.splice(1, 1),
  )
  assert.equal(state.protectedReferenceKeys.value.length, 0)
  assert.equal(state.prompt.value, '普通 @ 文本')
  assert.equal(state.dirty.value, true)
})

test('提示词编辑超限时不修改原文档', () => {
  const { editPrompt, insertPromptNode } = promptHelpers()
  const original = {
    schemaVersion: 1,
    type: 'doc',
    content: [{ type: 'paragraph', content: [{ type: 'text', text: '保留' }] }],
  }
  assert.throws(
    () =>
      editPrompt(original, (body) => {
        body.content[0].content[0].text = '文'.repeat(20001)
      }),
    /20000/,
  )
  assert.equal(original.content[0].content[0].text, '保留')
  const full = {
    ...original,
    content: [
      {
        type: 'paragraph',
        content: Array.from({ length: 100 }, () => ({ type: 'text', text: '' })),
      },
    ],
  }
  assert.throws(() => insertPromptNode(full, 0, 99, { type: 'mention', referenceKey: '1' }), /100/)
  assert.equal(full.content[0].content.length, 100)
})

test('元素引用固定全部版本与修订，首帧仅选主图，编号不丢失bigint精度', () => {
  const { appendCandidate } = referenceHelpers()
  const original = [
    {
      referenceKey: '9007199254740993',
      assetVersionId: '10',
      elementRevisionId: null,
      mediaRole: 'reference_image',
      ordinal: 0,
    },
  ]
  const candidate = {
    kind: 'element',
    id: '2',
    projectId: '9',
    displayName: '角色',
    allowedMediaRoles: ['reference_image', 'first_frame'],
    assetVersionIds: ['11', '12'],
    primaryAssetVersionId: '12',
    elementRevisionId: '20',
  }
  const result = appendCandidate(original, candidate, 'reference_image')
  assert.equal(result.length, 3)
  assert.equal(result[1].referenceKey, '9007199254740994')
  assert.equal(result[2].referenceKey, result[1].referenceKey)
  assert.equal(result[1].elementRevisionId, '20')
  assert.equal(original.length, 1)
  const first = appendCandidate([], candidate, 'first_frame')
  assert.equal(first.length, 1)
  assert.equal(first[0].assetVersionId, '12')
  assert.throws(() => appendCandidate(result, candidate, 'reference_image'), /已经加入/)
  assert.throws(() => appendCandidate([], candidate, 'reference_video'), /不支持/)
})

test('引用排序不改变固定版本或稳定键，数量上限不截断元素图片', () => {
  const { appendCandidate, moveReference } = referenceHelpers()
  const original = [
    {
      referenceKey: '1',
      assetVersionId: '10',
      elementRevisionId: null,
      mediaRole: 'reference_image',
      ordinal: 0,
    },
    {
      referenceKey: '2',
      assetVersionId: '20',
      elementRevisionId: null,
      mediaRole: 'reference_image',
      ordinal: 1,
    },
  ]
  const moved = moveReference(original, 1, -1)
  assert.equal(moved[0].assetVersionId, '20')
  assert.equal(moved[0].referenceKey, '2')
  assert.equal(moved[0].ordinal, 0)
  assert.equal(original[0].assetVersionId, '10')
  const full = Array.from({ length: 200 }, (_, ordinal) => ({
    ...original[0],
    referenceKey: String(ordinal + 1),
    ordinal,
  }))
  assert.throws(
    () =>
      appendCandidate(
        full,
        {
          allowedMediaRoles: ['reference_image'],
          assetVersionIds: ['999'],
          elementRevisionId: '3',
        },
        'reference_image',
      ),
    /最多保存200/,
  )
})

function deferred() {
  let resolve
  const promise = new Promise((done) => {
    resolve = done
  })
  return { promise, resolve }
}

test('账号切换隔离迟到的草稿读取与保存结果', async () => {
  const read = deferred(),
    write = deferred()
  const { state, auth } = harness({
    getCreationDraft: () => read.promise,
    saveCreationDraft: () => write.promise,
  })
  const opening = state.openDraft('8')
  auth.token = 'two'
  read.resolve({ data: { projectId: '9', body: {} } })
  await opening
  assert.equal(state.draft.value, null)
  assert.equal(state.opening.value, false)
  state.prompt.value = '第二个账号'
  const saving = state.save()
  await Promise.resolve()
  await Promise.resolve()
  await new Promise((resolve) => setImmediate(resolve))
  assert.equal(state.saving.value, true)
  auth.token = 'three'
  write.resolve({ data: { id: '8' } })
  await saving
  assert.equal(state.draft.value, null)
  assert.equal(state.prompt.value, '')
  assert.equal(state.notice.value, '')
  assert.equal(state.dirty.value, false)
})

test('表单校验期间账号切换或页面停用不发送保存，恢复保留本地输入', async () => {
  for (const action of ['account', 'deactivate']) {
    const validation = deferred()
    const { state, auth, hooks, calls } = harness()
    state.prompt.value = '未提交内容'
    state.formRef.value = { validate: () => validation.promise }
    const saving = state.save()
    if (action === 'account') auth.token = 'two'
    else hooks.deactivate()
    validation.resolve(true)
    await saving
    assert.equal(calls.length, 0)
    if (action === 'deactivate') {
      hooks.activate()
      assert.equal(state.prompt.value, '未提交内容')
      assert.equal(state.dirty.value, true)
    }
  }
})

test('缓存停用后迟到的模型和草稿列表不会恢复，激活重新读取', async () => {
  const catalog = deferred(),
    drafts = deferred()
  let reads = 0
  const { state, hooks } = harness({
    getModelCatalog: () => {
      reads++
      return reads === 1 ? catalog.promise : Promise.resolve({ rows: [], total: 0 })
    },
    getCreationDrafts: () => drafts.promise,
  })
  hooks.deactivate()
  catalog.resolve({ rows: [{ versionId: 'old' }], total: 1 })
  drafts.resolve({ rows: [{ id: 'old' }], total: 1 })
  await Promise.resolve()
  await Promise.resolve()
  assert.equal(state.models.value.length, 0)
  assert.equal(state.drafts.value.length, 0)
  hooks.activate()
  await Promise.resolve()
  await Promise.resolve()
  assert.equal(reads, 2)
})

test('草稿超时后缓存恢复重试原请求，成功后使用已返回草稿更新且保留新输入', async () => {
  const attempts = []
  const { state, hooks } = harness({
    saveCreationDraft: async (...args) => {
      attempts.push(args)
      if (attempts.length === 1) throw Object.assign(new Error('超时'), { code: 408 })
      return {
        data: {
          id: '88',
          revision: String(attempts.length),
          projectId: '9',
          body: args[3],
          references: args[5],
        },
      }
    },
  })
  state.prompt.value = '原请求'
  state.references.value = [
    {
      referenceKey: '1',
      assetVersionId: '10',
      elementRevisionId: null,
      mediaRole: 'reference_image',
      ordinal: 0,
    },
  ]
  await state.save()
  assert.equal(state.uncertain.value, true)
  assert.equal(hooks.leave(), false)
  assert.equal(hooks.update(
    { path: '/projects/10', fullPath: '/projects/10', params: { id: '10' } },
    { path: '/projects/9', fullPath: '/projects/9', params: { id: '9' } },
  ), false)
  state.newDraft()
  state.changeKind('video')
  state.setParameter('seed', 2)
  assert.equal(state.kind.value, 'image')
  assert.equal(state.parameters.value.seed, undefined)
  hooks.deactivate()
  await state.save()
  assert.equal(attempts.length, 1)
  hooks.activate()
  state.prompt.value = '外部新输入'
  state.references.value[0].assetVersionId = '11'
  state.formRef.value = { validate: async () => false }
  await state.save()
  assert.equal(JSON.stringify(attempts[0]), JSON.stringify(attempts[1]))
  assert.equal(state.draft.value.id, '88')
  assert.equal(state.locked.value, false)
  assert.equal(state.dirty.value, true)
  assert.equal(state.prompt.value, '外部新输入')
  state.formRef.value = { validate: async () => true }
  await state.save()
  assert.equal(attempts[2][0].id, '88')
  assert.equal(attempts[2][0].revision, '2')
  assert.notEqual(attempts[2][4], attempts[1][4])
  assert.equal(attempts[2][5][0].assetVersionId, '11')
})

test('处理中响应保留草稿请求，明确拒绝释放锁且下一次保存使用新键', async () => {
  const attempts = []
  const { state } = harness({
    saveCreationDraft: async (...args) => {
      attempts.push(args)
      throw Object.assign(new Error('拒绝'), {
        code: 601,
        errorCode: attempts.length === 1 ? 'IDEMPOTENCY_IN_PROGRESS' : 'VALIDATION_ERROR',
      })
    },
  })
  state.prompt.value = '内容'
  await state.save()
  assert.equal(state.uncertain.value, true)
  await state.save()
  assert.equal(attempts[0][4], attempts[1][4])
  assert.equal(state.locked.value, false)
  state.prompt.value = '修正内容'
  await state.save()
  assert.notEqual(attempts[1][4], attempts[2][4])
})

test('手动引用按模型过滤媒体类型，按实际新增版本计数，超限整批拒绝', () => {
  const { appendCandidate, compatibleReferenceRoles } = referenceHelpers()
  const candidate = {
    kind: 'element',
    id: '2',
    projectId: '9',
    displayName: '角色',
    allowedMediaRoles: ['reference_image', 'first_frame'],
    assetVersionIds: ['11', '12'],
    primaryAssetVersionId: '12',
    elementRevisionId: '20',
  }
  const model = {
    referenceRules: {
      maxTotal: 2,
      roles: {
        reference_image: { mediaTypes: ['image'], minCount: 0, maxCount: 1 },
        first_frame: { mediaTypes: ['image'], minCount: 0, maxCount: 1 },
        reference_video: { mediaTypes: ['video'], minCount: 0, maxCount: 1 },
      },
    },
  }
  const original = []
  assert.throws(
    () => appendCandidate(original, candidate, 'reference_image', model),
    /已选图片 0 张，加入后将有 2 张，最多 1 张/,
  )
  assert.equal(original.length, 0)
  const first = appendCandidate(original, candidate, 'first_frame', model)
  assert.equal(first.length, 1)
  assert.equal(first[0].assetVersionId, '12')
  model.referenceRules.roles.reference_image.maxCount = 2
  assert.throws(() => appendCandidate(first, candidate, 'reference_image', model), /已选素材 1 项，加入后将有 3 项，最多 2 项/)
  assert.equal(first.length, 1)
  const partial = appendCandidate([], candidate, 'reference_image')
  assert.equal(appendCandidate([partial[0]], candidate, 'reference_image', model).length, 2)
  model.referenceRules.roles.reference_image.mediaTypes = ['video']
  assert.equal(compatibleReferenceRoles(candidate, model).join(','), 'first_frame')
  assert.throws(() => appendCandidate([], candidate, 'reference_image', model), /不支持/)
  const video = {
    ...candidate,
    kind: 'asset',
    elementRevisionId: undefined,
    allowedMediaRoles: ['reference_video'],
    assetVersionIds: ['99'],
  }
  assert.equal(appendCandidate([], video, 'reference_video', model)[0].assetVersionId, '99')
})

test('空白新草稿跟随目录，已有输入及已保存草稿保持发起目录，新建重新取当前目录',async()=>{
 const {state,folder,calls}=harness()
 folder.value='9007199254740993';assert.equal(state.body.value.folderId,folder.value);assert.equal(state.dirty.value,false)
 state.prompt.value='目录内创作';folder.value='7'
 assert.equal(state.body.value.folderId,'9007199254740993')
 await state.save();assert.equal(calls[0][3].folderId,'9007199254740993')
 folder.value='8';assert.equal(state.body.value.folderId,'9007199254740993')
 state.newDraft();assert.equal(state.body.value.folderId,'8');assert.equal(state.dirty.value,false)
 folder.value=null;assert.equal(state.body.value.folderId,null);assert.equal(state.dirty.value,false)
})

test('草稿保存结果未知时目录变化不改写重试原请求',async()=>{
 const attempts=[]
 const {state,folder}=harness({saveCreationDraft:async(...args)=>{attempts.push(args);throw new Error('断网')}})
 folder.value='17';state.prompt.value='原目录草稿';await state.save()
 folder.value='18';await state.save()
 assert.equal(attempts[0][3].folderId,'17');assert.equal(attempts[1][3].folderId,'17')
 assert.equal(attempts[0][4],attempts[1][4]);assert.equal(state.body.value.folderId,'17')
})

test('同项目目录导航保留草稿并免确认，跨项目和离开仍受保护', async () => {
  let confirmations = 0
  const { state, folder, hooks } = harness({}, () => { confirmations++; return false })
  folder.value = '17'
  state.prompt.value = '保留原目录输入'
  const from = { path: '/projects/9', fullPath: '/projects/9?folder=17', params: { id: '9' } }
  const to = { ...from, fullPath: '/projects/9?folder=18' }
  assert.equal(hooks.update(to, from), true)
  folder.value = '18'
  assert.equal(confirmations, 0)
  assert.equal(state.prompt.value, '保留原目录输入')
  assert.equal(state.body.value.folderId, '17')
  assert.equal(hooks.update({ path: '/projects/10', fullPath: '/projects/10', params: { id: '10' } }, from), false)
  assert.equal(hooks.leave(), false)
  assert.equal(confirmations, 2)
})

test('未确认保存允许同项目导航，仍锁定原请求并禁止离开项目', async () => {
  const attempts = []
  const { state, folder, hooks } = harness({ saveCreationDraft: async (...args) => {
    attempts.push(args)
    throw new Error('连接中断')
  } })
  folder.value = '17'
  state.prompt.value = '未知结果'
  await state.save()
  const from = { path: '/projects/9', fullPath: '/projects/9?folder=17', params: { id: '9' } }
  assert.equal(hooks.update({ ...from, fullPath: '/projects/9?folder=18' }, from), true)
  folder.value = '18'
  assert.equal(hooks.leave(), false)
  await state.save()
  assert.equal(attempts[0][4], attempts[1][4])
  assert.equal(attempts[1][3].folderId, '17')
  assert.equal(state.locked.value, true)
})

test('切换模型直接沿用兼容值并保留引用和提示词，切回按当前值及目标默认值处理', async () => {
  const { state } = harness({}, () => assert.fail('切换模型不应弹出确认框'))
  await Promise.resolve()
  const a = {
    versionId: '1', defaultParameters: { seed: 3, audio: true },
    parametersSchema: { properties: { seed: { type: 'integer' }, audio: { type: 'boolean' } }, required: [] },
    referenceRules: { maxTotal: 2, roles: { reference_image: { mediaTypes: ['image'], minCount: 0, maxCount: 2 } } },
  }
  const b = { ...a, versionId: '2', defaultParameters: { seed: 5 },
    parametersSchema: { properties: { seed: { type: 'integer' } }, required: [] },
    referenceRules: { maxTotal: 0, roles: {} },
  }
  state.models.value = [a, b]
  state.choose('1')
  state.setParameter('seed', 0)
  state.setParameter('audio', false)
  state.prompt.value = '原始提示词'
  state.references.value = [{ referenceKey: '1', assetVersionId: '99', elementRevisionId: null, mediaRole: 'reference_image', ordinal: 0 }]
  state.choose('2')
  assert.equal(state.selected.value.versionId, '2')
  assert.equal(state.parameters.value.seed, 0)
  assert.equal('audio' in state.parameters.value, false)
  assert.equal(state.references.value[0].assetVersionId, '99')
  assert.equal(state.prompt.value, '原始提示词')
  state.setParameter('seed', 8)
  state.choose('1')
  assert.equal(state.parameters.value.seed, 8)
  assert.equal(state.parameters.value.audio, true)
  assert.equal(state.references.value[0].assetVersionId, '99')
  assert.equal(state.prompt.value, '原始提示词')
})

test('视频新草稿优先自动时长，已有时长及仅支持固定时长的模型保留原值', () => {
  const { modelTransition } = transitionHelpers()
  for (const name of ['duration', 'duration_seconds']) {
    const rule = { type: 'integer', enum: [-1, 5, 10] }
    const model = { kind: 'video', defaultParameters: { [name]: 5 }, parametersSchema: { properties: { [name]: rule } }, referenceRules: { maxTotal: 0, roles: {} } }
    assert.equal(modelTransition(model, {}, []).parameters[name], -1)
    assert.equal(modelTransition(model, { [name]: 10 }, []).parameters[name], 10)
    assert.equal(modelTransition(model, { [name]: 30 }, [], false).parameters[name], 5)
    rule.enum = [5, 10]
    assert.equal(modelTransition(model, {}, []).parameters[name], 5)
  }
})

test('目标参数遵循类型、枚举、数值范围和Unicode长度，不转换真假值或数字字符串', () => {
  const { modelTransition } = transitionHelpers()
  const model = { defaultParameters: { count: 1 }, parametersSchema: { properties: {
    count: { type: 'integer', minimum: 1, maximum: 4 },
    quality: { type: 'string', enum: ['high'] },
    audio: { type: 'boolean' },
    label: { type: 'string', minLength: 1, maxLength: 1 },
    seed: { type: 'integer' },
  } }, referenceRules: { maxTotal: 0, roles: {} } }
  const result = modelTransition(model, { count: 2.5, quality: 'low', audio: 'false', label: '😀', seed: 0 }, [])
  assert.equal(result.parameters.count, 1)
  assert.equal(result.parameters.label, '😀')
  assert.equal(result.parameters.seed, 0)
  assert.equal('audio' in result.parameters, false)
  assert.equal('quality' in result.parameters, false)
  assert.equal(result.referenceWarnings.length, 0)
})

test('空白创作跟随目录，已输入内容不会被移动到另一目录', async () => {
  const { state, folder } = harness()
  folder.value = '20'
  await vue.nextTick()
  assert.equal(state.body.value.folderId, '20')
  assert.equal(state.dirty.value, false)
  state.prompt.value = '当前目录的创作'
  folder.value = '21'
  await vue.nextTick()
  assert.equal(state.body.value.folderId, '20')
  assert.equal(state.dirty.value, true)
})


test('图片视频无确认往返切换，各自保留输入、参数、引用和保存身份', async () => {
  let confirmations = 0
  const { state, calls } = harness({}, () => { confirmations++; return false })
  state.prompt.value = '图片描述'
  state.setParameter('quality', 'high')
  state.references.value = [{ referenceKey: 'image-ref', assetVersionId: '8', elementRevisionId: null, mediaRole: 'reference_image', ordinal: 0 }]
  await state.save()
  const imageId = state.draft.value.id
  state.changeKind('video')
  assert.equal(state.kind.value, 'video')
  assert.equal(state.prompt.value, '')
  assert.equal(state.references.value.length, 0)
  state.prompt.value = '视频描述'
  state.setParameter('duration', 12)
  state.changeKind('image')
  assert.equal(state.prompt.value, '图片描述')
  assert.equal(state.parameters.value.quality, 'high')
  assert.equal(state.references.value[0].assetVersionId, '8')
  assert.equal(state.draft.value.id, imageId)
  assert.equal(state.dirty.value, true, '另一类型未保存输入仍受到离开保护')
  state.changeKind('video')
  assert.equal(state.prompt.value, '视频描述')
  assert.equal(state.parameters.value.duration, 12)
  assert.equal(state.draft.value, null)
  await state.save()
  assert.equal(calls[1][0], null)
  assert.equal(calls[1][2], 'video')
  assert.equal(state.dirty.value, false)
  assert.equal(confirmations, 0)
})

test('切换账号清除两种类型缓存，不能恢复上个账号内容', () => {
  const { state, auth } = harness()
  state.prompt.value = '旧账号图片'
  state.changeKind('video')
  state.prompt.value = '旧账号视频'
  auth.token = 'new-account'
  assert.equal(state.prompt.value, '')
  state.changeKind('video')
  assert.equal(state.prompt.value, '')
  assert.equal(state.dirty.value, false)
})


test('自动保存同时处理切换前后的两种草稿，不串内容', async () => {
  const { state, calls, hooks } = harness({}, () => true, true)
  state.prompt.value = '图片自动保存'
  state.changeKind('video')
  state.prompt.value = '视频自动保存'
  await new Promise(resolve => setTimeout(resolve, 2100))
  assert.equal(calls.length, 2)
  assert.deepEqual(calls.map(call => call[2]).sort(), ['image', 'video'])
  assert.equal(state.dirty.value, false)
  state.changeKind('image')
  assert.equal(state.prompt.value, '图片自动保存')
  assert.ok(state.draft.value)
  hooks.unmount()
})

test('自动保存失败停止循环，手动重试复用原幂等键', async () => {
  const attempts = []
  const { state, hooks } = harness({ saveCreationDraft: async (...args) => {
    attempts.push(args)
    if (attempts.length === 1) throw new Error('网络断开')
    return { data: { id: '8', revision: '1', kind: args[2], body: args[3] } }
  } }, () => true, true)
  state.prompt.value = '保留我'
  await new Promise(resolve => setTimeout(resolve, 2100))
  assert.equal(attempts.length, 1)
  assert.ok(state.autoSaveError.value)
  await state.save(true)
  assert.equal(attempts[0][4], attempts[1][4])
  assert.equal(state.dirty.value, false)
  hooks.unmount()
})


test('后台保存期间可继续修改参数，迟到保存不能覆盖新输入', async () => {
  const write = deferred()
  const { state, hooks } = harness({ saveCreationDraft: () => write.promise })
  state.prompt.value = '原提示词'
  state.setParameter('quality', 'low')
  const pending = state.save(true)
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(state.saving.value, true)
  assert.equal(state.editingLocked.value, false)
  state.setParameter('quality', 'high')
  state.prompt.value = '新的提示词'
  write.resolve({ data: { id: '88', revision: '1', projectId: '9' } })
  await pending
  assert.equal(state.parameters.value.quality, 'high')
  assert.equal(state.prompt.value, '新的提示词')
  assert.equal(state.dirty.value, true)
  hooks.unmount()
})

test('全能参考与编辑、延长独立保留草稿，旧首尾帧草稿也可继续添加参考', async () => {
  const editorHelpers = {}
  const editorSource = readFileSync(require('node:path').join(__dirname, '../src/utils/promptEditorDocument.ts'), 'utf8')
  runInNewContext(ts.transpileModule(editorSource, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports: editorHelpers, require: () => promptHelpers() })
  const source = readFileSync(require('node:path').join(__dirname, '../src/composables/useVideoCreationMethod.ts'), 'utf8')
  const exported = {}
  runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports: exported, require: name => name === 'vue' ? vue : editorHelpers })
  const model = vue.ref({ versionId: '3', videoReferenceMode: { adaptiveFrameRatio: true },
    referenceRules: { roles: { reference_image: { maxCount: 9 }, first_frame: { maxCount: 1 }, last_frame: { maxCount: 1 } } } })
  const references = vue.ref([{ referenceKey: '1', assetVersionId: '10', mediaRole: 'reference_image' }])
  const prompt = vue.ref({ content: [{ type: 'paragraph', content: [{ type: 'text', text: '镜头推进 @分镜 ' }, { type: 'mention', referenceKey: '1' }] }] })
  const sourceVideo = vue.ref(null)
  const state = exported.useVideoCreationMethod(model, references, prompt, () => undefined, sourceVideo)
  assert.equal(state.method.value, 'free')
  assert.equal(state.inputModel.value.referenceRules.roles.first_frame, undefined)
  references.value[0].mediaRole = 'first_frame'
  assert.equal(state.frames.value, true)
  assert.equal(state.inputModel.value.referenceRules.roles.reference_image.maxCount, 9)
  assert.equal(prompt.value.content[0].content[1].referenceKey, '1')
  state.switchMethod('edit')
  assert.equal(prompt.value.content[0].content.length, 0)
  prompt.value.content[0].content.push({ type: 'text', text: '把外套改成灰色' })
  sourceVideo.value = '101'
  state.switchMethod('extend')
  assert.equal(sourceVideo.value, null)
  sourceVideo.value = '102'
  assert.equal(prompt.value.content[0].content.length, 0)
  state.switchMethod('edit')
  assert.equal(prompt.value.content[0].content[0].text, '把外套改成灰色')
  assert.equal(sourceVideo.value, '101')
  state.switchMethod('free')
  assert.equal(references.value[0].assetVersionId, '10')
  assert.equal(prompt.value.content[0].content[1].referenceKey, '1')
  state.reset()
  assert.equal(state.method.value, 'free')
  assert.equal(state.frames.value, true)
  model.value = { ...model.value, versionId: '9', menuMeta: { family: 'H3', aliases: ['mm-h3'] },
    videoReferenceMode: { adaptiveFrameRatio: false } }
  await vue.nextTick()
  assert.equal(state.available.value, true)
  assert.equal(state.method.value, 'free')
  assert.equal(state.inputModel.value.referenceRules.roles.reference_image.maxCount, 9)
  references.value = [{ referenceKey: '1', assetVersionId: '10', mediaRole: 'reference_image' }]
  assert.equal(state.method.value, 'free')
  references.value = []
  assert.equal(state.method.value, 'free')
  references.value = [{ referenceKey: '2', assetVersionId: '21', mediaRole: 'last_frame' }]
  state.reset()
  assert.equal(state.method.value, 'free')
  assert.equal(state.frames.value, true)
  assert.equal(state.inputModel.value.referenceRules.roles.reference_image.maxCount, 9)
})

test('图片自由创作允许参考图，编辑方式由用户选择或由仅支持编辑的模型指定', async () => {
  const source = readFileSync(require('node:path').join(__dirname, '../src/composables/useImageCreationMethod.ts'), 'utf8')
  const exported = {}
  runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports: exported, require: () => vue })
  const model = vue.ref({ kind: 'image', versionId: '4', referenceRules: { roles: { reference_image: { minCount: 0, maxCount: 16 } } } })
  const selection = vue.ref(null)
  const images = vue.ref(['10', '11'])
  const state = exported.useImageCreationMethod(model, selection, () => images.value[0] ?? null)
  assert.equal(state.imageEdit.value, false)
  state.switchImageMethod(true)
  assert.equal(selection.value.sourceVersionId, '10')
  selection.value = { sourceVersionId: null }
  images.value.shift()
  await vue.nextTick()
  assert.equal(state.imageEdit.value, true)
  assert.equal(selection.value.sourceVersionId, null)
  state.switchImageMethod(false)
  assert.equal(state.imageEdit.value, false)
  model.value = { ...model.value, versionId: '8', referenceRules: { roles: { reference_image: { minCount: 1, maxCount: 16 } } } }
  await vue.nextTick()
  state.switchImageMethod(false)
  assert.equal(state.imageEdit.value, true)
  model.value = { kind: 'image', versionId: '9', referenceRules: { roles: {} } }
  await vue.nextTick()
  assert.equal(state.imageEdit.value, false)
})


test('开始新创作先保存原稿，保留设置并分离新输入', async () => {
  const { state, calls, hooks } = harness()
  await new Promise(setImmediate)
  state.prompt.value = '镜头缓慢前移'
  state.parameters.value = { resolution: '1080p' }
  state.references.value = [{ referenceKey: '1', assetVersionId: '19', mediaRole: 'reference_video', ordinal: 0 }]
  assert.equal(await state.startFreshCreation(), true)
  assert.equal(calls.length, 1)
  assert.equal(calls[0][3].prompt.content[0].content[0].text, '镜头缓慢前移')
  assert.equal(calls[0][5][0].assetVersionId, '19')
  assert.equal(state.draft.value, null)
  assert.equal(state.prompt.value, '')
  assert.equal(state.references.value.length, 0)
  assert.equal(state.parameters.value.resolution, '1080p')
  hooks.unmount()
})

test('开始新创作保存失败时保留原稿和提示词', async () => {
  const { state, hooks } = harness({ saveCreationDraft: async () => { throw new Error('断网') } })
  await new Promise(setImmediate)
  state.draft.value = { id: '7', revision: '1' }
  state.prompt.value = '修改后的镜头'
  assert.equal(await state.startFreshCreation(), false)
  assert.equal(state.draft.value.id, '7')
  assert.equal(state.prompt.value, '修改后的镜头')
  hooks.unmount()
})

test('GPT Image 2 在选图时检查格式、大小和原图在内的 16 张上限', () => {
  const { appendCandidate } = referenceHelpers()
  const model = { kind: 'image', gptImageEdit: true, referenceRules: { maxTotal: 30,
    roles: { reference_image: { maxCount: 30, mediaTypes: ['image'] } } } }
  const add = (rows, id, mimeType = 'image/png', byteSize = '49999999') => appendCandidate(rows, {
    kind: 'asset', assetVersionIds: [id], allowedMediaRoles: ['reference_image'], files: { [id]: { mimeType, byteSize } },
  }, 'reference_image', model)
  assert.throws(() => add([], '1', 'image/heic'), /PNG/)
  assert.throws(() => add([], '1', 'image/png', '50000000'), /50 MB/)
  let rows = []
  for (let i = 1; i <= 16; i++) rows = add(rows, String(i))
  assert.equal(rows[0].assetVersionId, '1')
  assert.throws(() => add(rows, '17'), /已选图片 16 张，加入后将有 17 张，最多 16 张/)
})

test('H3 添加时检查媒体规格，同类时长单独累计，更换首帧不占第二个位置', () => {
  const { selectCandidate } = referenceHelpers()
  const model = { menuMeta: { family: 'H3' }, referenceSeconds: { '1': 12 },
    referenceRules: { maxTotal: 12, roles: { reference_video: { maxCount: 3, mediaTypes: ['video'] },
      reference_audio: { maxCount: 3, mediaTypes: ['audio'] }, first_frame: { maxCount: 1, mediaTypes: ['image'] } } } }
  const add = (current, id, role, mimeType, changes = {}) => selectCandidate(current, {
    kind: 'asset', id, allowedMediaRoles: [role], assetVersionIds: [id],
    files: { [id]: { ...validVideo, mimeType, byteSize: '1000', width: 512, height: 512, seconds: 3, ...changes } },
  }, role, model)
  const first = add([], '1', 'reference_video', 'video/mp4', { seconds: 12 })
  assert.equal(add(first, '2', 'reference_video', 'video/quicktime').length, 2)
  assert.throws(() => add(first, '2', 'reference_video', 'video/mp4', { seconds: 4 }), /已选视频 12 秒，加入后将超过 15 秒上限.*至少减少 1 秒/)
  assert.equal(add(first, '3', 'reference_audio', 'audio/wav', { seconds: 15 }).length, 2)
  assert.throws(() => add([], '4', 'reference_video', 'video/webm'), /格式/)
  assert.throws(() => add([], '4', 'reference_video', 'video/mp4', { width: 200 }), /宽高/)
  assert.throws(() => add([], '4', 'first_frame', 'image/png', { byteSize: '30000001' }), /30 MB/)
  const frame = add([], '4', 'first_frame', 'image/heic')
  assert.deepEqual(Array.from(add(frame, '5', 'first_frame', 'image/heif'), x => x.assetVersionId), ['5'])
})

test('Seedance 图片和视频按原始尺寸、像素和文件大小分别检查', () => {
  const { referenceFileIssue } = referenceHelpers()
  const model = { videoReferenceMode: { adaptiveFrameRatio: true } }
  const image = { mimeType: 'image/png', byteSize: '29999999', width: 300, height: 750 }
  const video = { ...validVideo, byteSize: '200000000', width: 4096, height: 2160, seconds: 30 }
  const issue = (file) => referenceFileIssue(file, model)
  assert.equal(issue(image), '')
  assert.match(issue({ ...image, byteSize: '30000000' }), /小于 30 MB/)
  assert.match(issue({ ...image, width: 299 }), /300～6000/)
  assert.match(issue({ ...image, height: 751 }), /宽高比/)
  assert.equal(issue(video), '')
  assert.equal(issue({ ...video, width: 614, height: 664 }), '')
  assert.match(issue({ ...video, width: 613, height: 664 }), /总像素/)
  assert.match(issue({ ...video, width: 4097 }), /总像素/)
  assert.equal(issue({ ...video, byteSize: '500000000' }), '')
  assert.match(issue({ ...video, byteSize: '500000001' }), /500 MB/)
})

test('第六段超时或已选时长待读取时拒绝勾选，恰好 30 秒可以加入', () => {
  const { selectCandidate } = referenceHelpers()
  const model = { referenceSeconds: {}, videoReferenceMode: { adaptiveFrameRatio: true, maxReferenceVideos: 10 },
    referenceRules: { maxTotal: 50, roles: { reference_video: { maxCount: 10, mediaTypes: ['video'] } } } }
  const add = (refs, id, seconds) => selectCandidate(refs, { kind: 'asset', assetVersionIds: [id],
    allowedMediaRoles: ['reference_video'], files: { [id]: { ...validVideo, seconds } } },
    'reference_video', model, [])
  let refs = []
  for (let i = 1; i <= 5; i++) refs = add(refs, String(i), 5)
  assert.throws(() => add(refs, '6', 6.566334), /已选视频 25 秒，加入后将超过/)
  assert.equal(refs.length, 5)
  assert.equal(add(refs, '6', 5).length, 6)
  assert.throws(() => add(JSON.parse(JSON.stringify(refs)), '6', 5), /暂时无法确认/)
})

test('创作栏合并跨入口的同一素材上限，保留不同问题与网络重试', () => {
  const source = readFileSync(require('node:path').join(__dirname, '../src/utils/referenceLimitNotice.ts'), 'utf8')
  const exported = {}
  runInNewContext(ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
  } }).outputText, { exports: exported })
  assert.deepEqual(Array.from(exported.collectReferenceLimits([
    '媒体角色数量不符合模型要求：reference_image',
    '保存失败：媒体角色数量不符合模型要求: reference_image，内容仍保留。',
  ])), ['参考图数量不符合当前模式要求，请调整素材。'])
  const roleError = '媒体角色数量不符合模型要求：reference_image'
  const context = { model: { referenceRules: { roles: { reference_image: { minCount: 1, maxCount: 9 } } } },
    references: Array.from({ length: 10 }, (_, i) => ({ assetVersionId: String(i), mediaRole: 'reference_image' })) }
  assert.deepEqual(Array.from(exported.collectReferenceLimits([roleError, roleError], context)),
    ['当前模型最多可选 9 张参考图，请从创作栏移除 1 张。'])
  assert.equal(exported.referenceLimitNotice(roleError, { ...context, references: [] }),
    '当前模型至少需要 1 张参考图，请再添加 1 张。')
  context.model.referenceRules.maxTotal = 8
  assert.equal(exported.referenceLimitNotice('引用媒体总数超过模型上限', context),
    '参考素材最多可选 8 项，请从创作栏移除 2 项。')
  const warnings = exported.collectReferenceLimits(['引用媒体总数超过模型上限', '已选素材 12 项，加入后将有 13 项，最多 12 项。',
    '参考视频合计 31 秒，超过 30 秒上限 1 秒', '已选视频 25 秒，加入后将超过 30 秒上限',
    '参考图每张必须小于 50 MB', '参考图每张必须小于 50 MB', '参考素材检查失败，请重试'])
  assert.deepEqual(Array.from(warnings), ['参考素材数量已超限，请移除部分素材。', '参考视频合计 31 秒，超过 30 秒上限 1 秒', '参考图每张必须小于 50 MB'])
})

test('恢复图片草稿后校验已选版本，移除超限图立即解除阻止，忽略迟到响应', async () => {
  const vue = require('vue')
  const pending = []
  const exported = {}
  const source = readFileSync(require('node:path').join(__dirname, '../src/composables/useMaterialReferenceCheck.ts'), 'utf8')
  runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2022 } }).outputText, { exports: exported, AbortController, require: name =>
      name === 'vue' ? vue : name.includes('draftReferences') ? referenceHelpers()
      : { readAssetVersion: () => new Promise(resolve => pending.push(resolve)) } })
  const model = { kind: 'image', gptImageEdit: true, versionId: '1',
    referenceRules: { maxTotal: 16, roles: { reference_image: { maxCount: 16, mediaTypes: ['image'] } } } }
  const refs = vue.ref([{ assetVersionId: '1', mediaRole: 'reference_image' }])
  const scope = vue.effectScope()
  const check = scope.run(() => exported.useMaterialReferenceCheck(() => model, () => refs.value))
  try {
    assert.equal(check.checking.value, true)
    pending.shift()({ data: { file: { mimeType: 'image/png', byteSize: '50000000' } } })
    await new Promise(resolve => setImmediate(resolve))
    assert.match(check.issue.value, /小于 50 MB/)
    refs.value = [{ assetVersionId: '2', mediaRole: 'reference_image' }]
    assert.equal(check.checking.value, true)
    refs.value = []
    pending.shift()({ data: { file: { mimeType: 'image/png', byteSize: '50000000' } } })
    await new Promise(resolve => setImmediate(resolve))
    assert.equal(check.issue.value, '')
    assert.equal(check.checking.value, false)
  } finally { scope.stop() }
})

test('Seedance 允许后台转换视频，H3 仍校验原片编码、帧率和音轨', () => {
  const { referenceFileIssue } = referenceHelpers()
  const seedance = { videoReferenceMode: { adaptiveFrameRatio: true } }
  const h3 = { menuMeta: { family: 'H3' } }
  for (const model of [seedance, h3]) {
    const issue = changes => referenceFileIssue({ ...validVideo, ...changes }, model)
    assert.match(issue({ videoCodec: 'av1' }), model === h3 ? /H.264/ : /^$/)
    assert.match(issue({ frameRate: undefined }), model === h3 ? /FPS/ : /^$/)
    assert.match(issue({ frameRate: 61 }), model === h3 ? /FPS/ : /^$/)
    assert.match(issue({ audioCodecs: undefined }), model === h3 ? /音轨/ : /^$/)
    assert.match(issue({ audioCodecs: ['aac', 'opus'] }), model === h3 ? /音轨/ : /^$/)
    assert.match(issue({ width: null }), /宽高/)
    assert.match(issue({ seconds: 'NaN' }), /时长/)
    assert.equal(issue({ videoCodec: 'hevc', audioCodecs: [] }), '')
  }
  const mov = { ...validVideo, mimeType: 'video/quicktime', audioCodecs: ['pcm_s16le'] }
  assert.equal(referenceFileIssue(mov, seedance), '')
  assert.match(referenceFileIssue(mov, h3), /音轨/)
  assert.equal(referenceFileIssue({ ...validVideo, frameRate: 24000 / 1001 }, h3), '')
  assert.equal(referenceFileIssue({ ...validVideo, frameRate: 24000 / 1001 }, seedance), '')
  const prores = { ...mov, videoCodec: 'prores', frameRate: 24, width: 1504, height: 2448,
    seconds: 7.375, byteSize: '109056852' }
  assert.equal(referenceFileIssue(prores, seedance, true), '')
  assert.equal(referenceFileIssue(prores, seedance), '')
  assert.match(referenceFileIssue(validVideo, { ...seedance, inputMethod: 'edit' }), /至少 4 秒/)
})

test('已选视频切换到编辑模式后重算最低时长，修改或移除后解除阻止', async () => {
  const vue = require('vue')
  const exported = {}
  const source = readFileSync(require('node:path').join(__dirname, '../src/composables/useMaterialReferenceCheck.ts'), 'utf8')
  runInNewContext(ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
  } }).outputText, { exports: exported, AbortController, require: name => name === 'vue' ? vue :
    name.includes('draftReferences') ? referenceHelpers() : {
      readAssetVersion: async () => ({ data: { name: '街景.mp4', file: validVideo } }),
    } })
  const model = vue.reactive({ kind: 'video', inputMethod: 'free', versionId: '1',
    videoReferenceMode: { adaptiveFrameRatio: true }, referenceRules: { maxTotal: 50, roles: {} } })
  const refs = vue.ref([{ assetVersionId: '1', mediaRole: 'reference_video' }])
  const scope = vue.effectScope()
  const check = scope.run(() => exported.useMaterialReferenceCheck(() => model, () => refs.value))
  try {
    assert.equal(check.checking.value, true)
    await new Promise(resolve => setImmediate(resolve))
    assert.equal(check.issue.value, '')
    model.inputMethod = 'edit'
    await new Promise(resolve => setImmediate(resolve))
    assert.match(check.issue.value, /街景.mp4.*至少 4 秒/)
    refs.value = []
    assert.equal(check.issue.value, '')
    assert.equal(check.checking.value, false)
  } finally { scope.stop() }
})

test('Seedance 2.5 双渠道按钮与明细按历史帧数、官方最低用量和实际参考时长联动', () => {
  function loadUtil(name, dependencies = {}) {
    const source = readFileSync(require('node:path').join(__dirname, '../src/utils/' + name + '.ts'), 'utf8')
    const exports = {}
    runInNewContext(ts.transpileModule(source, {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText, { exports, require: key => dependencies[key] })
    return exports
  }
  const { seedanceEstimate } = loadUtil('seedanceEstimate', { './seedanceVideoSize': loadUtil('seedanceVideoSize') })
  const steps = []
  function quote(rates, videoSeconds = [], resolution = '720p', duration = 5, ratio = '16:9', sample = false) {
    steps.length = 0
    const model = {
      supportsVideoSample: true, parametersSchema: { properties: { duration: { enum: [-1, 4, 30] } } },
      availableVariants: rates.map((unitPrice, i) => ({
        dimensions: { resolution: sample ? '480p' : resolution, has_video_input: i === 1 },
        platformRate: { unitPrice, unitQuantity: 1000000, currency: 'USD' },
      })),
    }
    return seedanceEstimate({ model, parameters: { resolution, duration, ratio }, videoSeconds, sample }, steps)
  }
  const eva = [10.7, 6.4], nova = [10.47, 6.28]
  assert.equal(quote(eva), '预计 US$1.17')
  assert.match(steps.join(' '), /121 帧.*108,900 token.*1\.17 USD/)
  assert.equal(quote(eva, [1, 2], '720p', 10), '预计 US$2.35')
  assert.match(steps.join(' '), /280,800 token.*367,200 token，按最低用量估算.*2\.35 USD/)
  assert.equal(quote(eva, [5]), '预计 US$1.38')
  assert.match(steps.join(' '), /216,000 token，按普通用量估算/)
  assert.equal(quote(eva, [4.5]), '预计 US$1.31')
  assert.equal(quote(eva), '预计 US$1.17')
  assert.equal(quote(nova, [2]), '预计 US$1.22')
  assert.equal(quote([11.51], [], '1080p'), '预计 US$2.82')
  assert.equal(quote([4.64], [], '4k'), '预计 US$4.55')
  assert.equal(quote([11.7], [], '1080p', 4), '预计 US$2.30')
  assert.equal(quote([4.7], [], '4k', 4), '预计 US$3.69')
  assert.equal(quote([11.51, 6.88], [1, 2], '1080p'), '预计 US$3.01')
  assert.match(steps.join(' '), /437,400 token，按最低用量估算/)
  assert.equal(quote([4.7, 2.9], [5], '4k'), '预计 US$5.64')
  assert.equal(quote([], [], '4k'), '暂无平台报价')
  assert.equal(quote(eva, [], '720p', 5, '9:16'), '预计 US$1.17')
  assert.match(steps.join(' '), /121 × 720 × 1280/)
  assert.equal(quote(nova, [], '4k', 5, '16:9', true), '预计 US$0.51')
  assert.match(steps.join(' '), /48,437 token/)
  for (const [resolution, minimum] of [['480p', '86,468'], ['720p', '194,400'], ['1080p', '437,400'], ['4k', '1,749,600']]) {
    quote(eva, [2], resolution)
    assert.ok(steps.some(line => line.endsWith(minimum + ' token，按最低用量估算')))
  }
  assert.equal(quote(eva, [], '720p', -1, 'adaptive'), '预计 US$0.93～6.99')
  assert.match(steps.join(' '), /下限帧数.*97 帧.*上限帧数.*721 帧/)
  assert.equal(quote(eva, [undefined]), '参考时长未知，暂无法估价')
  assert.equal(steps.length, 0)
})

test('H3 费用按总视频秒数与实际发送图片的阶梯累计', () => {
  const helpers = {}
  const source = readFileSync(require('node:path').join(__dirname, '../src/utils/h3Estimate.ts'), 'utf8')
  runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText, { exports: helpers })
  const variant = (resolution, rate) => ({
    dimensions: { resolution }, mediaPrice: { currency: 'USD', items: [
      { code: 'output_seconds', unitPrice: rate, unitQuantity: '1', start: '0', end: null },
      { code: 'input_images', unitPrice: '0', unitQuantity: '1', start: '0', end: '5' },
      { code: 'input_images', unitPrice: '0.04', unitQuantity: '1', start: '5', end: null },
    ] },
  })
  const model = { defaultParameters: { resolution: '2K', duration: 5 }, availableVariants: [variant('2K', '0.13'), variant('768P', '0.08')] }
  const quote = (refs, params = {}, seconds = {}, reading = false) => helpers.h3Estimate(model, params, refs, seconds, reading)
  const pictures = Array.from({ length: 6 }, (_, i) => ({ assetVersionId: String(i), mediaRole: 'reference_image' }))
  const clip = { assetVersionId: 'clip', mediaRole: 'reference_video' }
  assert.equal(quote([]), '预计 US$0.65')
  assert.equal(quote(pictures.slice(0, 5)), '预计 US$0.65')
  assert.equal(quote([...pictures, pictures[0]]), '预计 US$0.69')
  assert.equal(quote([...pictures, clip, clip, { assetVersionId: 'audio', mediaRole: 'reference_audio' }], { resolution: '768P', duration: 10 }, { clip: 2.5 }), '预计 US$1.00～1.08')
  const steps = []
  assert.equal(helpers.h3Estimate(model, { duration: 4 }, [clip], { clip: 4.459 }, false, steps), '预计 US$1.04～1.17')
  assert.match(steps.join(' '), /4\.459 秒.*下限时长.*8 秒.*下限合计.*1\.04 USD.*上限时长.*9 秒.*上限合计.*1\.17 USD/)
  const second = { ...clip, assetVersionId: 'second' }
  assert.equal(quote([clip, second], { duration: 10 }, { clip: 2.8, second: 3.8 }), '预计 US$1.95～2.21')
  assert.equal(quote([clip, second], { duration: 10 }, { clip: 2, second: 3 }), '预计 US$1.95')
  assert.equal(quote([clip, second], {}, { clip: 2.8 }, true), '正在读取视频时长…')
  assert.equal(quote([clip], {}, {}, true), '正在读取视频时长…')
  assert.equal(quote([clip]), '参考时长未知，暂无法估价')
  assert.equal(quote([], { resolution: '480P' }), '暂无平台报价')
})

test('GPT Image 2 预估区分两种输入、整批输出、自动质量与缺失尺寸', () => {
  function helpers(name) {
    const source = readFileSync(require('node:path').join(__dirname, '../src/utils/' + name + '.ts'), 'utf8')
    const exported = {}
    runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText,
      { exports: exported, require: () => helpers('imageSize') })
    return exported
  }
  const { image2Estimate, estimatedReferenceTokens } = helpers('image2Estimate')
  const model = { availableVariants: [{ dimensions: {}, imageTokenPrice: { currency: 'USD', perToken: { text_input: '0.000005', image_input: '0.000008', output: '0.00003' } } }] }
  const params = { aspect_ratio: '1:1', resolution: '1K', quality: 'low', n: 1 }
  const image = {width: 1024, height: 1024}
  const quote = (overrides, refs = []) => image2Estimate(model, 'test', {...params, ...overrides}, refs, false).label
  assert.equal(quote({}), '预计 US$0.0059')
  assert.equal(quote({}, [image]), '预计 US$0.0141')
  assert.equal(quote({n: 2}, [image]), '预计 US$0.0200')
  assert.equal(estimatedReferenceTokens({width: 2048, height: 1024}), 1458)
  const auto = image2Estimate(model, 'test', {...params, quality: 'auto'}, [image, image], false)
  assert.match(auto.steps.join(' '), /输入图 1.*输入图 2.*2048 token.*下限 · 低画质.*195\.108864.*196 token.*上限 · 高画质/)
  const adaptive = image2Estimate(model, 'test', {...params, aspect_ratio: 'Auto'}, [], false)
  assert.match(adaptive.steps.join(' '), /下限 · 低画质 · \d+ × \d+.*上限 · 低画质 · \d+ × \d+/)
  assert.match(quote({quality: 'auto'}), /～/)
  assert.match(quote({aspect_ratio: 'Auto'}), /～/)
  assert.match(quote({aspect_ratio: 'Custom', custom_size: '17x17'}), /规格/)
  assert.match(quote({}, [undefined]), /尺寸未知/)
})

test('必填提示词不能只写素材提及、空格或不可见字符', () => {
  const { missingPrompt } = promptHelpers()
  const content = [{ type: 'mention', referenceKey: 'a' }, { type: 'text', text: '  \n\u200b' }]
  const body = { content: [{ content }] }
  for (const mode of ['image', 'imageEdit', 'video', 'edit']) assert.match(missingPrompt(body, mode), /请填写/)
  assert.equal(missingPrompt(body, 'optional'), '')
  content.push({ type: 'text', text: '镜头拉远' })
  assert.equal(missingPrompt(body, 'video'), '')
})

test('全能参考支持先设尾帧再设首帧，继续添加参考并保持原位置和引用键', () => {
  const source = readFileSync(require('node:path').join(__dirname, '../src/utils/referenceRole.ts'), 'utf8')
  const exported = {}
  runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, { exports: exported, require: () => ({ isFrame: role => ['first_frame', 'last_frame'].includes(role) }) })
  const plan = exported.planReferenceRole
  const role = { maxCount: 1, mediaTypes: ['image'] }
  const model = { inputMethod: 'free', videoReferenceMode: { adaptiveFrameRatio: true }, referenceRules: {
    maxTotal: 6, roles: { reference_image: { ...role, maxCount: 4 }, first_frame: role, last_frame: role },
  } }
  const item = { referenceKey: '5', ordinal: 0, elementRevisionId: '13', assetVersionId: '86', mediaRole: 'reference_image' }
  const other = { ...item, ordinal: 1, referenceKey: '6', elementRevisionId: null, assetVersionId: '99' }
  const last = plan(item, 'last_frame', [item, other], model)
  const both = plan(other, 'first_frame', last, model)
  const swapped = plan(both[1], 'last_frame', both, model)
  assert.equal(swapped[0].assetVersionId, '86')
  assert.equal(swapped[0].referenceKey, '5')
  assert.equal(swapped[0].elementRevisionId, '13')
  assert.equal(swapped[0].mediaRole, 'first_frame')
  assert.equal(both[0].mediaRole, 'last_frame')
  const file = { mimeType: 'image/png', byteSize: '10000', width: 1280, height: 720 }
  const added = referenceHelpers().appendCandidate(both, { kind: 'asset', allowedMediaRoles: ['reference_image'],
    assetVersionIds: ['100'], files: { 100: file } }, 'reference_image', model)
  assert.equal(added.length, 3)
  assert.equal(added[2].assetVersionId, '100')
})
