<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AssetProjectTarget from './AssetProjectTarget.vue'
import FolderDestinationTree from './FolderDestinationTree.vue'
import DialogHeading from '@/components/shared/DialogHeading.vue'
import '@/styles/folders.css'
import { ElDialog, ElForm, ElFormItem, ElInput, ElSelect, ElOption } from 'element-plus'
import Button from '@/components/ui/Button.vue'
import { useDirectoryMove } from '@/composables/useDirectoryMove'
const props = withDefaults(
  defineProps<{
    projectId: string
    allowed: boolean
    canCreateFolder?: boolean
    canCross?: boolean
    visible?: boolean
    kind?: 'media' | 'element'
    operation?: 'move' | 'copy'
  }>(),
  { operation: 'move', kind: 'media', canCreateFolder: false, visible: true },
)
const emit = defineEmits<{ changed: [ids: string[], summary: string] }>()
const {
  targetProject, crossProject, chooseProject,
  createOpen,
  createForm,
  newFolder,
  creating,
  createUncertain,
  startCreate,
  cancelCreate,
  submitCreate,
  active,
  entry,
  entries,
  report,
  path,
  loading,
  saving,
  uncertain,
  error,
  locked,
  open,
  openMany,
  navigate,
  close,
  save,
} = useDirectoryMove(
  props.projectId,
  () => props.allowed,
  (ids, summary) => emit('changed', ids, summary),
  props.kind,
  () => props.canCreateFolder,
  () => props.visible,
  props.operation,
)
const transferAllowed = computed(() => {
  if (!props.allowed || !entries.value.length) return false
  if (props.kind === 'element') return entries.value.every(item => item.allowedActions?.includes('element:edit'))
  if (crossProject.value && !props.canCross) return false
  return props.operation === 'copy' || entries.value.every(item =>
    item.asset?.allowedActions?.includes('asset:edit') &&
    (!crossProject.value || item.asset.allowedActions.includes('asset:remove')))
})
const treeBusy = ref(false)
const browsing = ref(false)
watch([active, entry, () => props.allowed], () => { browsing.value = false })
const actionLabel = props.operation === 'copy' ? '复制' : '移动'
const sameDestination = computed(() => props.operation === 'move' && !crossProject.value && !uncertain.value &&
  entries.value.length > 0 && entries.value.every(item => item.folderId === (path.value.at(-1)?.id ?? null)))
defineExpose({ open, openMany, locked })
</script>
<template>
  <ElDialog
    append-to-body
    class="folder-destination-dialog"
    :transition="{ name: 'asset-transfer' }"
    align-center
    :model-value="active && allowed && Boolean(entry)"
    :title="`${actionLabel}到`"
    width="min(400px,94vw)"
    :show-close="!locked"
    :close-on-click-modal="!locked"
    :close-on-press-escape="!locked"
    :before-close="close"
  >
    <template #header="{ titleId, titleClass }">
      <DialogHeading :title-id="titleId" :title-class="titleClass" :title="`${actionLabel}到`" />
    </template>
    <p class="target-summary" :title="entry?.name">{{ entries.length > 1 ? `已选择 ${entries.length} 项，部分失败时保留已完成的操作` : entry?.name }}</p>
    <p v-if="report" role="status">{{ report }}</p>
    <p v-if="kind === 'media' && crossProject && operation === 'move'" class="muted">已有相同当前版本时复用该素材。若需调整它的目录，你还需要该素材的编辑权限。</p>
    <AssetProjectTarget v-if="kind === 'media' && entry && active"
      :source="projectId" :target="targetProject" :disabled="locked || createOpen"
      :operation="operation" :allow-transfer="!!canCross && (operation === 'copy' || entries.every(item => item.asset?.allowedActions?.includes('asset:remove')))"
      @choose="chooseProject" @browsing="browsing = $event" />
    <FolderDestinationTree v-if="active && allowed && entry" :key="targetProject.id" :project-id="targetProject.id" :kind="kind" :operation="operation" :path="path" :disabled="locked || createOpen" @select="navigate" @busy="treeBusy = $event" />
    <Button
      v-if="canCreateFolder && !createOpen"
      variant="ghost"
      class="destination-create-link"
      :disabled="locked || loading || browsing || treeBusy || !allowed"
      @click="startCreate"
      >＋ 新建文件夹</Button
    >
    <ElForm
      v-if="createOpen"
      ref="createForm"
      :model="newFolder"
      label-position="top"
      :disabled="locked || !canCreateFolder || !allowed"
    >
      <ElFormItem
        label="目录名称"
        prop="name"
        :rules="[{ required: true, whitespace: true, message: '请输入目录名称' }]"
      >
        <ElInput v-model="newFolder.name" maxlength="200" />
      </ElFormItem>
      <ElFormItem label="描述"
        ><ElInput v-model="newFolder.description" type="textarea" maxlength="2000"
      /></ElFormItem>
      <ElFormItem label="目录颜色"
        ><ElSelect v-model="newFolder.color">
          <ElOption
            v-for="option in [
              { value: 'slate', label: '岩灰' },
              { value: 'lime', label: '青柠' },
              { value: 'cyan', label: '青色' },
              { value: 'violet', label: '蓝紫' },
              { value: 'purple', label: '紫色' },
              { value: 'pink', label: '粉色' },
              { value: 'yellow', label: '黄色' },
            ]"
            :key="option.value"
            :value="option.value"
            :label="option.label"
          /> </ElSelect
      ></ElFormItem>
    </ElForm>
    <div v-if="createOpen">
      <p v-if="createUncertain" role="status">目录创建结果尚未确认，重试沿用原目录内容与位置。</p>
      <Button variant="ghost" :disabled="locked" @click="cancelCreate">取消新建</Button>
      <Button
        :disabled="
          creating ||
          saving ||
          uncertain ||
          !canCreateFolder ||
          !allowed ||
          (!createUncertain && !newFolder.name.trim())
        "
        @click="submitCreate"
        >{{ creating ? '创建中…' : createUncertain ? '重试确认原请求' : '创建并进入' }}</Button
      >
    </div>
    <p v-if="error" class="project-error" role="alert">{{ error }}</p>
    <p v-if="kind === 'media'" class="transfer-note">{{ crossProject
      ? operation === 'copy' ? '目标项目已有对应的当前版本时直接复用，位置不变。仅将缺少的素材复制到所选目录。' : '移动当前版本，原素材将进入来源项目回收站。'
      : '可选择项目根目录或下方的文件夹。' }}</p>
    <template #footer
      ><Button variant="ghost" :disabled="locked" @click="close">取消</Button
      ><Button
        :disabled="
          saving || creating || createOpen || createUncertain || loading || browsing || treeBusy || sameDestination || !transferAllowed
        "
        @click="transferAllowed && save()"
        >{{ saving ? `${actionLabel}中…` : uncertain ? '重试同一请求' : sameDestination ? '已在此处' : actionLabel }}</Button
      ></template
    >
  </ElDialog>
</template>

<style scoped>
.transfer-note { margin:6px 0 0; font-size:12px; line-height:18px; color:var(--muted-foreground); }
.target-summary { margin:0 0 10px; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; font-size:12px; color:var(--muted-foreground); }
.destination-search {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 12px 0;
}
.destination-search .el-input {
  flex: 1;
  min-width: 160px;
}
.destination-search .el-select {
  width: 140px;
}
</style>
