<script setup lang="ts">
import { useElementNameSuggestions } from '@/composables/useElementNameSuggestions'
import { studioMessage } from '@/utils/studioMessage'
import '@/styles/elements.css'
import EmptyState from '@/components/shared/EmptyState.vue'
import type { Asset } from '@/api/assets'
import type { PropertyDefinition, ElementRecord, ElementDetail } from '@/api/elements'
import { ref, toRef, defineAsyncComponent, watch, nextTick } from 'vue'
import type { DraftReference } from '@/api/creation'
import {
  ElAutocomplete,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElTag,
  ElTooltip,
  ElSelect,
  ElOption,
  type FormRules,
} from 'element-plus'
import {
  IconLoader2,
  IconAlertCircle,
  IconPhoto,
  IconStar,
  IconStarFilled,
  IconPlus,
  IconMaximize,
  IconTrash,
  IconInfoCircle,
  IconX,
  IconCategory,
  IconUserCheck,
  IconCircleDashed,
} from '@tabler/icons-vue'
import Button from '@/components/ui/Button.vue'
import { Switch } from '@/components/ui/switch'
import DialogHeading from '@/components/shared/DialogHeading.vue'
import { useElementPreviewDownload } from '@/composables/useElementPreviewDownload'
import { useElementEditor } from '@/composables/useElementEditor'
import ElementMediaThumbnail from './ElementMediaThumbnail.vue'
import ElementImageLightbox from './ElementImageLightbox.vue'
import ElementPropertyPopover from './ElementPropertyPopover.vue'
const editingLabel = ref(false)
const versionInput = ref<InstanceType<typeof ElInput>>()
async function editVersion() {
  if (!canEdit.value || locked.value || props.using) return
  editingLabel.value = true
  await nextTick()
  versionInput.value?.focus()
}
const props = defineProps<{
  readOnly?: boolean
  initialAsset?: Asset
  projectId: string
  visible?: boolean
  elementId: string | null
  actions: string[]
  using?: boolean
  useError?: string
}>()
const emit = defineEmits<{ close: []; saved: [detail?: ElementDetail]; use: [element: ElementRecord] }>()
const suggestNames = useElementNameSuggestions(() => props)
const previewExpanded = ref(false)
const ElementMediaPicker = defineAsyncComponent(() => import('./DraftReferences.vue'))
const referencePicker = ref<{ show: (kind: 'asset', anchor: HTMLElement) => void }>()
const referencePickerOpen = ref(false)
const pickerContainer = ref<HTMLElement>()
const pickerReferences = ref<DraftReference[]>([])
function showReferencePicker(event: MouseEvent) {
  if (!canEdit.value || locked.value || previewLoading.value || props.using) return
  const target = event.currentTarget as HTMLElement
  pickerContainer.value = target.closest<HTMLElement>('.el-dialog') || undefined
  const anchor = pickerContainer.value?.querySelector<HTMLElement>('.element-add-media') || target
  referencePicker.value?.show('asset', anchor)
}
const propertyPopover = ref<InstanceType<typeof ElementPropertyPopover>>()
const propertyEditBusy = ref<Record<string, boolean>>({})
function propertyRenamed(definition: PropertyDefinition) {
  const item = properties.value.find(item => item.definition.propertyKey === definition.propertyKey)
  if (item) {
    delete newerDefinitions.value[item.definition.id]
    item.definition = definition
  }
}
function propertyChanged(definition: PropertyDefinition) {
  const existing = properties.value.find(
    (item) => item.definition.propertyKey === definition.propertyKey,
  )
  if (existing) newerDefinitions.value[existing.definition.id] = definition
  else properties.value.push({ definition, value: null })
}
const {
  active,
  form,
  fields,
  properties,
  newerDefinitions,
  adoptDefinition,
  removeProperty,
  members,
  loading,
  ready,
  reloadDetails,
  canReload,
  saving,
  uncertain,
  conflict,
  aliasManual,
  aliasSuggestion,
  aliasError,
  markAliasManual,
  resetAliasSuggestion,
  locked,
  retry,
  error,
  canEdit,
  canReview,
  allowed,
  selectedVersion,
  detail,
  mediaRevision,
  previewUrl,
  previewKind,
  previewLoading,
  previewError,
  addReferenceMedia,
  primary,
  removeMedia,
  save,
  confirmClose,
} = useElementEditor(
  props.projectId,
  props.elementId,
  toRef(props, 'actions'),
  detail => emit('saved', detail),
  () => props.visible !== false,
  props.initialAsset,
  () => Boolean(props.readOnly),
)
const previewDownload = useElementPreviewDownload(() => active.value && previewExpanded.value && props.actions.includes('asset:download'))
watch(previewDownload.message, value => { if (value) studioMessage.error(value) })
watch([active, selectedVersion], () => { previewExpanded.value = false })
const categories = [
  { value: 'character', label: '角色' },
  { value: 'scene', label: '场景' },
  { value: 'prop', label: '道具' },
  { value: 'other', label: '其他' },
]
const statuses = [
  { value: 'none', label: '无状态' },
  { value: 'working', label: '制作中' },
  { value: 'review', label: '待审核' },
  { value: 'approved', label: '已通过' },
  { value: 'rejected', label: '已驳回' },
]
const rules: FormRules = {
  name: [{ required: true, whitespace: true, message: '请输入名称', trigger: 'blur' }],
  alias: [{ required: true, whitespace: true, message: '请输入元素 ID', trigger: 'blur' }],
}
async function close() {
  if (previewExpanded.value) return
  if (
    propertyPopover.value?.locked ||
    propertyPopover.value?.open ||
    referencePickerOpen.value ||
    Object.values(propertyEditBusy.value).some(Boolean) ||
    props.using
  )
    return
  if (await confirmClose()) emit('close')
}
async function selectImage(version: string) {
  if (version === selectedVersion.value) return
  selectedVersion.value = version
}
async function removeSelectedImage() {
  if (fields.media.length <= 1) return
  removeMedia(selectedVersion.value)
}
</script>
<template>
  <ElDialog append-to-body transition="studio-preview"
    :model-value="active"
    :title="readOnly ? '查看元素' : elementId ? '编辑元素' : '新建元素'"
    width="min(1280px, calc(100vw - 48px))"
    top="8dvh"
    class="element-dialog"
    :before-close="close"
    :close-on-click-modal="false"
    :show-close="
      !locked && !using
    "
  >
    <template #header="{ titleId, titleClass }">
      <DialogHeading
        :title-id="titleId"
        :title-class="titleClass"
        :title="readOnly ? '查看元素' : elementId ? '编辑元素' : '新建元素'"
      />
    </template>
    <div v-if="loading" class="element-load-state" role="status">
      <IconLoader2 class="motion-safe:animate-spin" :size="28" aria-hidden="true" />
      <span>正在读取元素资料…</span>
    </div>
    <div v-else-if="!ready" class="element-load-state">
      <IconAlertCircle :size="30" aria-hidden="true" />
      <strong>无法加载元素资料</strong>
      <span role="alert">{{ error }}</span>
      <Button v-if="canReload" variant="outline" @click="reloadDetails">重新加载</Button>
    </div>
    <div v-else class="element-editor-layout">
      <section class="element-image-panel">
        <div class="element-image-stage">
          <video
            v-if="previewUrl && previewKind === 'video'"
            :src="previewUrl"
            controls
            playsinline
            preload="metadata"
          />
          <audio v-else-if="previewUrl && previewKind === 'audio'" :src="previewUrl" controls preload="metadata" aria-label="试听元素音频" />
          <img v-else-if="previewUrl" :src="previewUrl" :alt="fields.name || '元素素材'" />
          <p v-else-if="previewLoading" role="status">正在授权读取素材…</p>
          <p v-else-if="previewError" class="element-preview-error" role="alert">{{ previewError }}</p>
          <div v-else class="element-image-empty">
            <IconPhoto :size="56" />
            <p>添加项目图片、视频或音频，或先保存无素材元素</p>
          </div>
        </div>
        <div class="element-preview-toolbar">
          <div class="element-media-strip">
            <div
              v-for="(media, index) in fields.media"
              :key="media.assetVersionId"
              class="element-media-item"
            >
            <button
              type="button"
              :class="{ active: selectedVersion === media.assetVersionId }"
              :aria-label="`素材 ${index + 1}${media.isPrimary ? '，主素材' : ''}`"
              :data-studio-hint="`素材 ${index + 1}${media.isPrimary ? ' · 主素材' : ''}`"
              :aria-pressed="selectedVersion === media.assetVersionId"
              @click="selectImage(media.assetVersionId)"
            >
              <ElementMediaThumbnail :element-revision-id="mediaRevision(media.assetVersionId)" :version-id="media.assetVersionId" :kind="previewKind" compact />
            </button>
            <span
              v-if="fields.media.length > 1 && media.isPrimary"
              class="element-media-primary is-primary"
              data-studio-hint="当前主素材"
              aria-hidden="true"
            >
              <IconStarFilled :size="12" />
            </span>
            </div>
            <button
              v-if="canEdit && allowed.includes('asset:read')"
              type="button"
              class="element-add-media"
              data-studio-hint="为当前元素添加素材"
              aria-label="添加素材"
              :disabled="using || locked"
              @click="showReferencePicker"
            >
              <IconPlus :size="20" />
            </button>
          </div>
          <div class="element-media-actions">
            <button
              v-if="canEdit && fields.media.some(media => media.assetVersionId === selectedVersion && !media.isPrimary)"
              type="button"
              data-studio-hint="设为主素材"
              aria-label="设为主素材"
              :disabled="locked || !!using"
              @click="primary(selectedVersion)"
            >
              <IconStar :size="22" />
            </button>
            <button
              type="button"
              v-if="previewKind !== 'audio'"
              data-studio-hint="放大预览"
              aria-label="放大预览" :disabled="!previewUrl || previewLoading"
              @click="previewExpanded = true"
            >
              <IconMaximize :size="22" />
            </button>
            <button
              v-if="selectedVersion && canEdit && fields.media.length > 1"
              type="button"
              data-studio-hint="移除引用，不删除原素材"
              aria-label="移除素材引用"
              :disabled="using || locked"
              @click="removeSelectedImage"
            >
              <IconTrash :size="22" />
            </button>
          </div>
        </div>
      </section>
      <section class="element-detail-panel">
        <ElForm
          ref="form"
          :model="fields"
          :rules="rules"
          label-position="top"
          class="element-fields"
          @submit.prevent
          :disabled="using || locked || !canEdit"
        >
          <ElFormItem label="分类"
            ><ElSelect v-model="fields.category"
              ><template #prefix><IconCategory :size="16" /></template
              ><ElOption v-for="item in categories" :key="item.value" v-bind="item" /></ElSelect
          ></ElFormItem>
          <ElFormItem v-if="fields.category === 'character' && (!fields.media.length || previewKind !== 'audio')" label="人物性质">
            <div class="flex items-center gap-2">
              <Switch
                v-model="fields.isFictionalPerson"
                class="element-fictional-switch"
                aria-label="虚拟人物"
                :disabled="using || locked || !canEdit"
              />
              <span>虚拟人物</span>
              <ElTooltip :trigger="['hover', 'focus']" placement="left" popper-class="studio-hint element-field-tooltip"
                content="默认沿用主素材的虚拟人物标记。仅限虚构角色，支持的模型会按人物素材引用图片或视频。">
                <button type="button" class="element-field-help" aria-label="人物性质说明">
                  <IconInfoCircle :size="15" />
                </button>
              </ElTooltip>
            </div>
          </ElFormItem>
          <ElFormItem label="名称" prop="name" class="element-name-field"
            ><ElAutocomplete v-model="fields.name" maxlength="200" placeholder="元素名称" style="width:100%"
              :fetch-suggestions="suggestNames" :debounce="180" popper-class="element-name-options" :show-arrow="false">
              <template #header><span class="muted">已有名称</span></template>
            </ElAutocomplete><small
              class="muted"
              >用于展示的名称，例如：角色、场景或道具名称</small
            ></ElFormItem
          >
          <ElFormItem label="版本" class="element-version-field">
            <div v-if="fields.label && !editingLabel" class="version-box" @click.self="editVersion">
              <ElTag class="version-chip" type="info">
                <button type="button" class="version-name" :disabled="!canEdit || locked || using"
                  aria-label="编辑版本名称" :data-studio-hint="fields.label" @click="editVersion">{{ fields.label }}</button>
                <button v-if="canEdit && !locked && !using" type="button" class="version-clear"
                  aria-label="清除版本名称" @click="fields.label = ''; editVersion()"><IconX :size="12" /></button>
              </ElTag>
            </div>
            <ElInput v-else ref="versionInput" v-model="fields.label" maxlength="100" placeholder="版本名称（可选）" aria-label="版本名称"
              @blur="editingLabel = false" @keydown.enter.prevent.stop="editingLabel = false" @focus="editingLabel = true" />
          </ElFormItem>
          <ElFormItem label="元素 ID" prop="alias" class="element-id-field" :class="{ 'has-conflict': aliasError }"
            ><template #label
              ><span class="element-field-label"
                >元素 ID
                <ElTooltip :trigger="['hover', 'focus']" placement="left" popper-class="studio-hint element-field-tooltip element-id-rules">
                  <button type="button" class="element-field-help" aria-label="元素 ID 说明">
                    <IconInfoCircle :size="15" />
                  </button>
                  <template #content>
                    <strong>分类前缀_名称_版本</strong>
                    <span>例如，角色「小雨」的 V1 版为 <b>char_小雨_v1</b>。不填版本时为 <b>char_小雨</b>。</span>
                    <span>角色 char · 场景 scene · 道具 prop · 其他 element</span>
                    <span>自动生成时，英文转小写，空格转下划线，最多 100 个字符。重名时自动追加 _2、_3 等序号。回收站中的 ID 仍占用。</span>
                    <span>手动修改后，点击「重新生成」可恢复自动命名。</span>
                  </template>
                </ElTooltip
                ></span
              ></template
            ><ElInput v-model="fields.alias" maxlength="100" placeholder="填写名称后自动生成" @input="markAliasManual"
              :aria-invalid="!!aliasError" :aria-describedby="aliasError ? 'element-id-conflict' : undefined"
              ><template #prepend>@</template></ElInput
            >
            <div v-if="aliasError || (aliasManual && aliasSuggestion)" class="element-id-feedback">
              <span v-if="aliasError" id="element-id-conflict" role="alert">
                <IconAlertCircle :size="14" aria-hidden="true" />{{ aliasError }}
              </span>
              <button v-if="aliasManual && aliasSuggestion" type="button"
                :disabled="locked || !canEdit" @click="resetAliasSuggestion">重新生成</button>
            </div>
          </ElFormItem>
          <ElFormItem label="描述"
            ><ElInput
              v-model="fields.description"
              type="textarea"
              :rows="3"
              placeholder="描述此元素（可选）"
          /></ElFormItem>
          <ElFormItem label="负责人"
            ><ElSelect
              v-model="fields.performerId"
              clearable
              :value-on-clear="null"
              :disabled="!allowed.includes('member:read')"
              placeholder="未分配"
              ><template #prefix><IconUserCheck :size="16" /></template
              ><ElOption
                v-if="
                  fields.performerId &&
                  !members.some((member) => member.userId === fields.performerId)
                "
                :value="fields.performerId"
                label="原负责人（当前不可选）"
                disabled /><ElOption
                v-for="member in members"
                :key="member.userId"
                :value="member.userId"
                :label="member.displayName" /></ElSelect
          ></ElFormItem>
          <ElFormItem label="状态"
            ><ElSelect v-model="fields.workStatus" :disabled="!canReview"
              ><template #prefix><IconCircleDashed :size="16" /></template
              ><ElOption v-for="item in statuses" :key="item.value" v-bind="item" /></ElSelect
          ></ElFormItem>
          <h4 class="element-properties-heading">自定义属性</h4>
          <ElFormItem
            v-for="property in properties"
            :key="property.definition.propertyKey"
            :label="property.definition.name"
            class="element-custom-property"
          >
            <template #label>
              <span class="element-property-name">{{ property.definition.name }}</span>
              <span v-if="canEdit" class="element-property-actions">
                <ElementPropertyPopover v-if="allowed.includes('element:configure')" :project-id="projectId" :visible="active" :definition="property.definition" :attached-definitions="properties.map(item => item.definition)" :disabled="locked || !!using" @changed="propertyRenamed" @busy="propertyEditBusy[property.definition.propertyKey] = $event" />
                <Button type="button" variant="ghost" class="element-property-icon" :aria-label="`移除当前元素属性 ${property.definition.name}`" :disabled="locked || using || propertyEditBusy[property.definition.propertyKey]" @click="removeProperty(property.definition.id)"><IconTrash :size="16" /></Button>
              </span>
            </template>
            <ElInput
              v-if="property.definition.valueType === 'text'"
              placeholder="未填写"
              :model-value="typeof property.value === 'string' ? property.value : ''"
              @update:model-value="property.value = $event"
            />
            <ElSelect
              v-else
              v-model="property.value"
              :multiple="property.definition.valueType === 'multi_select'"
              clearable
              placeholder="未填写"
              ><ElOption
                v-for="option in property.definition.options"
                :key="option"
                :value="option"
                :label="option"
            /></ElSelect>
            <button
              v-if="canEdit && newerDefinitions[property.definition.id]"
              type="button"
              class="folder-text-button"
              :disabled="using || locked"
              @click="adoptDefinition(property.definition.id)"
            >
              采用最新定义 v{{ newerDefinitions[property.definition.id]?.versionNo }}
            </button>
          </ElFormItem>
          <ElementPropertyPopover
            ref="propertyPopover"
            v-if="canEdit && allowed.includes('element:configure')"
            :project-id="projectId"
            :attached-definitions="properties.map(item => item.definition)"
            :visible="active"
            :disabled="locked || !!using"
            @changed="propertyChanged"
          />
          <EmptyState v-else-if="!properties.length" compact>暂无自定义属性</EmptyState>
        </ElForm>
      </section>
    </div>
    <template #footer>
      <span v-if="ready && (useError || error || conflict || (uncertain && !saving))" class="element-operation-error" role="alert">
        <template v-if="conflict">元素版本已变化，当前输入已保留。请先复制需要保留的内容，再关闭并重新打开元素，查看最新版本后编辑。</template>
        <template v-else-if="uncertain && !saving">操作结果尚未确认，请重试确认原请求；确认前不能编辑或关闭。</template>
        <template v-else>{{ useError || error }}</template>
      </span>
      <Button
        variant="ghost"
        :disabled="using || locked"
        @click="close"
        >取消</Button
      ><Button
        v-if="canEdit && !uncertain"
        :disabled="using || saving || loading || conflict"
        @click="save"
        >{{ saving ? '保存中…' : elementId ? '保存' : '创建' }}</Button
      ><Button v-if="uncertain" :disabled="saving || loading || using" @click="retry">{{
        saving ? '正在确认…' : '重试确认原请求'
      }}</Button></template
    >
    <ElementImageLightbox v-if="previewExpanded && previewUrl && previewKind === 'image'"
      :url="previewUrl" :download-disabled="!actions.includes('asset:download') || previewDownload.pending.value || previewDownload.resolving.value"
      @close="previewExpanded = false" @download="previewDownload.download(selectedVersion, mediaRevision(selectedVersion), detail?.currentRevision.sourceAssets?.[selectedVersion]?.name || fields.name)" />
    <ElDialog v-if="previewKind === 'video'" v-model="previewExpanded" title="视频放大预览" fullscreen append-to-body class="element-video-lightbox" :show-close="true">
      <video v-if="previewExpanded" :src="previewUrl" controls />
    </ElDialog>
    <ElementMediaPicker
      :actions="actions"
      :can-download="actions.includes('asset:download')"
      ref="referencePicker"
      v-model="pickerReferences"
      picker-only
      element-media
      :required-media-type="fields.media.length ? previewKind : undefined"
      :project-id="projectId"
      :disabled="!active || !canEdit || locked || !!using"
      :protected-keys="[]"
      :selected-version-ids="fields.media.map(item => item.assetVersionId)"
      :append-to="pickerContainer"
      @picker-open="referencePickerOpen = $event"
      @media-select="addReferenceMedia"
      @media-deselect="versions => versions.forEach(removeMedia)"
    />
  </ElDialog>
