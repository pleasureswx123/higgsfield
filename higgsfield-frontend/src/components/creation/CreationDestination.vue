<script setup lang="ts">
import { ref, reactive, computed, watch } from 'vue'
import { ElForm, ElFormItem, ElInput, type FormInstance } from 'element-plus'
import { IconFolder, IconFolderPlus, IconFolders, IconChevronRight, IconCheck } from '@tabler/icons-vue'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/components/ui/dialog'
import Button from '@/components/ui/Button.vue'
import { useCreationDestination } from '@/composables/useCreationDestination'
const props = defineProps<{ projectId: string; disabled?: boolean; canCreate?: boolean }>()
const emit = defineEmits<{ created: []; generationBlock: [reason: string] }>()
const formRef = ref<FormInstance>()
const fields = reactive({ name: '' })
const editing = ref(false)
const folder = defineModel<string | null>({ required: true })
const destination = useCreationDestination(props.projectId, () => folder.value, () => !!props.canCreate)
watch(destination.generationBlock, reason => emit('generationBlock', reason), { immediate: true, flush: 'sync' })
const busy = computed(() => !!props.disabled || destination.creating.value)
const { path, rows, choice, loading, error, creating, uncertain, createError } = destination
const currentDirectory = computed(() => path.value.at(-1) ?? null)
const choices = computed(() => [currentDirectory.value, ...rows.value])
const canConfirm = computed(() => !busy.value && !loading.value && !error.value)
function beginCreate() {
  if (busy.value || !props.canCreate) return
  if (!uncertain.value) {
    fields.name = ''
    createError.value = ''
  }
  editing.value = true
  destination.open.value = true
}
async function save() {
  if (busy.value || !props.canCreate || !await formRef.value?.validate().catch(() => false)) return
  const item = await destination.create(fields.name)
  if (!item) return
  folder.value = item.id; destination.open.value = false; editing.value = false; fields.name = ''; emit('created')
}
function select() {
  if (!canConfirm.value) return
  folder.value = choice.value?.id ?? null
  destination.open.value = false
}
</script>
<template>
  <div v-if="destination.emptyProject.value && !folder" class="destination-guide">
    <div><strong>为第一次创作准备一个文件夹</strong><p>图片和视频集中保存，后续更容易查找。</p></div>
    <Button v-if="canCreate" :disabled="busy" @click="destination.path.value = []; beginCreate()">创建文件夹</Button>
    <span v-else>可请项目负责人创建文件夹</span>
  </div>
  <div v-else class="creation-destination"><IconFolder :size="16" /><span>保存至</span><button type="button" :disabled="disabled || destination.generationBlock.value === '正在检查保存位置'" @click="editing = destination.uncertain.value; destination.start()">{{ destination.label.value }}<IconChevronRight :size="14" /></button></div>
  <Dialog :open="destination.open.value" @update:open="value => { if (!destination.creating.value) destination.open.value = value }">
    <DialogContent class="studio-dialog destination-dialog">
      <DialogHeader>
        <DialogTitle>{{ editing ? '新建文件夹' : '选择保存位置' }}</DialogTitle>
        <DialogDescription>{{ editing ? '创建后，生成结果将保存到新文件夹。' : '后续生成的图片和视频将保存到所选位置。' }}</DialogDescription>
      </DialogHeader>

      <ElForm v-if="editing" ref="formRef" :model="fields" label-position="top" @submit.prevent="save">
        <p class="destination-parent">创建于 · {{ ['全部素材', ...path.map(item => item.name)].join(' / ') }}</p>
        <ElFormItem label="文件夹名称" prop="name" :rules="[{ required: true, whitespace: true, message: '请输入文件夹名称', trigger: 'blur' }, { max: 200, message: '名称不能超过 200 个字符', trigger: 'blur' }]">
          <ElInput v-model="fields.name" placeholder="例如：第一个镜头" :maxlength="200" :disabled="busy || uncertain" autofocus />
        </ElFormItem>
        <p v-if="createError" role="alert">{{ createError }}</p>
        <p v-if="uncertain && !creating">创建结果尚未确认，可以重试。</p>
      </ElForm>
      <template v-else>
        <div class="destination-toolbar">
          <nav class="destination-path" aria-label="文件夹路径">
            <button type="button" @click="destination.navigate([])">全部素材</button>
            <template v-for="(item, index) in path" :key="item.id">
              <IconChevronRight :size="13" />
              <button type="button" @click="destination.navigate(path.slice(0, index + 1))">{{ item.name }}</button>
            </template>
          </nav>
          <Button v-if="canCreate" class="destination-new" variant="outline" :disabled="!canConfirm" @click="beginCreate"><IconFolderPlus :size="16" />新建文件夹</Button>
        </div>
        <div class="destination-list" role="radiogroup" aria-label="保存位置">
          <p v-if="loading" role="status">正在读取文件夹…</p>
          <p v-else-if="error" role="alert">{{ error }} <Button variant="outline" @click="destination.load()">重试</Button></p>
          <template v-else>
            <div v-for="(item, index) in choices" :key="item?.id ?? 'root'" class="destination-row" :class="{ selected: choice?.id === item?.id }">
              <label>
                <input type="radio" class="sr-only" name="creation-destination" :checked="choice?.id === item?.id" @change="choice = item" />
                <component :is="item ? IconFolder : IconFolders" :size="19" />
                <span>{{ item?.name ?? '全部素材' }}</span>
                <small v-if="index === 0">{{ item ? '当前目录' : '根目录' }}</small>
                <IconCheck v-if="choice?.id === item?.id" :size="16" class="destination-check" />
              </label>
              <button v-if="index > 0 && item" type="button" class="destination-enter" :aria-label="`查看${item.name}的子文件夹`" data-studio-hint="查看子文件夹" @click="destination.navigate([...path, item])"><IconChevronRight :size="16" /></button>
            </div>
          </template>
        </div>
      </template>
      <DialogFooter class="destination-footer">
        <Button variant="outline" :disabled="creating" @click="destination.open.value = false">取消</Button>
        <Button v-if="editing" :disabled="busy || !fields.name.trim()" @click="save">{{ creating ? '正在创建…' : uncertain ? '重试确认' : '创建并使用' }}</Button>
        <Button v-else :disabled="!canConfirm" @click="select">确认位置</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
