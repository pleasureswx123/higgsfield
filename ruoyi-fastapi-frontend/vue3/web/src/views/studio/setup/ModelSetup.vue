<script setup>
import { computed, watch, ref } from 'vue'
import H3Pricing from './H3Pricing.vue'
import ModelMaterialLimits from './ModelMaterialLimits.vue'
import { supportsGatewayModel } from '@/utils/videoModels'
import TestEvidence from './TestEvidence.vue'
import TestProgress from './TestProgress.vue'
import { modelPriceSources } from '@/utils/modelPriceSources'
import { useModelSetup } from '@/composables/studio/useModelSetup'
import useSettingsStore from '@/store/modules/settings'
const emit = defineEmits(['advanced', 'busy'])
const settings = useSettingsStore()
const testRuntimeReady = ref(false)
const testEvidence = ref()
const props = defineProps({ initialConnection: { type: String, default: '' }, initialModel: { type: String, default: '' } })
const state = useModelSetup(props)
const { step, pending, error, progress, uncertain, loaded, connectionSaved, missing, connections, accounts, credentials, sources, centers,
  modelVersions, platformEnabled, selection, form, connection, account, credentialVersion,
  modelVersion, modelName, isVideo, videoPreset, test, enabled, priceReady, priceSaved, changePriceVersion, next, back, retry, startTest, refreshTest, changeConnection, changeAccount } = state
watch(() => pending.value || uncertain.value, value => emit('busy', value), { immediate: true })
const titles = ['确认供应商', '确认能力和价格', '预览并测试', '启用到制作端']
const reviewingActivation = ref(false)
const currentStep = computed(() => step.value === 2 && (reviewingActivation.value || platformEnabled.value) ? 3 : step.value)
watch(step, () => { reviewingActivation.value = false })
const testText = computed(() => test.value?.state === 'passed' ? '测试通过' :
  test.value?.state === 'pending' ? (test.value.progress?.stage === 'archiving' || test.value.progress?.stage === 'archive_retry' ? '视频已生成，正在保存结果' : '正在执行生成测试，请等待结果') : test.value?.result?.issue === 'QUEUE_BLOCKED' ? '测试未发送，请查看占位记录' :
  test.value?.result?.issue === 'QUEUE_CANCELLED' ? '排队测试已撤回' : test.value ? '测试未通过，需要核查' : '尚未测试')
const nativeGateway = computed(() => connection.value?.currentVersion?.baseUrl?.replace(/\/+$/, '') === 'https://mode-gw.videoplus.cc/gw')
const backgroundOptions = computed(() => modelVersion.value?.capabilities?.parametersSchema?.properties?.background?.enum)
const backgroundDraft = computed(() => modelVersions.value.find(row => row.status === 'draft' &&
  row.capabilities?.parametersSchema?.properties?.background?.enum?.includes('transparent')))
watch(backgroundOptions, options => {
  if (!options?.length) delete form.imageTest.background
  else if (!options.includes(form.imageTest.background))
    form.imageTest.background = modelVersion.value.capabilities.defaultParameters.background ?? options[0]
}, { immediate: true })
const imagePriceRows = computed(() => {
  const split = form.imageInputPrice !== null
  const rows = [{ label: split ? '文本输入' : '输入', price: form.inputPrice }]
  if (split) rows.push({ label: '图片输入', price: form.imageInputPrice })
  rows.push({ label: '输出', price: form.outputPrice })
  return rows
})
const probeFields = computed(() => {
  const fields = modelVersion.value?.capabilities?.parametersSchema?.properties ?? {}
  return [
  { key: 'ratio', label: '测试比例', options: fields.aspect_ratio?.enum ?? ['1:1', '16:9', '9:16'] },
  { key: 'resolution', label: '测试分辨率', options: fields.resolution?.enum ?? ['1K', '2K', '4K'] },
  { key: 'quality', label: '测试画质', options: fields.quality?.enum ?? ['auto', 'low', 'medium', 'high'] },
  { key: 'format', label: '测试图片格式', options: fields.output_format?.enum ?? ['png', 'jpeg', 'webp'] },
  ].filter(field => field.key !== 'resolution' || !['Auto', 'Custom'].includes(form.imageTest.ratio))
})
const readyToEnable = computed(() => (!nativeGateway.value || supportsGatewayModel(modelName.value)) && (enabled.value || (test.value?.state === 'passed' && test.value?.result?.modelVerified)))
const availableSources = computed(() => modelPriceSources(sources.value, modelVersion.value?.gatewayAlias || modelName.value))
const source = computed(() => availableSources.value.find(row => row.id === selection.source))
const videoPrices = computed(() => form.videoPrices)
const buttons = computed(() => ['保存连接并继续', enabled.value ? '保存价格并生效' : '保存配置，进入测试', '下一步：确认开放范围', platformEnabled.value ? '制作端已启用' : '启用到制作端'][currentStep.value])
function advance() {
  if (currentStep.value === 2) reviewingActivation.value = true
  else next()
}
function previous() {
  if (reviewingActivation.value) reviewingActivation.value = false
  else back()
}
const preparingRetest = ref(false)
function prepareTest(retest = false) {
  if (pending.value || uncertain.value || test.value?.state === 'pending') return
  preparingRetest.value = retest
  testEvidence.value?.prepare()
}
async function submitPreparedTest() {
  if (pending.value || uncertain.value || test.value?.state === 'pending') return
  await (preparingRetest.value ? state.retest() : startTest())
}
const beginTest = () => prepareTest(false)
const confirmRetest = () => prepareTest(true)
</script>