</template>
<style scoped>
.element-detail-panel {
  min-width: 0;
  min-height: 0;
  overflow: auto;
}
.element-detail-tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.element-detail-tabs [aria-pressed='true'] {
  background: var(--surface-raised);
  box-shadow: inset 0 -2px var(--focus);
}
.element-comments {
  padding: 8px 20px;
}
</style>

<style scoped>
.element-version-field :deep(.el-form-item__content) { min-height:32px; }
.version-box {
  display:flex; align-items:center; width:100%; min-width:0; height:32px; padding:0 10px;
  box-sizing:border-box; border-radius:10px; background:var(--editor-input);
}
.version-box .version-chip {
  display:inline-flex; align-items:center; max-width:100%; min-width:0; height:22px;
  padding:0 5px 0 8px; border:0; border-radius:5px; color:var(--foreground);
  background:color-mix(in srgb, var(--foreground) 14%, var(--editor-input));
}
.version-chip :deep(.el-tag__content) { display:flex; align-items:center; min-width:0; gap:3px; }
.version-chip button {
  padding:0; border:0; border-radius:4px; background:transparent; color:inherit;
  font:inherit; font-size:12px; line-height:18px; cursor:pointer;
}
.version-chip .version-name { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.version-chip .version-name:disabled { cursor:default; }
.version-chip .version-clear { flex:none; display:grid; place-items:center; width:16px; height:16px; color:var(--muted-foreground); }
.version-chip .version-clear:hover { color:var(--foreground); background:var(--editor-input); }
.version-chip button:focus-visible { outline:1px solid var(--focus); }
</style>
