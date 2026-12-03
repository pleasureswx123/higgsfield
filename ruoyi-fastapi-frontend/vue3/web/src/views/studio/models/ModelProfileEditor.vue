<script setup>
import { computed } from 'vue'
import { catalogChoice } from '@/utils/modelHub'
import { useModelProfileEditor } from '@/composables/studio/useModelProfileEditor'
import { videoModels } from '@/utils/videoModels'
const props = defineProps({ supplierName: { type: String, default: '' }, liveCatalog: Boolean, existing: { type: Array, default: () => [] } })
const emit = defineEmits(['saved'])
const { editingId, canWrite, open, pending, error, formRef, form, start, close, submit, catalog, catalogLoading, catalogError, loadCatalog } =
  useModelProfileEditor(() => emit('saved'), () => props.liveCatalog)
const choices = computed(() => catalog.value.map(alias => catalogChoice(alias, props.existing)))
function selectCatalog(alias) {
  const choice = choices.value.find(item => item.alias === alias)
  if (choice && !choice.added) Object.assign(form, { code: choice.code, displayName: alias, kind: choice.kind })
}
defineExpose({ start })
const rules = {
  connectionId: [
    {
      required: true,
      validator: (_rule, value, callback) =>
        callback(
          /^[1-9]\d{0,18}$/.test(value) && BigInt(value) <= 9223372036854775807n
            ? undefined
            : new Error('请输入有效的供应商连接ID')
        ),
      trigger: 'blur',
    },
  ],
  code: [
    {
      required: true,
      pattern: /^[a-z][a-z0-9_-]{0,99}$/,
      message: '稳定码以小写字母开头，仅含小写字母、数字、下划线和短横线，最多100字符',
      trigger: 'blur',
    },
  ],
  displayName: [
    {
      required: true,
      validator: (_rule, value, callback) =>
        callback(
          value.trim() && value.length <= 200 && !/[\u0000-\u001f]/.test(value)
            ? undefined
            : new Error('请输入模型名称，最多200字符且不含控制字符')
        ),
      trigger: 'blur',
    },
  ],
  kind: [{ required: true, message: '请选择模型类型', trigger: 'change' }],
}
</script>
<template>
  <el-dialog
    :model-value="open"
    :title="editingId ? '修改名称' : '新增模型'"
    width="min(580px, 95vw)"
    :show-close="!pending"
    :close-on-click-modal="!pending"
    :close-on-press-escape="!pending"
    @close="close"
    destroy-on-close
  >
    <p v-if="!editingId">
      模型使用当前供应商的连接与密钥。保存后返回列表继续配置；仅登记不会生成图片、视频或产生供应商费用。
    </p>
    <el-form
      ref="formRef"
      :model="form"
      :rules="rules"
      label-position="top"
      :disabled="pending"
    >
      <p v-if="supplierName">供应商：{{ supplierName }}。沿用已有密钥，无需重新填写。</p>
      <template v-if="!editingId">
      <el-form-item v-if="liveCatalog" label="选择模型" prop="code">
        <el-select :model-value="choices.find(item => item.code === form.code)?.alias" filterable :loading="catalogLoading" :disabled="catalogLoading || !!catalogError" placeholder="选择供应商模型" no-data-text="供应商目录为空" @change="selectCatalog">
          <el-option v-for="item in choices" :key="item.alias" :value="item.alias" :label="item.alias" :disabled="item.added">
            {{ item.alias }} · {{ item.added ? '已添加' : '待适配' }}
          </el-option>
        </el-select>
        <template v-if="catalogError"><el-alert :title="catalogError" type="error" :closable="false" /><el-button @click="loadCatalog">重新读取目录</el-button></template>
      </el-form-item>
      <el-form-item v-else-if="supplierName" label="选择模型" prop="code">
        <el-select :model-value="form.code || undefined" placeholder="选择要添加的图片或视频模型" @change="code => { const model = videoModels.find(item => item.code === code); Object.assign(form, { code, displayName: model?.alias || 'mm-imagen2', kind: model ? 'video' : 'image' }) }">
          <el-option label="mm-imagen2 · 图片生成与编辑" value="mm-imagen2" />
          <el-option v-for="model in videoModels" :key="model.alias" :label="`${model.name}（${model.alias}）`" :value="model.code" />
        </el-select>
      </el-form-item>
      <p v-if="liveCatalog">登记后需完成新版接口适配和验证，才能在制作端启用。</p>
      <p v-else-if="supplierName">下一步确认价格、手动测试并启用。保存模型不会自动发起付费生成，已有图片模型保持可用。</p>
      <el-form-item
        v-if="!supplierName"
        label="供应商连接ID"
        prop="connectionId"
        ><el-input v-model="form.connectionId"
      /></el-form-item>
      <el-form-item
        v-if="!supplierName"
        label="模型标识"
        prop="code"
        ><el-input
          v-model="form.code"
          maxlength="100"
          placeholder="例如 image-model-a"
      /></el-form-item>
      </template>
      <el-form-item
        label="显示名称"
        prop="displayName"
        ><el-input
          v-model="form.displayName"
          maxlength="200"
      /></el-form-item>
      <el-form-item
        v-if="!editingId && (!supplierName || (liveCatalog && form.code && !choices.find(item => item.code === form.code)?.kind))"
        label="模型类型"
        prop="kind"
        ><el-radio-group v-model="form.kind"
          ><el-radio value="image">图片</el-radio
          ><el-radio value="video">视频</el-radio></el-radio-group
        ></el-form-item
      >
    </el-form>
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      :closable="false"
    />
    <template #footer
      ><el-button
        :disabled="pending"
        @click="close"
        >取消</el-button
      ><el-button
        type="primary"
        :disabled="!canWrite || (!editingId && liveCatalog && (!form.code || !form.kind || catalogLoading || !!catalogError))"
        :loading="pending"
        @click="submit"
        >{{ editingId ? '保存名称' : '保存模型' }}</el-button
      ></template
    >
  </el-dialog>
</template>
<style scoped>
p {
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}
</style>