<template>
  <div class="app-container setup-page">
    <header class="setup-heading">
      <div><h2>配置 {{ modelName }}</h2><p>复用供应商配置，确认这个模型的能力、价格和启用状态。</p></div>
      <div class="setup-actions">

        <el-button v-if="enabled && step !== 2" :disabled="pending || uncertain" @click="step = 2">生成测试</el-button>
        <el-button text @click="settings.toggleTheme()">切换主题</el-button>
      </div>
    </header>
    <el-alert v-if="missing.length" type="warning" :closable="false" show-icon
      :title="`当前账号还缺少：${missing.join('、')}`"
      description="请由系统管理员补齐对应权限后重新登录。已保存配置不会丢失。" />
    <el-steps :active="platformEnabled ? 4 : currentStep" finish-status="success" align-center class="setup-steps">
      <el-step v-for="title in titles" :key="title" :title="title" />
    </el-steps>
    <section class="setup-body" v-loading="pending" :element-loading-text="progress || '正在读取配置'">
      <h3>{{ titles[currentStep] }}</h3>
      <el-form label-position="top" :disabled="pending || uncertain || missing.length > 0 || (step === 0 && connectionSaved)" @submit.prevent>
        <template v-if="step === 0">
          <el-form-item label="供应商连接">
            <el-select v-model="selection.connection" @change="changeConnection" placeholder="选择已有连接或新建" filterable>
              <el-option label="＋ 新建供应商连接" value="" />
              <el-option v-for="row in connections" :key="row.id" :value="row.id" :label="`${row.name} · ${row.environment === 'test' ? '测试' : '正式'}`" />
            </el-select>
          </el-form-item>
          <template v-if="!selection.connection">
            <div class="setup-grid">
              <el-form-item label="连接名称"><el-input v-model="form.name" maxlength="200" /></el-form-item>
              <el-form-item label="使用环境"><el-radio-group v-model="form.environment"><el-radio value="test">测试</el-radio><el-radio value="production">正式</el-radio></el-radio-group></el-form-item>
            </div>
            <el-form-item label="供应商 API 基础地址"><el-input v-model="form.baseUrl" placeholder="http://llm-gw.videoplus.cc/" /></el-form-item>
            <p class="setup-hint">已预填 VideoPlus MM 的地址、业务标识和超时。测试环境也可能产生供应商费用。</p>
          </template>
          <p v-else class="setup-note">复用已有连接：{{ connection?.currentVersion?.baseUrl }}。不会改动其地址和超时。</p>
          <el-form-item v-if="selection.connection" label="采购账号">
            <el-select v-model="selection.account" @change="changeAccount" filterable placeholder="选择已有账号或登记">
              <el-option label="＋ 登记采购账号" value="" />
              <el-option v-for="row in accounts" :key="row.id" :value="row.id" :label="`${row.accountCode} · ${row.region}`" />
            </el-select>
          </el-form-item>
          <div v-if="!selection.account" class="setup-grid">
            <el-form-item label="采购账号名称"><el-input v-model="form.accountCode" maxlength="100" /></el-form-item>
            <el-form-item label="供应商侧项目标识"><el-input v-model="form.upstreamProject" placeholder="供应商提供的项目标识" maxlength="100" /></el-form-item>
            <el-form-item label="区域标识"><el-input v-model="form.region" placeholder="default" maxlength="32" /></el-form-item>
          </div>
          <el-form-item v-if="credentials.length" label="API 密钥">
            <el-select v-model="selection.credential" filterable>
              <el-option v-for="row in credentials" :key="row.id" :value="row.id" :label="`${row.name} · 已保存`" />
              <el-option label="＋ 登记新密钥" value="" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="!selection.credential" label="API Key">
            <el-input v-model="form.apiKey" type="password" show-password autocomplete="new-password" placeholder="粘贴供应商密钥，不含 Bearer 前缀" />
          </el-form-item>
          <p class="setup-hint">保存后密钥不回显；已有密钥无需重新输入。责任人自动记录为当前管理员。</p>
        </template>

        <template v-else-if="step === 1">
          <div class="setup-model"><strong>{{ modelName === 'mm-h3' ? videoPreset.name : modelName }}</strong><span>{{ modelName === 'mm-h3' ? '文生视频 · 首尾帧生视频 · 参考生成' : nativeGateway && isVideo ? (videoPreset.market === 'nova' ? 'M-Seedance 国内站 · 视频生成' : 'M-Seedance 国际站 · 视频生成') : isVideo ? '视频生成 · 支持普通参考图、虚拟人物与参考视频' : '图片生成与编辑 · 底层 gpt-image-2' }}</span></div>
          <p v-if="!modelVersions.length" class="setup-note">确认价格后自动保存模型参数配置，无需填写版本号。</p>
          <el-form-item v-else label="模型能力版本">
            <el-select v-model="selection.version" :disabled="pending || uncertain" @change="changePriceVersion" placeholder="选择现有版本">
              <el-option v-for="row in modelVersions" :key="row.id" :value="row.id" :label="`第 ${row.versionNo} 版 · ${row.region} · ${row.status === 'published' ? '已发布' : row.status === 'verified' ? '已验证' : '待验证'}`" />
            </el-select>
          </el-form-item>
          <p class="setup-note">{{ modelName === 'mm-h3' ? '输出分辨率支持 768P 和 2K，每次生成 1 个视频，时长可选 4～15 秒（整数）。' : nativeGateway && isVideo ? '火山方舟 Seedance 2.5 标准版支持 480p、720p、1080p、4K，时长可选自动或 4～30 秒。按实际总 Token 及供应商美元报价结算。' : isVideo ? `支持 ${videoPreset.resolutions.join(' / ')}，4～15 秒或自动时长，每次生成一个视频。按分辨率及是否输入视频匹配价格，人民币基准价除以填写的汇率后按实际输出 Token 结算。` : '员工可按当前版本选择比例、分辨率、画质、生成张数和文件格式。自由创作可添加参考图；编辑已有图片时请选择「图片编辑」。' }}</p>
          <p v-if="!isVideo && modelVersion?.capabilities" class="setup-hint">
            当前版本每次最多生成 {{ modelVersion.capabilities.parametersSchema.properties.n?.maximum ?? 1 }} 张，
            最多使用 {{ modelVersion.capabilities.referenceRules.maxTotal }} 张参考图。
            输出格式：{{ modelVersion.capabilities.parametersSchema.properties.output_format?.enum?.join(' / ') || '默认' }}。
          </p>
          <template v-if="nativeGateway && modelName === 'mm-imagen2' && modelVersion">
            <p v-if="backgroundOptions?.includes('transparent')" class="setup-hint">
              支持透明背景（PNG、WebP）。{{ modelVersion.status === 'published' ? '制作端可在「输出设置」中选择背景。' : '测试通过并启用后，制作端可在「输出设置」中选择背景。' }}
            </p>
            <template v-else-if="!backgroundOptions && modelVersion.status === 'published'">
              <p v-if="backgroundDraft" class="setup-hint">已有透明背景草稿，请选择第 {{ backgroundDraft.versionNo }} 版继续配置。</p>
              <div v-else>
                <el-button :disabled="pending || uncertain" @click="state.createBackgroundDraft">创建透明背景草稿</el-button>
                <p class="setup-hint">沿用当前版本的尺寸、张数和参考图限制。创建草稿不会发起生成，原版本继续可用。</p>
              </div>
            </template>
          </template>
          <ModelMaterialLimits :model="modelName" />
          <template v-if="nativeGateway && !isVideo && modelVersion?.status === 'draft'">
            <el-checkbox v-model="form.extendImageCapabilities">为当前草稿配置自定义尺寸、背景和生成张数</el-checkbox>
            <el-form-item v-if="form.extendImageCapabilities" label="每次最多生成"><el-input-number v-model="form.imageMax" :min="1" :max="10" /> 张</el-form-item>
          </template>
          <el-form-item v-if="videoPrices.length && !nativeGateway" label="换算汇率（1 USD = 多少 CNY）">
            <el-input v-model="form.exchangeRate" inputmode="decimal" placeholder="例如 6.69" aria-label="美元兑人民币汇率" />
          </el-form-item>
          <p v-if="videoPrices.length" class="setup-hint pricing-heading">
            <span>{{ nativeGateway ? '供应商目录报价，单位为美元 / 百万总 Token。' : '下方价格可直接修改，单位为人民币 / 百万输出 Token，系统按上方汇率换算为美元结算。' }}</span>
            <el-link href="https://docs.volcengine.com/docs/ark/model-pricing?lang=zh" target="_blank" rel="noopener noreferrer" type="primary">火山方舟官方定价 ↗</el-link>
          </p>
          <el-table v-if="videoPrices.length" :data="videoPrices">
            <el-table-column prop="resolution" label="分辨率"><template #default="{ row }">{{ row.resolution === '4k' ? '4K' : row.resolution }}</template></el-table-column>
            <el-table-column :label="nativeGateway ? '含参考视频（USD）' : '含参考视频（CNY / 百万输出 Token）'"><template #default="{ row }"><span v-if="nativeGateway">{{ row.withVideo }}</span><el-input v-else v-model="row.withVideo" inputmode="decimal" :aria-label="`${row.resolution} 含参考视频价格`" /></template></el-table-column>
            <el-table-column :label="nativeGateway ? '无参考视频（USD）' : '无参考视频（CNY / 百万输出 Token）'"><template #default="{ row }"><span v-if="nativeGateway">{{ row.withoutVideo }}</span><el-input v-else v-model="row.withoutVideo" inputmode="decimal" :aria-label="`${row.resolution} 无参考视频价格`" /></template></el-table-column>
          </el-table>
          <H3Pricing v-if="modelName === 'mm-h3' && form.h3Quote" :quote="form.h3Quote" />
          <p v-if="!isVideo" class="setup-hint pricing-heading">
            <span>{{ nativeGateway ? 'VideoPlus 模型列表报价，按实际 Token 用量计费。' : '图片输入与输出单价' }}</span>
            <el-link href="https://developers.openai.com/api/docs/pricing" target="_blank" rel="noopener noreferrer" type="primary">OpenAI 官方定价 ↗</el-link>
          </p>
          <el-table v-if="!isVideo && nativeGateway" :data="imagePriceRows" aria-label="GPT Image 2 供应商报价">
            <el-table-column prop="label" label="计费项" />
            <el-table-column prop="price" label="单价（USD / 百万 Token）" align="right" />
          </el-table>
          <div v-else-if="!isVideo" class="setup-grid">
            <el-form-item :label="form.imageInputPrice === null ? '输入单价（USD / 百万 Token）' : '文本输入（USD / 百万 Token）'"><el-input v-model="form.inputPrice" /></el-form-item>
            <el-form-item v-if="form.imageInputPrice !== null" label="图片输入（USD / 百万 Token）"><el-input v-model="form.imageInputPrice" /></el-form-item>
            <el-form-item label="输出单价（USD / 百万 Token）"><el-input v-model="form.outputPrice" /></el-form-item>
          </div>
          <p class="setup-hint">项目与采购同价，分别记录 USD；不配置预算、不预占。未启用的模型先保存价格草稿；已启用的模型保存后立即同步生效，无需重新付费测试。历史费用与已提交任务仍用原价格。</p>
          <el-form-item v-if="!isVideo && !nativeGateway" label="供应商价格依据">
            <el-select v-model="selection.source" filterable :disabled="priceReady" placeholder="选择当前模型的价格依据">
              <el-option label="填写新的确认依据" value="" />
              <el-option v-for="row in availableSources" :key="row.id" :value="row.id" :label="row.label" />
            </el-select>
          </el-form-item>
          <p v-if="!isVideo && !nativeGateway && source" class="setup-evidence">{{ source.description }}</p>
          <el-input v-else-if="!isVideo && !nativeGateway" v-model="form.priceEvidence" :disabled="priceReady" type="textarea" :rows="4" placeholder="填写供应商确认价格的依据" />
        </template>

        <template v-else-if="currentStep === 2">
          <div class="test-overview">
            <div><span class="test-eyebrow">{{ isVideo ? '视频模型' : '图片模型' }}</span><h2>{{ modelName }}</h2><p>{{ account?.accountCode }} · USD 按实际用量计费</p></div>
            <el-tag :type="readyToEnable ? 'success' : 'info'" effect="plain">{{ platformEnabled ? '全平台已启用' : enabled ? '模型已就绪' : readyToEnable ? '测试已通过' : '待验证' }}</el-tag>
          </div>
          <TestEvidence ref="testEvidence" hide-entry :submission-error="error" :submitting="pending" :submission-uncertain="uncertain" @start="submitPreparedTest" :test-id="test?.id || ''" :kind="isVideo ? 'video' : 'image'"
            :credential-version-id="credentialVersion?.id || ''" :model-version-id="modelVersion?.id || ''"
            :image-test="nativeGateway && !isVideo ? form.imageTest : undefined" :cost-center-id="selection.center" @ready="testRuntimeReady = $event" />
          <section class="test-workspace">
            <div class="test-section-heading"><h4>生成测试 <span v-if="enabled" class="optional-label">可选</span></h4><span class="service-status" :class="{ ready: testRuntimeReady }"><i></i>{{ testRuntimeReady ? '测试服务就绪' : '测试服务暂未就绪' }}</span></div>
            <p class="test-description">{{ enabled ? '需要验证生成效果或费用记录时，可发起一次新测试。' : '先完成一次生成测试，再启用模型。' }}{{ isVideo ? '可先预览创建和查询请求。开始测试后，后台创建一次任务，再自动轮询结果。' : '点击后先预览请求。' }}</p>
            <div v-if="test && test.state !== 'pending'" class="last-test"><span>最近一次测试</span><el-tag size="small" :type="test.state === 'passed' ? 'success' : 'warning'" effect="plain">{{ test.state === 'passed' ? '通过' : '未通过' }}</el-tag><span v-if="test.state === 'failed'">请从模型列表的“测试记录”查看原因。</span></div>
            <TestProgress v-if="test?.state === 'pending'" :message="test.progress?.message || (test.providerCallId ? '后台已开始执行测试…' : '测试已登记，等待后台执行…')" />
            <el-collapse v-if="nativeGateway && !isVideo" class="image-test-settings">
              <el-collapse-item name="parameters">
                <template #title>测试参数 · {{ form.imageTest.operation === 'edit' ? '图片编辑' : '文生图' }}</template>
                <div class="image-test-grid">
                  <el-form-item label="测试方式"><el-radio-group v-model="form.imageTest.operation" :disabled="pending || uncertain || test?.state === 'pending'">
                    <el-radio-button value="generate">文生图</el-radio-button><el-radio-button value="edit">图片编辑</el-radio-button>
                  </el-radio-group></el-form-item>
                  <p v-if="form.imageTest.operation === 'edit'" class="setup-hint image-test-wide">请求会附带一张白底蓝色方块图。完成后请在结果中核对方块是否变红。</p>
                  <el-form-item class="image-test-wide" label="测试提示词"><el-input v-model="form.imageTest.prompt" type="textarea" maxlength="32000" :rows="2" placeholder="留空使用当前测试方式的示例提示词" :disabled="pending || uncertain || test?.state === 'pending'" /></el-form-item>
                  <el-form-item v-for="field in probeFields" :key="field.key" :label="field.label">
                    <el-select v-model="form.imageTest[field.key]" :disabled="pending || uncertain || test?.state === 'pending'">
                      <el-option v-for="option in field.options" :key="option" :value="option" :label="option" :disabled="field.key === 'format' && option === 'jpeg' && form.imageTest.background === 'transparent'" />
                    </el-select>
                  </el-form-item>
                  <el-form-item v-if="form.imageTest.ratio === 'Custom'" label="宽高像素"><el-input v-model="form.imageTest.customSize" maxlength="12" placeholder="1536x864" :disabled="pending || uncertain || test?.state === 'pending'" /></el-form-item>
                  <el-form-item v-if="modelVersion?.capabilities?.parametersSchema?.properties?.moderation?.enum?.length > 1" label="内容审核">
                    <el-select v-model="form.imageTest.moderation" :disabled="pending || uncertain || test?.state === 'pending'">
                      <el-option v-for="v in modelVersion.capabilities.parametersSchema.properties.moderation.enum" :key="v" :value="v" :label="v === 'auto' ? '自动' : '较宽松'" />
                    </el-select>
                  </el-form-item>
                  <el-form-item v-if="modelVersion?.capabilities?.parametersSchema?.properties?.background" label="背景">
                    <el-select v-model="form.imageTest.background" :disabled="pending || uncertain || test?.state === 'pending'">
                      <el-option v-for="v in modelVersion.capabilities.parametersSchema.properties.background.enum" :key="v" :value="v" :label="({auto:'自动', opaque:'不透明', transparent:'透明'})[v]" :disabled="v === 'transparent' && form.imageTest.format === 'jpeg'" />
                    </el-select>
                  </el-form-item>
                  <p v-if="backgroundOptions?.includes('transparent')" class="setup-hint image-test-wide">
                    {{ form.imageTest.format === 'jpeg' ? '如需透明背景，请先选择 PNG 或 WebP。' : form.imageTest.background === 'transparent' ? '透明背景不支持 JPEG。请在测试后检查原图是否有透明区域。' : '透明背景支持 PNG 和 WebP。' }}
                  </p>
                  <el-form-item v-if="['webp','jpeg'].includes(form.imageTest.format)" label="压缩质量"><el-input-number v-model="form.imageTest.compression" :disabled="pending || uncertain || test?.state === 'pending'" :min="0" :max="100" /></el-form-item>
                </div>
              </el-collapse-item>
            </el-collapse>
            <div class="test-controls">
              <el-form-item label="测试费用归属"><el-select v-model="selection.center" :disabled="test?.state === 'pending'" placeholder="选择费用归属"><el-option v-for="row in centers" :key="row.id" :value="row.id" :label="row.name" /></el-select></el-form-item>
              <el-button v-if="test?.state !== 'pending'" :type="enabled ? 'default' : 'primary'" :disabled="!selection.center || pending || uncertain" @click="test ? confirmRetest() : beginTest()">{{ test ? '预览重新测试请求' : '预览测试请求' }}</el-button>
              <el-button v-if="test" text @click="testEvidence?.show()">查看本次测试</el-button>
              <el-button v-if="test?.state === 'pending'" text :disabled="pending" @click="refreshTest">刷新状态</el-button>
            </div>
          </section>
          <p class="activation-note">{{ nativeGateway ? '测试通过后由管理员启用；请求和结果可在测试记录中查看。' : platformEnabled ? '现有和新建项目均可使用，项目权限保持不变。' : readyToEnable ? '模型已具备启用条件，可直接完成全平台启用。' : '测试通过后可进入下一步，核对员工开放范围。' }}</p>
        </template>
        <template v-if="currentStep === 3">
          <p class="setup-note">{{ platformEnabled ? '员工可以在制作端选择该模型。' : '点击下方「启用到制作端」后，有项目权限的员工即可在现有和新建项目中选择这个模型。' }}</p>
          <p>{{ modelName }} · {{ isVideo ? '视频创作' : '图片创作' }}</p>
          <p>后续可在模型列表停用，已受理任务仍可查看结果。</p>
        </template>
      </el-form>
      <p v-if="priceSaved" class="saved-note">✓ 价格已保存并同步生效</p>
      <el-alert v-if="error" class="setup-error" :title="error" type="error" :closable="false" show-icon />
      <el-button v-if="error && !uncertain && !missing.length" :loading="pending" @click="retry">重试当前步骤</el-button>
      <div v-if="uncertain" class="setup-retry">
        <p>有一步尚未确认成功。已完成的步骤保留，确认原请求不会重新创建付费测试。</p>
        <el-button :loading="pending" @click="retry">确认原请求并继续</el-button>
      </div>
      <footer class="setup-footer">
        <el-button v-if="step > 0 && !platformEnabled" :disabled="pending || uncertain" @click="previous">上一步</el-button>
        <el-button type="primary" :loading="pending" :disabled="platformEnabled || !loaded || uncertain || missing.length > 0 || (step === 2 && !readyToEnable)" @click="advance">{{ buttons }}</el-button>
      </footer>
    </section>
    <p class="setup-bottom">已登记的供应商、密钥、价格和测试记录会复用。需要调整历史配置时，返回模型列表，打开该模型的“更多操作”。</p>
  </div>
