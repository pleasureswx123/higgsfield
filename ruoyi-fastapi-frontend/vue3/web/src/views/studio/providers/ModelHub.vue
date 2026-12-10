<script setup>
import { ref, watch, computed } from 'vue'
import { ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import useSettingsStore from '@/store/modules/settings'
import { useModelHub } from '@/composables/studio/useModelHub'
import { useCatalogBilling } from '@/composables/studio/useCatalogBilling'
import { usesGatewayCatalog } from '@/utils/modelHub'
import H3Pricing from '../setup/H3Pricing.vue'
import { findVideoModel, gatewayH3Pricing } from '@/utils/videoModels'
import ModelTestHistory from './ModelTestHistory.vue'
import ModelProfileEditor from '../models/ModelProfileEditor.vue'
import ModelVersionEditor from '../models/ModelVersionEditor.vue'
import ModelVersionActions from '../models/ModelVersionActions.vue'
const usageLabels = { input_tokens: '输入用量', 'input_tokens_details.text_tokens': '文本输入用量', 'input_tokens_details.image_tokens': '图片输入用量', output_tokens: '输出用量', total_tokens: '总用量', total_seconds: '视频时长', input_image_count: '输入图片数' }
const unitLabels = { token: 'Token', second: '秒', image: '张' }
function describeConditions(conditions) {
  const labels = { resolution: '分辨率', model_family: '模型系列', has_video_input: '视频输入' }
  return Object.entries(conditions).map(([key, value]) => {
    const text = Array.isArray(value) ? value.join(' / ') : typeof value === 'boolean' ? (value ? '有' : '无') : value
    return `${labels[key] || key}：${text}`
  }).join('，')
}
const testHistory = ref()
const props = defineProps({ startAdd: { type: Boolean, default: false } })
const emit = defineEmits(['configure', 'supplier'])
const router = useRouter(), settings = useSettingsStore(), editor = ref(), versionEditor = ref(), detail = ref()
const { changing, changeError, toggle, copyingKey, copyKey, connections, selected, connection, models, visible, loading, error, search, kind, can, load } = useModelHub()
const nextModel = computed(() => models.value.find(row => row.state.supported && !row.canToggle && row.state.tone !== 'success'))
const configured = computed(() => models.value.some(row => row.state.tone === 'success'))
const waiting = computed(() => models.value.filter(row => !row.state.supported && !row.versions.length).length)
const billingTarget = computed(() => detail.value && usesGatewayCatalog(connection.value) && can('model:write') && can('billing:price:read') ? detail.value : null)
const billing = useCatalogBilling(billingTarget)
const h3Quote = computed(() => {
  if (billingTarget.value?.code !== 'mm-h3' || !billing.rules.value.length) return null
  try { return gatewayH3Pricing(billing.rules.value, findVideoModel('mm-h3').resolutions) }
  catch { return null }
})
const imageProbeReady = computed(() => usesGatewayCatalog(connection.value) && detail.value?.code === 'mm-imagen2' && detail.value.kind === 'image')
watch(selected, () => { detail.value = undefined })
let openedAdd = false
watch(() => [loading.value, selected.value, editor.value], () => {
  if (props.startAdd && !openedAdd && !loading.value && selected.value && editor.value && can('model:write')) { openedAdd = true; editor.value.start(selected.value) }
})
function configure(row) {
  if (row.state.supported) emit('configure', { connection: selected.value, model: row.id })
  else detail.value = row
}
let confirming = false
async function changeAvailability(row) {
  if (changing.value || confirming) return
  confirming = true
  try {
  if (row.enabled) {
    try { await ElMessageBox.confirm(`停用 ${row.displayName} 后，不再接受新生成任务。已受理任务继续执行，配置、素材和费用保留。`, '停用模型', { confirmButtonText: '确认停用', cancelButtonText: '取消', type: 'warning' }) } catch { return }
  }
  await toggle(row)
  } finally { confirming = false }
}
async function saved() { detail.value = undefined; await load() }
</script>
<template>
  <main class="app-container model-hub">
    <header><div><h2>供应商与模型</h2><p>供应商配置一次，旗下模型分别管理。启用后，现有和新建项目自动可用。</p></div>
      <div class="actions"><el-button v-hasPermi="['system:config:list']" @click="$router.push({ path: '/system/config', query: { group: 'generation' } })">生成并发设置</el-button><el-button :loading="loading" @click="load">刷新状态</el-button><el-button text @click="settings.toggleTheme()">切换主题</el-button></div>
    </header>
    <el-alert v-if="error" :title="error" type="warning" :closable="false" show-icon />
    <el-alert v-if="changeError" :title="changeError" type="error" :closable="false" show-icon />
    <section class="supplier" v-loading="loading">
      <div><span class="muted">供应商配置</span><h3>{{ connection?.name || (connections.length ? '选择已有供应商' : '先连接你的供应商') }}</h3>
        <dl v-if="connection" class="connection-details">
          <dt>API 地址</dt><dd>{{ connection.currentVersion?.baseUrl || '尚未配置' }}</dd>
          <dt>连接状态</dt><dd>{{ connection.status === 'active' ? '已启用' : connection.status === 'disabled' ? '已停用' : '待启用' }}</dd>
          <template v-if="can('credential:read')">
            <dt>API Key</dt><dd>
              <span v-for="key in connection.configuredKeys" :key="key.versionId" class="key-summary">{{ key.maskedSuffix }}（{{ { active: '已启用', draft: '已保存，待启用', invalid: '不在有效期内' }[key.status] }}）
                <el-button v-if="connection.canCopyKey && key.status !== 'invalid'" link type="primary" :loading="copyingKey === key.versionId" :disabled="Boolean(copyingKey)" @click="copyKey(key.versionId)">复制 API Key</el-button>
              </span>
              <span v-if="!connection.configuredKeys?.length">{{ connection.configuredKeys ? '当前配置无可用密钥' : '状态尚未读取' }}</span>
            </dd>
          </template>
        </dl>
        <p v-else>{{ connections.length ? '选择供应商后，可查看旗下模型和接入进度。' : '保存供应商地址和密钥后，再添加旗下模型。' }}</p>
      </div>
      <div class="actions">
        <el-select v-if="connections.length > 1" v-model="selected" placeholder="选择供应商" @change="load"><el-option v-for="row in connections" :key="row.id" :label="row.name" :value="row.id" /></el-select>
        <el-button v-if="can('provider:write')" :type="connection ? 'default' : 'primary'" @click="emit('supplier')">{{ connection ? '供应商设置' : '配置供应商' }}</el-button>

      </div>
    </section>
    <section class="next-step"><strong>{{ loading ? '正在读取模型状态…' : error ? '请先核对上方读取提示' : !connection ? (connections.length ? '请选择要管理的供应商' : '下一步：配置供应商') : !models.length ? '下一步：添加第一个模型' : nextModel ? `下一步：确认 ${nextModel.displayName} 的配置` : waiting === models.length ? `已登记 ${waiting} 个模型，等待开发接入` : configured ? '已有模型在制作端开放' : '查看各模型的接入进度和开放状态' }}</strong>
      <p>{{ waiting && waiting === models.length ? '点击模型右侧「配置接入」可核对登记信息、查看接入进度。开发接通接口后可继续测试。' : '按顺序确认配置、预览测试请求，再决定是否启用到制作端。' }}</p>
      <el-button v-if="nextModel && can('model:write')" type="primary" @click="configure(nextModel)">继续配置 {{ nextModel.displayName }}</el-button>
    </section>
    <section>
      <header><div><h3>模型列表 <small>{{ models.length }}</small></h3><p>图片、视频模型可以共用同一个供应商，每个模型独立配置和启停。</p></div>
        <el-button v-if="can('model:write')" type="primary" :disabled="!selected || loading" @click="editor.start(selected)">新增模型</el-button></header>
      <div class="filters"><el-input v-model="search" clearable placeholder="搜索模型名称或标识" /><el-select v-model="kind" clearable placeholder="全部类型"><el-option label="图片" value="image" /><el-option label="视频" value="video" /></el-select></div>
      <el-table :data="visible" v-loading="loading" empty-text="暂无模型，点击新增模型开始接入">
        <el-table-column label="模型" min-width="180"><template #default="{ row }"><strong>{{ row.displayName }}</strong> <el-button v-if="can('model:write')" link type="primary" @click="editor.start(selected, row)">修改名称</el-button><div class="muted">{{ row.code }}</div></template></el-table-column>
        <el-table-column label="类型" width="85"><template #default="{ row }">{{ row.kind === 'image' ? '图片' : '视频' }}</template></el-table-column>
        <el-table-column label="接入进度" min-width="110"><template #default="{ row }"><el-tag :type="row.state.tone">{{ row.versions.some(v => v.status === 'published') ? '能力已发布' : row.versions.some(v => v.status === 'verified') ? '能力已验证' : row.state.supported ? '可配置接入' : '待开发接入' }}</el-tag></template></el-table-column>
        <el-table-column prop="availability" label="制作端" width="100" />
        <el-table-column label="下一步" min-width="260"><template #default="{ row }">{{ row.state.next }}</template></el-table-column>
        <el-table-column label="操作" width="300"><template #default="{ row }"><el-button link type="primary" @click="configure(row)">配置接入</el-button><el-button v-if="can('credential:read')" link type="primary" @click="testHistory.show(row, selected)">测试记录</el-button><el-button v-if="can('provider:route') && row.canToggle" link :type="row.enabled ? 'danger' : 'primary'" :loading="changing === row.id" :disabled="!!changing" @click="changeAvailability(row)">{{ row.enabled ? '停用' : '启用' }}</el-button><el-button v-if="row.state.supported" link @click="detail = row">更多操作</el-button></template></el-table-column>
      </el-table>
    </section>
    <ModelTestHistory ref="testHistory" />
    <ModelProfileEditor ref="editor" :key="selected" :supplier-name="connection?.name || ''" :live-catalog="usesGatewayCatalog(connection)" :existing="models" @saved="saved" />
    <ModelVersionEditor ref="versionEditor" @saved="saved" />
    <el-dialog :model-value="!!detail" :title="detail && !detail.state.supported ? `配置接入 · ${detail.displayName}` : detail?.displayName" width="min(760px, 95vw)" @close="detail = undefined">
      <template v-if="detail">
        <el-alert v-if="!detail.state.supported" :title="detail.state.next" type="info" :closable="false" show-icon />
        <ol v-if="!detail.state.supported" class="workflow">
          <li><strong>登记模型 · 已完成</strong><p>{{ connection?.name }} · {{ detail.displayName }} <el-button v-if="can('model:write')" link type="primary" @click="editor.start(selected, detail)">修改显示名称</el-button></p></li>
          <li><strong>确认接入配置</strong><p>开发接通接口后，管理员核对开放能力与计费规则。</p>
            <template v-if="billingTarget">
              <p v-if="billing.loading.value">正在读取供应商计费规则…</p>
              <p v-else-if="billing.error.value">{{ billing.error.value }} <el-button link @click="billing.retry">重新读取</el-button></p>
              <template v-else-if="detail.code === 'mm-h3'">
                <H3Pricing v-if="h3Quote" :quote="h3Quote" />
                <p v-else>H3 报价不完整，请核对供应商目录。 <el-button link @click="billing.retry">重新读取</el-button></p>
                <el-button v-if="h3Quote" type="primary" plain @click="emit('configure', { connection: selected, model: detail.id })">配置模型与价格</el-button>
              </template>
              <el-collapse v-else-if="billing.rules.value.length"><el-collapse-item :title="`查看供应商报价（${billing.rules.value.length} 条规则）`">
                <ul><li v-for="(rule, index) in billing.rules.value" :key="index">{{ usageLabels[rule.usage_field] || rule.usage_field }} · 每 {{ Number(rule.per).toLocaleString('zh-CN') }} {{ unitLabels[rule.unit] || rule.unit }} 计 {{ rule.price }} 美元<span v-if="rule.free_quantity">，免费额度 {{ rule.free_quantity }}</span><span v-if="rule.conditions">，适用条件 {{ describeConditions(rule.conditions) }}</span></li></ul>
                <p>以上单价由 VideoPlus 提供，平台自动读取。结算时按匹配规则和任务实际用量计算。</p>
              </el-collapse-item></el-collapse>
            </template>
          </li>
          <li><strong>{{ imageProbeReady ? '生成测试 · 单张文生图' : '生成测试 · 等待接入' }}</strong>
            <p>{{ imageProbeReady ? '先核对并保存测试价格，再预览请求。只有在预览抽屉中点击「开始测试」才会提交。' : '此模型的测试流程尚未接通。' }}</p>
            <el-button v-if="imageProbeReady && can('credential:test') && can('model:write')" type="primary" @click="emit('configure', { connection: selected, model: detail.id })">配置并预览测试请求</el-button>
            <p v-else-if="imageProbeReady">当前账号需要模型配置和凭据测试权限。</p>
            <el-button v-else disabled>预览测试请求</el-button>
          </li>
          <li><strong>启用到制作端 · {{ detail.availability }}</strong><p>验证通过后由管理员启用，员工才能选择这个模型。</p></li>
        </ol>
        <p v-else>已有能力版本和测试记录保留。停用仅针对选定版本；不会自动重新测试或修改其他模型。</p>
        <el-collapse><el-collapse-item title="维护详情（通常无需修改）">
        <el-button v-if="can('model:write')" @click="versionEditor.start(detail)">新增能力版本</el-button>
        <el-button v-if="can('billing:price:read')" @click="router.push('/studio/prices')">价格配置</el-button>
        <div v-for="version in detail.versions" :key="version.id" class="version"><strong>第 {{ version.versionNo }} 版 · {{ version.gatewayAlias }}</strong><p>{{ ({ draft: '待验证', verified: '已验证', published: '已发布', disabled: '已停用' })[version.status] || version.status }} · {{ version.region }}</p><el-button v-if="version.status === 'draft' && can('model:write')" @click="versionEditor.start(detail, version)">编辑能力</el-button><ModelVersionActions :version="version" @saved="saved" /></div>
        </el-collapse-item></el-collapse>
      </template>
    </el-dialog>
  </main>
</template>
<style scoped>
.model-hub { max-width: 1200px; margin: auto; color: var(--el-text-color-primary); }
.workflow { padding-inline-start: 24px; }
.workflow > li { padding: 6px 0; }
.connection-details { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 6px 16px; margin: 12px 0 0; }
.connection-details dt { color: var(--el-text-color-secondary); }
.connection-details dd { margin: 0; overflow-wrap: anywhere; }
.key-summary { display: block; }
header, .supplier, .actions, .filters { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
header { margin-bottom: 20px; } h2, h3 { margin: 0 0 8px; } p, .muted { color: var(--el-text-color-secondary); line-height: 1.7; } p { margin: 6px 0; }
.supplier, .next-step { padding: 24px; margin-bottom: 24px; border: 1px solid var(--el-border-color-light); border-radius: 12px; background: var(--el-bg-color); }
.next-step { background: var(--el-fill-color-light); } .filters { justify-content: flex-start; margin-bottom: 16px; } .filters .el-input { max-width: 320px; } .el-select { width: 180px; } .version { border-top: 1px solid var(--el-border-color-light); margin-top: 20px; padding-top: 16px; }
small { color: var(--el-text-color-secondary); } @media(max-width:700px) { .supplier { padding: 16px; } .filters .el-input { max-width: 100%; } }
</style>