<style scoped>
.destination-guide { display:flex; align-items:center; gap:12px; flex-wrap:wrap; padding:14px 16px; border:1px solid var(--border); border-radius:12px; background:var(--surface-raised); color:var(--foreground); font-size:13px; }
.destination-guide p { margin:4px 0 0; color:var(--muted-foreground); }
.creation-destination,.creation-destination button,.destination-path { display:flex; align-items:center; gap:7px; }
.creation-destination { font-size:12px; color:var(--muted-foreground); flex-wrap:wrap; }
.creation-destination button,.destination-path button { border:0; background:transparent; color:var(--foreground); cursor:pointer; font:inherit; }
.creation-destination button { max-width:100%; text-align:left; }
.destination-path { flex-wrap:wrap; font-size:13px; }
.destination-dialog { width:min(520px, calc(100vw - 32px)); max-width:100%; max-height:calc(100dvh - 32px); overflow:auto; gap:16px; }
.destination-toolbar,.destination-row,.destination-row label { display:flex; align-items:center; }
.destination-toolbar { justify-content:space-between; gap:12px; }
.destination-path { min-width:0; }
.destination-path button,.destination-parent { overflow-wrap:anywhere; }
.destination-new { flex:none; border:1px solid var(--border); background:var(--surface-raised); gap:6px; }
.destination-list { display:grid; align-content:start; gap:4px; padding:6px; border:1px solid var(--border); border-radius:12px; max-height:min(320px,44dvh); overflow:auto; }
.destination-list > p,.destination-parent { margin:8px; color:var(--muted-foreground); font-size:13px; }
.destination-parent { margin:0 0 16px; }
.destination-row { border:1px solid transparent; border-radius:8px; }
.destination-row:hover { background:var(--surface-hover); }
.destination-row.selected { background:color-mix(in srgb, var(--primary) 13%, var(--surface)); border-color:color-mix(in srgb, var(--primary) 55%, var(--border)); }
.destination-row label { position:relative; min-width:0; flex:1; gap:10px; min-height:44px; padding:8px 12px; cursor:pointer; font-size:14px; }
.destination-row label span { overflow-wrap:anywhere; }
.destination-row svg { flex-shrink:0; }
.destination-row small { color:var(--muted-foreground); white-space:nowrap; }
.destination-check { margin-left:auto; color:var(--focus); }
.destination-enter { display:grid; place-items:center; width:36px; align-self:stretch; border:0; border-inline-start:1px solid var(--border); background:transparent; color:var(--foreground); cursor:pointer; }
.destination-footer { border-top:1px solid var(--border); padding-top:16px; }
.destination-row:has(input:focus-visible) { outline:2px solid var(--focus); outline-offset:-2px; }
button:focus-visible { outline:2px solid var(--ring); outline-offset:2px; }
</style>