</template>

<style scoped>
.test-overview { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding-bottom: 24px; border-bottom: 1px solid var(--el-border-color-lighter); }
.test-eyebrow { font-size: 12px; color: var(--el-text-color-secondary); }
.test-overview h2 { margin: 8px 0; font-size: 24px; font-weight: 600; }
.test-overview p, .test-description { color: var(--el-text-color-secondary); font-size: 14px; line-height: 1.7; margin: 0; }
.test-workspace { padding: 24px 0 8px; }
.test-section-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; margin-bottom: 12px; }
.test-section-heading h4 { margin: 0; font-size: 16px; }
.optional-label { margin-left: 8px; font-size: 12px; font-weight: 400; color: var(--el-text-color-secondary); }
.service-status { display: inline-flex; align-items: center; gap: 6px; color: var(--el-text-color-secondary); font-size: 12px; }
.service-status i { width: 6px; height: 6px; border-radius: 50%; background: var(--el-text-color-placeholder); }
.service-status.ready i { background: var(--el-color-success); }
.last-test { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-top: 16px; font-size: 13px; color: var(--el-text-color-secondary); }
.image-test-settings { margin-top: 16px; }
.image-test-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(190px, 100%), 1fr)); gap: 12px 16px; }
.image-test-grid .el-form-item, .image-test-grid p { min-width: 0; margin: 0; }
.image-test-wide { grid-column: 1 / -1; }
.test-controls { display: flex; align-items: flex-end; flex-wrap: wrap; gap: 12px; margin-top: 24px; }
.test-controls .el-form-item { width: 260px; max-width: 100%; margin-bottom: 0; }
.test-controls .el-button + .el-button { margin-left: 0; }
.activation-note, .saved-note { color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.6; margin: 20px 0 0; }

.setup-page { color: var(--el-text-color-primary); max-width: 1080px; margin: 0 auto; }
.setup-heading, .setup-actions, .setup-footer { display: flex; align-items: center; gap: 12px; }
.setup-heading { justify-content: space-between; flex-wrap: wrap; margin-bottom: 24px; }
.setup-heading h2 { margin: 0 0 8px; font-size: 24px; }
.setup-heading p, .setup-hint, .setup-bottom { color: var(--el-text-color-secondary); line-height: 1.7; }
.pricing-heading { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px 12px; }
.setup-steps { margin: 24px 0 32px; }
.setup-body { background: var(--el-bg-color); border: 1px solid var(--el-border-color-light); border-radius: 12px; padding: 28px; }
.setup-body h3 { margin-top: 0; margin-bottom: 24px; }
.setup-body :deep(.el-select) { width: 100%; }
.setup-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 24px; }
.setup-model { display: flex; flex-direction: column; gap: 8px; background: var(--el-fill-color-light); padding: 20px; border-radius: 8px; margin-bottom: 24px; }
.setup-model strong { font-size: 20px; }
.setup-model span { color: var(--el-text-color-secondary); }
.setup-note, .setup-evidence { padding: 16px; background: var(--el-fill-color-light); border-radius: 8px; line-height: 1.8; overflow-wrap: anywhere; }
.setup-evidence { white-space: pre-wrap; max-height: 260px; overflow: auto; }
.setup-footer { border-top: 1px solid var(--el-border-color-light); padding-top: 20px; margin-top: 28px; justify-content: flex-end; }
.setup-error, .setup-retry, .project-selector { margin-top: 20px; }
.setup-body :deep(.el-alert) { margin-bottom: 18px; }
.setup-bottom { text-align: center; font-size: 13px; }
@media (max-width: 700px) { .setup-grid { grid-template-columns: 1fr; } .setup-body { padding: 18px; } .setup-steps :deep(.el-step__title) { font-size: 13px; } }
</style>
