<script setup lang="ts">
import ParameterLabel from './ParameterLabel.vue'
import EmptyState from '@/components/shared/EmptyState.vue'
import { Switch } from '@/components/ui/switch'
import { Input } from '@/components/ui/input'
import StudioPopover from '@/components/ui/StudioPopover.vue'
import { computed, ref, watch, nextTick, onMounted, onBeforeUnmount, onActivated } from 'vue'
import { useResizeObserver } from '@vueuse/core'
import { ElInputNumber, ElTooltip } from 'element-plus'
import { IconCircle, IconCircleDot, IconChevronLeft, IconChevronRight, IconPhoto, IconVideo, IconPlus, IconAt, IconSparkles, IconDiamond, IconMaximize, IconClock, IconVolume, IconVolumeOff, IconArrowLeft, IconArrowRight, IconScissors, IconLayoutColumns, IconCircleArrowLeft, IconCircleArrowRight, IconCheck } from '@tabler/icons-vue'
import { seedanceVideoSize } from '@/utils/seedanceVideoSize'
import { requestedVideoSeconds } from '@/utils/requestedVideoSeconds'
import { imageSize, imageSizeIssue } from '@/utils/imageSize'
import type { ModelCapability, ParameterRule, Scalar } from '@/api/creation'

import { isH3, type CreationMethod } from '@/composables/useVideoCreationMethod'
const methodItems = [
  { key: 'free', label: '全能参考', icon: IconLayoutColumns },
  { key: 'after', label: '向后延长', icon: IconCircleArrowRight },
  { key: 'before', label: '向前延长', icon: IconCircleArrowLeft },
  { key: 'edit', label: '编辑视频', icon: IconScissors },
] as const
// 全平台共用的创作栏。只展示和发出操作，不自行请求或持有项目业务状态。
const props = withDefaults(defineProps<{
  kind: 'image' | 'video'
  models?: ModelCapability[]
  selected?: ModelCapability | null
  parameters?: Record<string, Scalar>
  projectRequired?: boolean
  needsSourceVideo?: boolean
  hasReferenceVideo?: boolean
  needsEditInstructions?: boolean
  materialLabel?: string
  retryMaterial?: boolean
  checkingReferences?: boolean
  generationBlock?: string
  frameGuidance?: boolean
  frameIssue?: string
  missingFirstFrame?: boolean
  disabled?: boolean
  promptReadonly?: boolean
  loading?: boolean
  saving?: boolean
  checking?: boolean
  jobBusy?: boolean
  estimateDetail?: string
  estimatedCost?: string
  jobLabel?: string
  jobSpinning?: boolean
  activeTask?: boolean
  h3TextOnly?: boolean
  creationMethod?: CreationMethod
  frameRatioLocked?: boolean
  imageEdit?: boolean
  estimate?: string
}>(), { models: () => [], parameters: () => ({}) })
const sample = defineModel<boolean>('sample', { default: false })
const prompt = defineModel<string>('prompt', { required: true })
const emit = defineEmits<{
  retryMaterial: []
  kind: [kind: 'image' | 'video']
  model: [versionId: string]
  parameter: [name: string, value: Scalar | undefined]
  imageMethod: [edit: boolean]
  keepFrames: []
  restoreReferences: []
  method: [value: CreationMethod, direction?: 'before' | 'after']
  project: []
  reference: [source: 'asset' | 'element', anchor: HTMLElement]
  more: []
  save: []
  sourceVideo: [anchor: HTMLElement]
  generate: []
}>()
const labels: Record<string, string> = {
  aspect_ratio: '比例', aspectRatio: '比例', ratio: '比例', resolution: '分辨率', quality: '质量',
  duration: '时长', duration_seconds: '时长', size: '尺寸', count: '数量', n: '数量',
  output_format: '图片格式', output_compression: '压缩质量', background: '背景', moderation: '内容审核',
  mode: '模式', generation_mode: '模式', bitrate_mode: '码率', num_images: '数量', watermark: 'AI 水印', seed: '随机种子', audio: '音频', generate_audio: '音频',
}
// 主工具栏按创作操作排序，其他字段在更多设置中编辑。
const parameterGroups = [ ['aspect_ratio', 'aspectRatio', 'ratio'], ['quality'], ['resolution', 'size'], ['duration', 'duration_seconds'], ['count', 'n', 'num_images', 'batch_size'] ]
const quickParameters = computed(() => {
  if (!props.selected) return []
  const properties = props.selected.parametersSchema.properties
  const groups = props.kind === 'video' ? [['mode', 'generation_mode'], ['aspect_ratio', 'aspectRatio', 'ratio'], ['resolution', 'size'], ['duration', 'duration_seconds'], ['count', 'n', 'batch_size'], ['quality'], ['generate_audio', 'audio']] : parameterGroups
  return groups.flatMap(group => {
    const name = group.find(key => properties[key])
    return name ? [[name, properties[name]!] as [string, ParameterRule]] : []
  })
})
const videoOutputFields = computed(() => Object.entries(props.kind === 'video' ? props.selected?.parametersSchema.properties ?? {} : {})
  .filter(([name]) => ['output_format', 'seed', 'watermark'].includes(name) || (name === 'bitrate_mode' && !seedance25.value)))
const advancedImageFields = computed(() => Object.entries(props.kind === 'image' ? props.selected?.parametersSchema.properties ?? {} : {})
  .filter(([name]) => (['output_format', 'background', 'moderation'].includes(name) && (props.selected?.parametersSchema.properties[name]?.enum?.length ?? 0) > 1) ||
    (name === 'output_compression' && ['jpeg', 'webp'].includes(String(valueOf('output_format'))))))
function incompatible(name: string, value: Scalar) {
  return (name === 'background' && value === 'transparent' && valueOf('output_format') === 'jpeg')
    || (name === 'output_format' && value === 'jpeg' && valueOf('background') === 'transparent')
}
function imageOption(name: string, value: Scalar) {
  if (name === 'output_format') return String(value).toUpperCase()
  return ({ auto: '自动', opaque: '不透明', transparent: '透明', low: '较宽松' }[String(value)] ?? value)
}
const promptInput = ref<HTMLTextAreaElement>()
let promptObserver: ResizeObserver | undefined
let promptWidth = 0
function resizePrompt() {
  const input = promptInput.value
  if (!input) return
  // 先收回高度再测量，删除文字或切换创作类型时也能恢复紧凑布局。
  input.style.height = '0px'
  input.style.height = `${input.scrollHeight}px`
}
watch(prompt, resizePrompt, { flush: 'post' })
onMounted(() => {
  resizePrompt()
  promptObserver = new ResizeObserver(entries => {
    const width = entries[0]?.contentRect.width ?? 0
    if (width !== promptWidth) { promptWidth = width; resizePrompt() }
  })
  if (promptInput.value) promptObserver.observe(promptInput.value)
})
onActivated(() => { void nextTick(resizePrompt) })
onBeforeUnmount(() => promptObserver?.disconnect())
function useScrollableRow() {
  const strip = ref<HTMLElement>()
  const row = ref<HTMLElement>()
  const content = ref<HTMLElement>()
  const overflowing = ref(false)
  const canScrollLeft = ref(false)
  const canScrollRight = ref(false)
  function measure() {
    if (!row.value || !strip.value || !content.value) return
    overflowing.value = content.value.offsetWidth > strip.value.clientWidth
    canScrollLeft.value = row.value.scrollLeft > 1
    canScrollRight.value = row.value.scrollWidth - row.value.clientWidth - row.value.scrollLeft > 1
  }
  useResizeObserver([strip, row, content], measure)
  function scroll(direction: number) {
    if (row.value) row.value.scrollBy({ left: direction * Math.max(64, row.value.clientWidth * 0.8), behavior: 'auto' })
  }
  return { strip, row, content, overflowing, canScrollLeft, canScrollRight, measure, scroll }
}
const { strip: toolStrip, row: toolRow, content: toolContent, overflowing, canScrollLeft, canScrollRight, measure: measureTools, scroll: scrollTools } = useScrollableRow()
const { strip: mediaStrip, row: mediaRow, content: mediaContent, overflowing: mediaOverflow, canScrollLeft: mediaLeft, canScrollRight: mediaRight, measure: measureMedia, scroll: scrollMedia } = useScrollableRow()
watch(() => props.kind, async () => {
  await nextTick()
  if (toolRow.value) toolRow.value.scrollLeft = 0
})
const catalogModels = computed(() => props.selected && !props.models.some(item => item.versionId === props.selected?.versionId)
  ? [props.selected, ...props.models] : props.models)
const seedanceNames: Record<string, string> = {
  'mm-eva-sd-2.5': 'Seedance 2.5 · 国际版 Eva',
  'mm-nova-sd-2.5': 'Seedance 2.5 · 国内版 Nova',
}
function seedanceName(model: ModelCapability) {
  if (!model.supportsVideoSample) return undefined
  const alias = [model.displayName, ...model.menuMeta.aliases].find(value => Object.prototype.hasOwnProperty.call(seedanceNames, value))
  return alias ? seedanceNames[alias] : undefined
}
function modelTitle(model: ModelCapability) {
  if (model.kind === 'image' && model.menuMeta.family === 'gpt-image-2')
    return model.parametersSchema.properties.background?.enum?.includes('transparent') ? 'GPT Image 2 · 支持透明背景' : 'GPT Image 2'
  return seedanceName(model) || model.displayName
}
const modelOptions = computed(() => {
  const rows = catalogModels.value.filter(model => model.kind === props.kind)
  if (props.kind !== 'video') return rows
  const seedance = Object.values(seedanceNames).flatMap(name => {
    const model = props.selected && seedanceName(props.selected) === name
      ? props.selected : rows.find(item => seedanceName(item) === name)
    return model ? [model] : []
  })
  return [...seedance, ...rows.filter(isH3)]
})
const methodOptions = computed(() => !isH3(props.selected) && props.selected?.parametersSchema.properties.omni_reference_task_type
  ? methodItems : methodItems.slice(0, 1))
const currentMethod = computed(() => {
  const key = props.creationMethod === 'extend' ? (props.parameters.extend_direction === 'before' ? 'before' : 'after') : props.creationMethod
  return methodItems.find(item => item.key === key) ?? methodItems[0]
})
function chooseMethod(key: typeof methodItems[number]['key']) {
  if (key === 'before' || key === 'after') emit('method', 'extend', key)
  else emit('method', key)
  menu.value = ''
}
const menu = ref('')
const valueOf = (name: string) => props.parameters[name] ?? props.selected?.defaultParameters[name]
const fixedSeed = computed(() => {
  const seed = valueOf('seed')
  return typeof seed === 'number' && Number.isInteger(seed) && seed >= 0 ? seed : undefined
})
function commitSeed(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.validity.valid && Number.isSafeInteger(input.valueAsNumber))
    emit('parameter', 'seed', input.valueAsNumber)
  else input.value = String(fixedSeed.value ?? 0)
}
const isRatio = (name: string) => ['aspect_ratio', 'aspectRatio', 'ratio'].includes(name)
const isBatch = (name: string, rule: ParameterRule) => ['count', 'n', 'num_images', 'batch_size'].includes(name)
  && rule.type === 'integer' && !rule.enum && (rule.minimum ?? 1) <= 4
const batchMin = (rule: ParameterRule) => Math.max(1, rule.minimum ?? 1)
const batchMax = (rule: ParameterRule) => rule.maximum ?? 4
const batchValue = (name: string, rule: ParameterRule) => Math.min(batchMax(rule), Math.max(batchMin(rule), Number(valueOf(name) ?? 1)))
function stepBatch(name: string, rule: ParameterRule, offset: number) {
  const next = batchValue(name, rule) + offset
  if (props.disabled || next < batchMin(rule) || next > batchMax(rule)) return
  emit('parameter', name, next)
}
const mappedImageSize = computed(() => props.kind === 'image' && props.selected?.menuMeta.family === 'gpt-image-2')
const resolutionHint = (name: string, value: Scalar) => mappedImageSize.value && name === 'resolution'
  ? imageSize(String(valueOf('aspect_ratio') ?? 'Auto'), String(value)).replace('x', ' × ') : ''
function listedOptions(name: string, rule: ParameterRule) {
  const values = rule.enum ?? []
  if (props.kind !== 'image' || !props.selected) return values
  if (mappedImageSize.value && ['aspect_ratio', 'resolution'].includes(name)) return values
  return values.filter(value => !incompatible(name, value))
}
const screenFields = computed(() => {
  const fields = props.selected?.parametersSchema.properties
  if (props.kind === 'video' && fields?.ratio?.enum?.length && fields.resolution?.enum?.length)
    return { ratioKey: 'ratio', ratios: props.h3TextOnly ? fields.ratio.enum.filter(value => value !== 'adaptive') : fields.ratio.enum, resolutions: sample.value ? ['480p'] : fields.resolution.enum }
  if (mappedImageSize.value && fields?.aspect_ratio?.enum?.length && fields.resolution?.enum?.length)
    return { ratioKey: 'aspect_ratio', ratios: fields.aspect_ratio.enum, resolutions: fields.resolution.enum }
  return undefined
})
const screenRatio = computed(() => screenFields.value && valueOf(screenFields.value.ratioKey))
function resolutionForRatio(ratio: Scalar) {
  if (!mappedImageSize.value || ratio === 'Auto' || ratio === 'Custom') return valueOf('resolution')
  const valid = screenFields.value?.resolutions.filter(level => {
    const size = imageSize(String(ratio), String(level))
    return size && !imageSizeIssue(size)
  }) ?? []
  return valid.find(level => level === valueOf('resolution')) ?? valid.find(level => level === '2K') ?? valid[0]
}
function chooseScreenRatio(ratio: Scalar) {
  const fields = screenFields.value
  if (!fields || props.disabled) return
  const level = resolutionForRatio(ratio)
  if (mappedImageSize.value && ratio !== 'Auto' && ratio !== 'Custom') {
    if (level === undefined) return
    if (level !== valueOf('resolution')) emit('parameter', 'resolution', level)
  }
  emit('parameter', fields.ratioKey, ratio)
}
const editingVideo = computed(() => props.kind === 'video' && props.creationMethod === 'edit')
const sourceOutput = computed(() => editingVideo.value || props.creationMethod === 'extend')
const screenTitle = computed(() => sourceOutput.value ? '清晰度' : props.kind === 'image' ? '画面尺寸' : '画面设置')
const screenSummary = computed(() => {
  if (sourceOutput.value) return '清晰度 ' + resolutionLabel(valueOf('resolution'))
  if (props.kind === 'video') return `${follows.value || ratioLabel(screenRatio.value)} · ${resolutionLabel(valueOf('resolution'))}`
  if (screenRatio.value === 'Auto') return '自动尺寸'
  if (screenRatio.value === 'Custom') return String(valueOf('custom_size') || '自定义尺寸').replace('x', ' × ')
  return `${screenRatio.value} · ${resolutionHint('resolution', valueOf('resolution') ?? '2K')}`
})
const follows = computed(() => props.frameRatioLocked ? (isH3(props.selected) ? '跟随输入帧' : '跟随首帧')
  : props.creationMethod === 'edit' || props.creationMethod === 'extend' ? '跟随原片' : '')
const seedance25 = computed(() => props.selected?.menuMeta.aliases.some(alias => ['mm-eva-sd-2.5', 'mm-nova-sd-2.5'].includes(alias)))
function ratioLabel(value: Scalar | undefined) {
  const labels: Record<string, string> = { adaptive: '自动画幅', '9:16': '9:16 竖屏', '3:4': '3:4 竖屏', '16:9': '16:9 横屏', '4:3': '4:3 横屏', '1:1': '1:1 方形', '21:9': '21:9 超宽屏' }
  return labels[String(value)] ?? String(value ?? '选择画幅')
}
const resolutionLabel = (value: Scalar | undefined) => String(value ?? '选择清晰度').replace(/^4k$/i, '4K')
const editRisk = computed(() => props.kind === 'video' && props.creationMethod === 'free'
  && seedance25.value && props.hasReferenceVideo && screenFields.value?.ratios.includes('adaptive')
  && props.selected?.parametersSchema.properties.duration?.enum?.includes(-1)
  && (valueOf('ratio') !== 'adaptive' || valueOf('duration') !== -1))
function followSourceVideo() {
  if (!editRisk.value || props.disabled) return
  emit('parameter', 'ratio', 'adaptive')
  emit('parameter', 'duration', -1)
  menu.value = ''
}
const overEstimate = ref(false)
const generationHint = computed(() => props.generationBlock ||
  (props.activeTask ? '本次内容已提交，请修改创作内容后再生成' : props.frameGuidance
    ? '开始或结束画面将通过提示词引导，生成结果可能与指定图片有差异。可在生成请求预览中查看。'
    : props.estimateDetail))
// 复核结束时提示可能从短状态变为多行原因，鼠标未移动也要按新尺寸定位。
const generationTooltip = ref<{ updatePopper: () => void }>()
watch(generationHint, () => generationTooltip.value?.updatePopper(), { flush: 'post' })
const generationLabel = computed(() => {
  if (props.kind === 'image') {
    const batch = quickParameters.value.find(([name]) => ['count', 'n', 'num_images', 'batch_size'].includes(name))
    return `生成 ${batch ? valueOf(batch[0]) ?? 1 : 1} 张图片`
  }
  if (props.selected?.supportsVideoSample && sample.value) return '生成 480p 样片'
  const resolution = valueOf('resolution')
  return resolution ? `生成 ${resolutionLabel(resolution)} 视频` : '生成视频'
})

const showResolutionExamples = computed(() => seedance25.value && !follows.value && valueOf('ratio') === 'adaptive')
const visibleParameters = computed(() => quickParameters.value.filter(([name]) =>
  !(sourceOutput.value && name === 'ratio') && !(editingVideo.value && isDuration(name)) &&
  !(screenFields.value && [screenFields.value.ratioKey, 'resolution'].includes(name)) &&
  !(mappedImageSize.value && name === 'resolution' && valueOf('aspect_ratio') === 'Auto')))
const sizeIssue = computed(() => mappedImageSize.value
  ? valueOf('aspect_ratio') === 'Custom' ? imageSizeIssue(String(valueOf('custom_size') || ' ')) : imageSizeIssue(imageSize(String(valueOf('aspect_ratio') ?? 'Auto'), String(valueOf('resolution') ?? '2K')))
  : '')
const canKeepRatioAt2K = computed(() => Boolean(sizeIssue.value)
  && valueOf('aspect_ratio') !== 'Custom'
  && props.selected?.parametersSchema.properties.resolution?.enum?.includes('2K')
  && !resolutionIssue('resolution', '2K'))
function resolutionIssue(name: string, value: Scalar) {
  return mappedImageSize.value && name === 'resolution'
    ? imageSizeIssue(imageSize(String(valueOf('aspect_ratio') ?? 'Auto'), String(value))) : ''
}
const parameterDisabled = (name: string) => props.disabled || (sample.value && name === 'resolution') || (props.kind === 'image' && name === 'resolution' && valueOf('aspect_ratio') === 'Auto')
const isDuration = (name: string) => ['duration', 'duration_seconds'].includes(name)
const parameterLabel = (name: string) => props.creationMethod === 'extend' && isDuration(name) ? '生成时长' : labels[name] || name
const isMode = (name: string) => ['mode', 'generation_mode'].includes(name)
const modeIcons: Record<string, typeof IconArrowLeft> = { references: IconLayoutColumns, sequel: IconArrowRight, prequel: IconArrowLeft, edit: IconScissors }
function durationChoices(rule: ParameterRule) {
  if (rule.enum) return rule.enum.filter((value): value is number => typeof value === 'number' && (value === -1 || value > 0)).sort((a, b) => a - b)
  const min = Math.max(1, Math.ceil(rule.minimum ?? 4)), max = Math.floor(rule.maximum ?? 30)
  return Array.from({ length: Math.max(0, max - min + 1) }, (_, index) => min + index)
}
const promptDuration = computed(() => {
  if (props.kind !== 'video' || props.creationMethod === 'edit' || props.disabled || props.promptReadonly) return
  const parameter = quickParameters.value.find(([name]) => isDuration(name))
  const requested = requestedVideoSeconds(prompt.value)
  if (!parameter || requested === undefined) return
  const [name, rule] = parameter
  const choices = durationChoices(rule).filter(seconds => seconds > 0)
  if (!choices.length) return
  const seconds = choices.reduce((best, value) =>
    Math.abs(value - requested) < Math.abs(best - requested) ? value : best)
  return { name, seconds }
})
watch([() => promptDuration.value?.seconds, () => props.selected?.versionId, () => promptDuration.value?.name], () => {
  const target = promptDuration.value
  if (target && valueOf(target.name) !== target.seconds) emit('parameter', target.name, target.seconds)
}, { immediate: true })
function durationIndex(name: string, rule: ParameterRule) { return Math.max(0, durationChoices(rule).indexOf(Number(valueOf(name)))) }
function setDuration(name: string, rule: ParameterRule, event: Event) {
  const value = durationChoices(rule)[Number((event.target as HTMLInputElement).value)]
  if (!props.disabled && value !== undefined) emit('parameter', name, value)
}
const referenceVideoLabel = computed(() => ['sequel', 'prequel'].includes(String(valueOf('mode') ?? valueOf('generation_mode'))) ? '待延长视频' : valueOf('mode') === 'edit' ? '待编辑视频' : '参考视频')
const displayValue = (name: string, value: Scalar | undefined) => {
  if (props.kind === 'image' && name === 'resolution' && valueOf('aspect_ratio') === 'Auto') return '自动'
  if (props.kind === 'image' && name === 'quality') return ({ low: '低画质', medium: '中画质', high: '高画质', auto: '自动画质' }[String(value)] ?? value)
  if (isMode(name) && typeof value === 'string') return ({ references: 'References', sequel: 'Sequel', prequel: 'Prequel', edit: 'Edit video' }[value] ?? value)
  if (props.creationMethod === 'extend' && isDuration(name) && typeof value === 'number')
    return value === -1 ? '生成时长自动' : `生成时长 ${value} 秒`
  if (['duration', 'duration_seconds'].includes(name) && typeof value === 'number') return value === -1 ? '自动时长' : `${value}s`
  if (value === 'Custom') return '自定义尺寸'
  if (value === 'Auto') return mappedImageSize.value && name === 'aspect_ratio' ? '自动尺寸' : '自动比例'
  if (value === 'adaptive') return '自动比例'
  if (['audio', 'generate_audio'].includes(name) && typeof value === 'boolean') return value ? '有声' : '静音'
  if (name === 'bitrate_mode') return value === 'high' ? '高码率' : '标准码率'
  if (name === 'quality' && typeof value === 'string') return ({ low: 'Low', medium: 'Medium', high: 'High', standard: 'Standard' }[value.toLowerCase()] ?? value)
  return value
}
const screenLabelOptions = computed(() => {
  const fields = screenFields.value
  if (!fields) return []
  const levels = props.selected?.parametersSchema.properties.resolution?.enum ?? fields.resolutions
  if (props.kind === 'video') {
    if (sourceOutput.value) return levels.map(level => `清晰度 ${resolutionLabel(level)}`)
    const ratios = [...fields.ratios.map(ratioLabel), '跟随首帧', '跟随原片']
    return ratios.flatMap(ratio => [...levels, '480p'].map(level => `${ratio} · ${resolutionLabel(level)}`))
  }
  const sizes = fields.ratios.flatMap(ratio => levels.flatMap(level => {
    const size = imageSize(String(ratio), String(level))
    return size && size !== 'auto' && !imageSizeIssue(size) ? [`${ratio} · ${size.replace('x', ' × ')}`] : []
  }))
  return [...sizes, '自动尺寸', '自定义尺寸']
})
function parameterLabelOptions(name: string, rule: ParameterRule) {
  const values = isDuration(name) ? durationChoices(rule) : rule.enum ?? [rule.minimum, rule.maximum]
  return values.filter(value => value != null).map(value => String(displayValue(name, value)))
}
function ratioStyle(value: Scalar) {
  const match = /^(\d+):(\d+)$/.exec(String(value))
  if (!match) return {}
  const ratio = Number(match[1]) / Number(match[2])
  return { width: `${ratio >= 1 ? 17 : 17 * ratio}px`, height: `${ratio >= 1 ? 17 / ratio : 17}px` }
}
function changeParameter(name: string, value: Scalar | undefined) {
  if (parameterDisabled(name) || (value !== undefined && resolutionIssue(name, value))) return
  emit('parameter', name, value)
  menu.value = ''
}
function reference(source: 'asset' | 'element', event: MouseEvent) {
  menu.value = ''
  if (props.projectRequired) emit('project')
  else emit('reference', source, (event.currentTarget as HTMLElement).closest('.composer-main-panel') as HTMLElement)
}
watch(() => [props.kind, props.selected?.versionId, props.disabled], () => { menu.value = '' })
</script>

<template>
  <div class="creation-composer-bar" :class="{ 'is-image': kind === 'image', 'is-video': kind === 'video', 'is-saving': saving }" aria-label="通用创作栏">
    <div class="composer-mode-rail" aria-label="创作类型">
      <button type="button" :aria-pressed="kind === 'image'" :class="{ selected: kind === 'image' }" :disabled="disabled || saving" @click="emit('kind', 'image')"><IconPhoto :size="17" /><span>图片</span></button>
      <button type="button" :aria-pressed="kind === 'video'" :class="{ selected: kind === 'video' }" :disabled="disabled || saving" @click="emit('kind', 'video')"><IconVideo :size="17" /><span>视频</span></button>
    </div>
    <div class="composer-main-panel">
      <div v-if="$slots.images" ref="mediaStrip" class="composer-tool-strip">
        <button v-if="mediaOverflow" type="button" class="composer-tool-arrow" aria-label="向左滚动素材栏" :disabled="!mediaLeft" @click="scrollMedia(-1)"><IconChevronLeft :size="16" /></button>
        <div ref="mediaRow" class="composer-tool-row" @scroll.passive="measureMedia">
          <div ref="mediaContent" class="composer-selected-images"><slot name="images" /></div>
        </div>
        <button v-if="mediaOverflow" type="button" class="composer-tool-arrow" aria-label="向右滚动素材栏" :disabled="!mediaRight" @click="scrollMedia(1)"><IconChevronRight :size="16" /></button>
      </div>
      <div class="composer-entry-surface">
      <div class="composer-input-tools">
        <slot name="prompt"><textarea ref="promptInput" v-model="prompt" rows="1" aria-label="创作描述" :placeholder="kind === 'video' ? '描述你想创作的视频…' : '描述你想创作的画面…'" :disabled="disabled || promptReadonly" maxlength="20000"></textarea></slot>
        <div ref="toolStrip" class="composer-tool-strip composer-toolbar">
          <button v-if="overflowing" class="composer-tool-arrow" type="button" aria-label="向左滚动参数栏" :disabled="!canScrollLeft" @click="scrollTools(-1)"><IconChevronLeft :size="16" /></button>
          <div ref="toolRow" class="composer-tool-row" @scroll.passive="measureTools">
          <div ref="toolContent" class="composer-tool-content">
          <div class="composer-reference-tools">
            <button type="button" aria-label="添加参考素材" :disabled="disabled" @click="reference('asset', $event)"><IconPlus :size="16" /></button>
            <button type="button" aria-label="引用元素" :disabled="disabled" @click="reference('element', $event)"><IconAt :size="16" /></button>
            <slot name="history" />
          </div>
          <button v-if="projectRequired" type="button" class="composer-tool" @click="emit('project')"><IconSparkles :size="16" />选择项目与模型 ›</button>
          <StudioPopover v-else placement="top-start" trigger="click" :width="340" :visible="menu === 'models'" :disabled="disabled" @update:visible="menu = $event ? 'models' : ''" popper-class="creation-control-popover">
            <template #reference><button type="button" class="composer-tool composer-model" :disabled="disabled" aria-label="创作模型"><IconSparkles :size="16" /><ParameterLabel :options="modelOptions.map(modelTitle)">{{ selected ? modelTitle(selected) : '选择模型' }}</ParameterLabel> <span>›</span></button></template>
            <div class="model-menu-list">
              <p v-if="loading" :class="{ 'sr-only': modelOptions.length }" role="status">正在读取模型…</p>
              <EmptyState v-else-if="!modelOptions.length" compact>暂无可用模型</EmptyState>
              <button v-for="model in modelOptions" :key="model.versionId" type="button" class="model-menu-option" :class="{ active: selected?.versionId === model.versionId }" @click="emit('model', model.versionId); menu = ''">
                <IconSparkles :size="17" /><span><strong>{{ modelTitle(model) }}</strong></span><span v-if="selected?.versionId === model.versionId">✓</span>
              </button>
            </div>
          </StudioPopover>
          <StudioPopover v-if="creationMethod && methodOptions.length > 1" placement="top-start" :width="204" :show-arrow="false"
            :visible="menu === 'method'" :disabled="disabled" @update:visible="menu = $event ? 'method' : ''" popper-class="creation-control-popover">
            <template #reference>
              <button type="button" class="composer-tool" :disabled="disabled" :aria-label="'创作方式：' + currentMethod.label" data-studio-hint="创作方式">
                <component :is="currentMethod.icon" :size="16" /><ParameterLabel :options="methodOptions.map(item => item.label)">{{ currentMethod.label }}</ParameterLabel>▾
              </button>
            </template>
            <div class="video-method-options">
              <button v-for="option in methodOptions" :key="option.key" type="button" :aria-pressed="currentMethod.key === option.key" @click="chooseMethod(option.key)">
                <component :is="option.icon" :size="18" />{{ option.label }}<IconCheck v-if="currentMethod.key === option.key" class="ml-auto" :size="15" />
              </button>
            </div>
          </StudioPopover>
          <span v-else-if="creationMethod" class="composer-tool"><IconLayoutColumns :size="16" />全能参考</span>
          <button v-if="kind === 'video' && selected?.supportsVideoSample && !projectRequired" type="button"
            class="composer-tool" :aria-pressed="sample" :disabled="disabled || checking || saving" @click="sample = !sample">
            <IconCircleDot v-if="sample" class="sample-selected" :size="16" aria-hidden="true" />
            <IconCircle v-else :size="16" aria-hidden="true" />{{ sourceOutput && sample ? '480p 样片' : '样片' }}
          </button>
          <StudioPopover v-if="kind === 'image' && selected?.referenceRules.roles.reference_image?.maxCount && !selected.referenceRules.roles.reference_image.minCount" placement="top" :width="180" :show-arrow="false" popper-class="creation-control-popover" :visible="menu === 'image-method'" :disabled="disabled" @update:visible="menu = $event ? 'image-method' : ''">
            <template #reference><button type="button" class="composer-tool" :disabled="disabled" aria-label="图片创作方式"><IconLayoutColumns :size="16" /><ParameterLabel :options="['图片编辑', '自由创作']">{{ imageEdit ? '图片编辑' : '自由创作' }}</ParameterLabel>▾</button></template>
            <span class="parameter-label">创作方式</span>
            <div class="parameter-options"><button v-for="edit in [false, true]" :key="String(edit)" type="button" :aria-pressed="Boolean(imageEdit) === edit" :class="{ active: Boolean(imageEdit) === edit }" @click="emit('imageMethod', edit); menu = ''">{{ edit ? '图片编辑' : '自由创作' }}</button></div>
          </StudioPopover>
          <span v-else-if="kind === 'image' && selected" class="composer-image-operation">{{ imageEdit ? '图片编辑' : '文生图' }}</span>
          <StudioPopover v-if="screenFields && !(sourceOutput && sample)" placement="top" :width="280" :disabled="disabled" :visible="menu === 'screen'" @update:visible="menu = $event ? 'screen' : ''" popper-class="creation-control-popover">
            <template #reference><button type="button" class="composer-tool composer-screen-settings" :class="{ 'image-screen-size': kind === 'image' }" :disabled="disabled" :aria-label="screenTitle" :data-studio-hint="screenTitle"><IconMaximize :size="16" /><ParameterLabel :options="screenLabelOptions">{{ screenSummary }}</ParameterLabel></button></template>
            <div class="image-settings">
              <div v-if="editRisk" class="edit-advice">
                <span>如果要编辑原视频，画幅和时长必须跟随原片。仅参考风格或动作时可保留当前设置。</span>
                <button type="button" :disabled="disabled" @click="followSourceVideo">画幅和时长跟随原片</button>
              </div>
              <div v-if="kind === 'image' || !follows" role="group" aria-label="画幅">
                <span class="parameter-label">画幅</span>
                <div class="parameter-options ratio-options">
                  <button v-for="ratio in screenFields.ratios" :key="String(ratio)" type="button" :disabled="disabled || (mappedImageSize && ratio !== 'Auto' && ratio !== 'Custom' && resolutionForRatio(ratio) === undefined)" :aria-pressed="screenRatio === ratio" :class="{ active: screenRatio === ratio }" @click="chooseScreenRatio(ratio)">
                    <span class="ratio-icon-slot"><IconMaximize v-if="['adaptive', 'Auto', 'Custom'].includes(String(ratio))" :size="16" /><span v-else class="ratio-icon" :style="ratioStyle(ratio)"></span></span>{{ kind === 'image' ? displayValue('aspect_ratio', ratio) : ratioLabel(ratio) }}
                    <small v-if="mappedImageSize && resolutionForRatio(ratio) !== valueOf('resolution')">{{ resolutionForRatio(ratio) }}</small>
                  </button>
                </div>
              </div>
              <label v-if="kind === 'image' && screenRatio === 'Custom'" class="parameter-label">自定义宽高像素
                <Input aria-label="自定义宽高像素" placeholder="1536x864" :model-value="String(valueOf('custom_size') ?? '')" :maxlength="12" :disabled="disabled" @update:model-value="emit('parameter', 'custom_size', $event)" />
              </label>
              <div v-else-if="kind === 'video' || screenRatio !== 'Auto'" role="group" :aria-label="kind === 'image' ? '分辨率' : '清晰度'">
                <span class="parameter-label">{{ kind === 'image' ? '分辨率' : '清晰度' }}<span v-if="showResolutionExamples"> · 以 16:9 横屏为例</span></span>
                <div class="parameter-options">
                  <button v-for="level in screenFields.resolutions" :key="String(level)" type="button" :disabled="sample || disabled || Boolean(resolutionIssue('resolution', level))" :data-studio-hint="resolutionIssue('resolution', level) || undefined" :aria-pressed="valueOf('resolution') === level" :class="{ active: valueOf('resolution') === level }" @click="changeParameter('resolution', level)">
                    {{ resolutionLabel(level) }}
                    <small v-if="kind === 'image'">{{ resolutionHint('resolution', level) }}</small>
                    <small v-else-if="seedance25 && !follows">{{ seedanceVideoSize(showResolutionExamples ? '16:9' : String(valueOf('ratio')), String(level)) }}</small>
                  </button>
                </div>
              </div>
            </div>
          </StudioPopover>
          <span v-if="sourceOutput" class="composer-tool source-output-note">{{ editingVideo ? '画幅、时长随原片' : '画幅随原片' }}</span>
          <template v-for="[name, rule] in visibleParameters" :key="name">
            <div v-if="isBatch(name, rule)" class="composer-batch" aria-label="生成数量">
              <button type="button" aria-label="减少生成数量" :disabled="disabled || batchValue(name, rule) <= batchMin(rule)" @click="stepBatch(name, rule, -1)">−</button>
              <span aria-live="polite"><ParameterLabel :options="[batchMax(rule) + ' 张']">{{ batchValue(name, rule) }} 张</ParameterLabel></span>
              <button type="button" :data-studio-hint="`每次最多 ${batchMax(rule)} 张`" aria-label="增加生成数量" :disabled="disabled || batchValue(name, rule) >= batchMax(rule)" @click="stepBatch(name, rule, 1)">＋</button>
            </div>
            <button v-else-if="rule.type === 'boolean' && ['audio', 'generate_audio'].includes(name)" type="button" class="composer-tool" :disabled="disabled" aria-label="生成声音" :aria-pressed="valueOf(name) === true" @click="changeParameter(name, valueOf(name) !== true)"><IconVolume v-if="valueOf(name) === true" :size="16" /><IconVolumeOff v-else :size="16" />{{ displayValue(name, valueOf(name)) }}</button>
            <span v-else-if="name === 'ratio' && frameRatioLocked" class="composer-tool" data-studio-hint="设置首帧后自动跟随画幅"><IconMaximize :size="16" />跟随首帧</span>
            <label v-else-if="kind === 'image' && name === 'resolution' && valueOf('aspect_ratio') === 'Custom'" class="composer-tool">像素
              <input aria-label="自定义宽高像素" placeholder="1536x864" :value="valueOf('custom_size') ?? ''" size="10" maxlength="12" :disabled="disabled" @input="emit('parameter', 'custom_size', ($event.target as HTMLInputElement).value)" />
            </label>
            <StudioPopover v-else placement="top" trigger="click" :width="isRatio(name) ? 224 : isDuration(name) ? 264 : name === 'resolution' && kind === 'image' ? 228 : name === 'bitrate_mode' ? 214 : 180" :show-arrow="false" :visible="menu === name" :disabled="parameterDisabled(name)" @update:visible="menu = $event ? name : ''" :popper-class="kind === 'video' ? 'creation-control-popover creation-video-popover' : isRatio(name) ? 'creation-control-popover creation-ratio-popover' : name === 'quality' ? 'creation-control-popover creation-quality-popover' : name === 'resolution' ? 'creation-control-popover creation-resolution-popover' : 'creation-control-popover'">
              <template #reference><button type="button" class="composer-tool" :class="{ 'composer-duration': isDuration(name), 'extended-duration': isDuration(name) && creationMethod === 'extend' }" :disabled="parameterDisabled(name)" :data-studio-hint="name === 'resolution' && sample ? '样片固定为 480p' : name === 'resolution' && parameterDisabled(name) ? '尺寸由模型自动决定，切换固定比例可选择分辨率' : undefined" :aria-label="parameterLabel(name)"><component :is="modeIcons[String(valueOf(name))] || IconLayoutColumns" v-if="isMode(name)" :size="16" /><IconMaximize v-else-if="isRatio(name)" :size="16" /><IconDiamond v-else-if="['quality', 'bitrate_mode', 'resolution'].includes(name)" :size="16" /><IconClock v-else-if="['duration', 'duration_seconds'].includes(name)" :size="16" /><ParameterLabel :options="parameterLabelOptions(name, rule)">{{ displayValue(name, valueOf(name)) ?? labels[name] ?? name }}</ParameterLabel></button></template>
              <label v-if="!isMode(name)" class="parameter-label">{{ parameterLabel(name) }}</label>
              <div v-if="isDuration(name) && durationChoices(rule).length" class="duration-control video-duration-slider">
                <output>{{ displayValue(name, valueOf(name)) }}</output>
                <input type="range" :min="0" :max="durationChoices(rule).length - 1" :step="1" :value="durationIndex(name, rule)" :disabled="disabled" :aria-label="parameterLabel(name)" :aria-valuetext="String(displayValue(name, valueOf(name)))" @input="setDuration(name, rule, $event)" />
              </div>
              <div v-else-if="rule.enum" class="parameter-options" :class="{ 'ratio-options': isRatio(name), 'quality-options': name === 'quality', 'resolution-options': name === 'resolution' }">
                <button v-for="(value, index) in listedOptions(name, rule)" :key="index" type="button" :aria-pressed="valueOf(name) === value" :disabled="Boolean(resolutionIssue(name, value))" :data-studio-hint="resolutionIssue(name, value) || undefined" :class="{ active: valueOf(name) === value }" @click="changeParameter(name, value)">
                  <component :is="modeIcons[String(value)] || IconLayoutColumns" v-if="isMode(name)" :size="20" /><span v-if="isRatio(name)" class="ratio-icon-slot"><IconMaximize v-if="String(value).toLowerCase() === 'auto'" :size="17" /><span v-else class="ratio-icon" :style="ratioStyle(value)"></span></span><span class="parameter-option-copy">{{ displayValue(name, value) }}<small v-if="mappedImageSize && name === 'quality'">{{ value }}{{ value === 'auto' ? ' · 官方默认' : '' }}</small><small v-if="name === 'bitrate_mode'">{{ value === 'high' ? '压缩较少 · 文件较大' : value === 'standard' ? '压缩较多 · 文件较小' : '' }}</small></span><small v-if="resolutionHint(name, value)">{{ resolutionHint(name, value) }}</small>
                  <small v-if="resolutionIssue(name, value)">{{ valueOf('aspect_ratio') }} 比例无法使用 {{ value }}，可选 2K。</small>
                </button>
              </div>
              <Switch v-else-if="rule.type === 'boolean'" :model-value="valueOf(name) === true" @update:model-value="changeParameter(name, $event)" />
              <ElInputNumber v-else-if="rule.type === 'integer' || rule.type === 'number'" :model-value="typeof valueOf(name) === 'number' ? valueOf(name) as number : undefined" :min="rule.minimum ?? undefined" :max="rule.maximum ?? undefined" :precision="rule.type === 'integer' ? 0 : undefined" @update:model-value="emit('parameter', name, $event)" />
              <Input v-else :model-value="String(valueOf(name) ?? '')" :maxlength="rule.maxLength ?? undefined" @update:model-value="emit('parameter', name, $event)" />
            </StudioPopover>
          </template>
          <StudioPopover v-if="videoOutputFields.length" placement="top" :width="232" :show-arrow="false" popper-class="creation-control-popover" :visible="menu === 'video-settings'" @update:visible="menu = $event ? 'video-settings' : ''">
            <template #reference><button type="button" class="composer-tool" :disabled="disabled">高级设置</button></template>
            <div class="image-settings">
              <div v-for="[name, rule] in videoOutputFields" :key="name">
                <span class="parameter-label">{{ name === 'seed' ? '种子' : name === 'output_format' ? '视频格式' : labels[name] }}</span>
                <div v-if="name === 'bitrate_mode' || name === 'output_format'" class="parameter-options">
                  <button v-for="option in rule.enum" :key="String(option)" type="button" :disabled="disabled" :aria-pressed="valueOf(name) === option" :class="{ active: valueOf(name) === option }" @click="emit('parameter', name, option)">{{ name === 'output_format' ? String(option).toUpperCase() : displayValue(name, option) }}<small v-if="name === 'bitrate_mode'">{{ option === 'high' ? '保留更多细节' : '文件较小' }}</small></button>
                </div>
                <template v-else-if="name === 'seed'">
                  <div class="parameter-options ratio-options" role="group" aria-label="种子模式">
                    <button type="button" :disabled="disabled" :class="{ active: fixedSeed === undefined }" :aria-pressed="fixedSeed === undefined" @click="emit('parameter', name, undefined)">随机</button>
                    <button type="button" :disabled="disabled" :class="{ active: fixedSeed !== undefined }" :aria-pressed="fixedSeed !== undefined" @click="emit('parameter', name, fixedSeed ?? Math.max(0, rule.minimum ?? 0))">固定种子</button>
                  </div>
                  <input v-if="fixedSeed !== undefined" class="seed-input" type="number" aria-label="种子数值" :disabled="disabled" step="1" :min="Math.max(0, rule.minimum ?? 0)" :max="rule.maximum ?? undefined" :value="fixedSeed" @change="commitSeed" />
                </template>
                <Switch v-else-if="rule.type === 'boolean'" :aria-label="labels[name]" :disabled="disabled" :model-value="valueOf(name) === true" @update:model-value="changeParameter(name, $event)" />
              </div>
            </div>
          </StudioPopover>
          <StudioPopover v-if="advancedImageFields.length" placement="top" :width="264" :show-arrow="false" popper-class="creation-control-popover" :visible="menu === 'image-settings'" @update:visible="menu = $event ? 'image-settings' : ''">
            <template #reference><button type="button" class="composer-tool" :disabled="disabled">输出设置{{ valueOf('background') === 'transparent' ? ' · 透明背景' : '' }}</button></template>
            <div class="image-settings image-output-settings">
              <div v-for="[name, rule] in advancedImageFields" :key="name" role="group" :aria-label="labels[name]">
                <span class="parameter-label">{{ labels[name] }}</span>
                <div v-if="rule.enum" class="parameter-options">
                  <button v-for="option in listedOptions(name, rule)" :key="String(option)" type="button"
                    :aria-pressed="valueOf(name) === option" :class="{ active: valueOf(name) === option }"
                    :disabled="disabled || incompatible(name, option)" @click="emit('parameter', name, option)">
                    {{ imageOption(name, option) }}
                  </button>
                </div>
                <small v-if="name === 'background' && rule.enum?.includes('transparent')" class="background-hint">
                  {{ valueOf('output_format') === 'jpeg' ? '如需透明背景，请先切换到 PNG 或 WebP。' : '透明背景仅支持 PNG 和 WebP。' }}
                </small>
                <div v-if="name === 'output_compression' && !rule.enum" class="duration-control">
                  <output>{{ valueOf(name) ?? 100 }}%</output>
                  <input type="range" :aria-label="labels[name]" :aria-valuetext="`${valueOf(name) ?? 100}%`"
                    :min="rule.minimum ?? 0" :max="rule.maximum ?? 100" step="1"
                    :value="valueOf(name) ?? 100" :disabled="disabled"
                    @input="emit('parameter', name, ($event.target as HTMLInputElement).valueAsNumber)" />
                </div>
              </div>
            </div>
          </StudioPopover>
          </div>
          </div>
          <button v-if="overflowing" class="composer-tool-arrow" type="button" aria-label="向右滚动参数栏" :disabled="!canScrollRight" @click="scrollTools(1)"><IconChevronRight :size="16" /></button>
        </div>
      </div>
      <slot v-if="projectRequired && !selected" name="video" :label="referenceVideoLabel"><button v-if="kind === 'video'" type="button" class="composer-video-reference" :disabled="disabled" aria-label="添加参考视频" @click="reference('asset', $event)"><IconPlus :size="18" /><span>{{ referenceVideoLabel }}</span></button></slot>
      <div class="composer-submit" :class="{ 'has-frame-issue': frameIssue && estimatedCost }">
        <StudioPopover v-if="frameIssue && !jobBusy && !checking && !activeTask" placement="top-end" :width="278"
          :show-arrow="false" :visible="menu === 'resolveFrames'" :disabled="disabled"
          @update:visible="menu = $event ? 'resolveFrames' : ''" popper-class="creation-control-popover">
          <template #reference>
            <button type="button" class="composer-generate frame-resolve" :disabled="disabled || saving" :aria-description="frameIssue">
              <strong>调整参考用途</strong><span>{{ missingFirstFrame ? '需要首帧' : '当前模型不支持混用' }}</span>
            </button>
          </template>
          <div class="video-method-options">
            <p class="frame-explanation">{{ frameIssue }}</p>
            <button type="button" @click="menu = ''; emit('restoreReferences')">全部改为参考</button>
            <button v-if="!missingFirstFrame" type="button" data-studio-hint="移除普通参考及其对应标签"
              @click="menu = ''; emit('keepFrames')">仅保留首尾帧</button>
          </div>
        </StudioPopover>
        <button v-else-if="needsSourceVideo && !jobBusy && !checking && !activeTask" type="button" class="composer-generate" :disabled="disabled || saving" @click="emit('sourceVideo', $event.currentTarget as HTMLElement)">
          <strong>{{ creationMethod === 'extend' ? '选择待延长视频' : '选择待编辑视频' }}</strong>
        </button>
        <ElTooltip v-else ref="generationTooltip" placement="top" :offset="10" :show-after="280" :hide-after="60"
          :popper-style="overEstimate ? { visibility: 'hidden' } : {}"
          :disabled="!generationHint" :content="generationHint" :enterable="false"
          :popper-options="{ strategy: 'fixed', modifiers: [{ name: 'preventOverflow', options: { padding: 12 } }] }"
          popper-class="composer-generation-hint">
          <div class="generate-surface" @pointerleave="overEstimate = false">
            <button type="button" class="composer-generate" :aria-description="generationHint" :aria-busy="checking || jobBusy || checkingReferences" :disabled="Boolean(generationBlock) || Boolean(materialLabel) || checkingReferences || disabled || saving || checking || jobBusy || activeTask || (!projectRequired && (!selected || Boolean(sizeIssue)))" @click="projectRequired ? emit('project') : emit('generate')">
              <strong>{{ projectRequired ? '选择项目' : checking ? (jobLabel || '提交中…') : jobBusy ? (jobLabel || '等待启动') : activeTask ? '已提交' : materialLabel ? materialLabel : checkingReferences ? '检查素材…' : needsEditInstructions ? '填写修改说明' : generationLabel }}<span v-if="checking || (jobBusy && jobSpinning !== false)" class="generate-spinner" aria-hidden="true"></span></strong>
            </button>
            <button v-if="retryMaterial && !projectRequired && !checking && !jobBusy && !activeTask" type="button" class="material-retry" @click.stop="emit('retryMaterial')">重新检查</button>
            <span v-else-if="estimatedCost && !projectRequired && !checking && !jobBusy && !activeTask" class="composer-estimate" aria-live="polite" @pointerenter="overEstimate = true" @pointerleave="overEstimate = false">{{ estimatedCost }} <slot name="estimate-info" /></span>
          </div>
        </ElTooltip>
      </div>
      </div>
      <div v-if="sizeIssue" class="composer-size-error" role="alert">
        <template v-if="canKeepRatioAt2K">
          <span>{{ valueOf('aspect_ratio') }} 比例无法使用 {{ valueOf('resolution') }}。</span>
          <button type="button" :disabled="disabled" @click="changeParameter('resolution', '2K')">保留 {{ valueOf('aspect_ratio') }}，改用 2K</button>
        </template>
        <span v-else>{{ sizeIssue }}</span>
      </div>
      <slot name="notices" />
    </div>
  </div>
</template>

<style scoped>
.composer-size-error button { color:var(--foreground); background:var(--surface-hover); border:1px solid var(--border); border-radius:6px; padding:4px 8px; cursor:pointer; }
.composer-size-error { display:flex; align-items:center; flex-wrap:wrap; gap:6px; margin:6px 4px 0; color:var(--el-color-danger); font-size:12px; line-height:1.5; }
.creation-composer-bar { display:flex; align-items:stretch; gap:7px; width:100%; text-align:left; }
.composer-mode-rail { display:flex; flex-direction:column; flex:0 0 70px; align-self:stretch; padding:4px; border-radius:25px; background:var(--surface); box-shadow:0 3px 6px #0002; }
.composer-mode-rail button { display:grid; justify-items:center; align-content:center; flex:1; gap:5px; min-height:49px; border:0; border-radius:21px; background:transparent; color:var(--muted-foreground); font-size:11px; cursor:pointer; }
.composer-mode-rail button.selected { background:var(--surface-raised); color:var(--foreground); font-weight:650; }
.composer-main-panel { display:flex; flex-direction:column; flex:1; min-width:0; padding:4px; gap:0; background:var(--surface); border:0; border-radius:25px; box-shadow:0 4px 10px #0002; }
.composer-entry-surface { position:relative; display:flex; align-items:flex-end; width:100%; gap:8px; padding:8px; border-radius:21px; background:var(--surface-raised); }
.composer-selected-images { --composer-thumbnail-size:48px; display:flex; align-items:center; flex:none; gap:8px; width:max-content; padding:4px 8px; }
.composer-tool-arrow:disabled { opacity:.4; cursor:default; }
.composer-input-tools { flex:1; min-width:0; display:flex; flex-direction:column; }
.composer-input-tools textarea { width:100%; flex:none; min-height:49px; max-height:min(320px, 45dvh); overflow-y:auto; scrollbar-width:thin; scrollbar-color:var(--muted-foreground) transparent; resize:none; border:0; outline:none; background:transparent; color:var(--foreground); font:inherit; font-size:14px; line-height:1.5; }
.composer-toolbar { flex-wrap:nowrap; padding-top:6px; }
.composer-tool-strip { --parameter-gap:4px; display:flex; align-items:center; gap:var(--parameter-gap); min-width:0; }
.composer-tool-row { flex:1; min-width:0; overflow-x:auto; scrollbar-width:none; }
.composer-tool-content { display:flex; align-items:center; flex-wrap:nowrap; gap:var(--parameter-gap); width:max-content; }
.composer-tool-arrow { display:grid; place-items:center; flex:0 0 24px; height:32px; padding:0; border:0; border-radius:6px; background:var(--surface-hover); color:var(--foreground); cursor:pointer; }
.composer-tool-row::-webkit-scrollbar { display:none; }
.composer-reference-tools { display:flex; border-radius:8px; background:var(--surface-hover); }
.composer-reference-tools button { display:flex; align-items:center; padding:5px; border:0; background:transparent; color:var(--foreground); cursor:pointer; }
.composer-tool { display:inline-flex; align-items:center; justify-content:flex-start; text-align:left; gap:3px; white-space:nowrap; inline-size:max-content; min-height:34px; flex:none; border:0; border-radius:8px; padding:4px 7px; background:var(--surface-hover); color:var(--foreground); font-size:12px; font-weight:600; cursor:pointer; }

.composer-model > svg { color:var(--primary); flex-shrink:0; }
.composer-model > span:last-child { margin-left:auto; }
.composer-overflow { margin-left:auto; }
.composer-reference-tools { flex-shrink:0; height:34px; }
.reference-count { font-size:10px; }
.composer-model :deep(.el-select__wrapper) { min-height:28px; background:var(--surface-hover); border-radius:8px; box-shadow:none; }
.composer-page { padding:4px 6px; }
.source-output-note { cursor:default; }
.edit-advice { display:grid; gap:8px; padding:10px; font-size:12px; line-height:1.6; border-radius:9px; background:var(--surface); color:var(--foreground); }
.edit-advice button { border:1px solid var(--border); background:var(--surface-raised); color:var(--foreground); padding:6px; border-radius:7px; font-weight:600; }
.composer-screen-settings { font-variant-numeric:tabular-nums; }
.seed-input {
  display:block; box-sizing:border-box; width:100%; height:32px; margin-top:8px; padding:0 9px;
  border:1px solid var(--border); border-radius:6px; background:var(--surface); color:var(--foreground);
  font-family:inherit; font-size:13px; line-height:19px; font-variant-numeric:tabular-nums;
}
.is-video .composer-overflow { padding:4px; }
.composer-video-reference { display:flex; flex-direction:column; justify-content:space-between; align-items:flex-start; flex:0 0 78px; height:90px; padding:10px; border:1px solid var(--border); border-radius:12px; color:var(--foreground); background:linear-gradient(var(--surface),var(--surface-hover)); cursor:pointer; font-size:12px; font-weight:650; }
@media(max-width:650px) { .composer-video-reference { flex-basis:52px; padding:7px; font-size:10px; } }
.composer-generate { display:grid; align-content:center; justify-items:center; gap:4px; width:100%; flex:1 0 auto; min-height:44px; border:0; border-radius:13px; background:var(--primary); color:var(--primary-foreground); box-shadow:0 3px 0 color-mix(in srgb,var(--primary) 65%,black); font-size:12px; cursor:pointer; }
.generate-surface { position:relative; display:grid; flex:1; align-content:center; justify-items:center; gap:2px; border-radius:13px; background:var(--primary); color:var(--primary-foreground); box-shadow:0 3px 0 color-mix(in srgb,var(--primary) 65%,black); }
.generate-surface .composer-generate { min-height:0; box-shadow:none; background:transparent; }
.generate-surface .composer-generate:disabled { pointer-events:none; }
.generate-surface:has(.composer-generate:disabled) { cursor:not-allowed; }
.generate-surface .composer-generate::after { content:""; position:absolute; inset:0; border-radius:13px; }
.composer-estimate { display:flex; align-items:center; justify-content:center; font-size:11px; gap:2px; pointer-events:none; }
.generate-surface .material-retry, .generate-surface .composer-estimate { height:20px; min-height:20px; line-height:20px; }
.material-retry { position:relative; z-index:1; font-size:11px; padding:0 5px; cursor:pointer; text-decoration:underline; }
.composer-submit:has(.generate-surface), .composer-submit.has-frame-issue { flex-basis:168px; }
.composer-generate strong { display:flex; align-items:center; gap:6px; font-weight:700; }
.composer-generate .generate-spinner { width:12px; height:12px; border:2px solid currentColor; border-right-color:transparent; border-radius:50%; animation:generate-spin .7s linear infinite; }
.composer-generate[aria-busy="true"] { cursor:wait; }
@keyframes generate-spin { to { transform:rotate(360deg); } }
.composer-generate span { font-size:11px; }
.is-saving button:disabled { opacity:1; }
button:disabled { opacity:.45; cursor:not-allowed; }
.composer-input-tools textarea:focus-visible { outline:none; }
.parameter-label { display:block; margin-bottom:10px; color:var(--foreground); }
.parameter-chevron { color:var(--muted-foreground); }
@media(max-width:650px) { .composer-mode-rail { flex-basis:54px; } .composer-main-panel { padding:9px; gap:7px; } .composer-save span { display:none; } }
.parameter-options, .model-menu-list { display:grid; gap:2px; }
.parameter-options button, .model-menu-option {
  display:flex; align-items:center; gap:8px; width:100%; min-height:34px;
  padding:7px 10px; border:0; border-radius:6px; background:transparent;
  color:var(--foreground); font-size:13px; line-height:19px; font-weight:500; text-align:left; cursor:pointer;
}
.parameter-options button:disabled { cursor:not-allowed; }
:is(.parameter-options button,.model-menu-option):is(:hover,:focus-visible,.active):enabled { background:var(--studio-highlight); }
.ratio-options { grid-template-columns:repeat(2,minmax(0,1fr)); gap:2px 4px; }
.ratio-options .parameter-option-copy { white-space:nowrap; }
.ratio-icon-slot { display:grid; place-items:center; flex:0 0 16px; color:var(--muted-foreground); }
.ratio-icon { display:inline-block; width:16px; height:12px; border:1px solid currentColor; border-radius:2px; }
.parameter-options small {
  font-size:12px; line-height:17px; font-weight:400; color:var(--muted-foreground);
}
.parameter-options button > small { margin-left:auto; }
.creation-resolution-popover .resolution-options button { align-items:flex-start; flex-direction:column; gap:1px; }
.creation-resolution-popover .resolution-options small { margin-left:0; }
.parameter-option-copy small { display:block; margin-top:2px; }
.model-menu-list { max-height:320px; overflow:auto; }
.model-menu-option > span:first-of-type { min-width:0; flex:1; overflow-wrap:anywhere; }
.model-menu-option strong { display:block; font-weight:600; }
.model-menu-option > svg { flex:none; color:var(--muted-foreground); }
.composer-image-operation { white-space:nowrap; font-size:12px; color:var(--muted-foreground); }
.composer-batch { flex-shrink:0; height:34px; display:flex; align-items:center; column-gap:2px; background:var(--surface-hover); border-radius:8px; font-size:12px; }
.composer-batch button { border:0; padding:6px 5px; color:var(--foreground); background:transparent; cursor:pointer; }
.composer-submit { flex:0 0 144px; display:flex; flex-direction:column; gap:6px; align-self:stretch; margin-inline-start:auto; }
.sample-selected { color:var(--primary); }
@media(max-width:650px) {
  .composer-entry-surface { flex-wrap:wrap; }
  .composer-input-tools { flex-basis:100%; }
}
</style>

<style scoped>
/* 引用区与输入区分别成层，尺寸与参考图保持一致。 */
.composer-entry-surface { min-height:112px; }
.composer-tool,.composer-reference-tools,.composer-image-operation { white-space:nowrap; font-size:12px; color:var(--muted-foreground); }
.image-settings { display:grid; gap:10px; max-height:min(60dvh, 440px); overflow-y:auto; }
.composer-batch { min-height:28px; height:28px; border-radius:6px; }
.composer-reference-tools > button, .composer-batch > button { border-radius:inherit; }

.composer-input-tools textarea { min-height:58px; padding:0 4px; }

.composer-video-reference { flex-basis:80px; height:80px; }
/* 空输入时操作区居中；输入增高后沿用底部对齐，不随文字向上漂移。 */
.composer-entry-surface:has(.tiptap p:only-child > br:only-child) > .composer-video-reference,
.composer-entry-surface:has(.tiptap p:only-child > br:only-child) > :deep(.reference-video-item),
.composer-entry-surface:has(textarea:placeholder-shown) > .composer-video-reference { align-self:center; }
@media(max-width:650px) { .composer-entry-surface { gap:6px; padding:6px; } }
:global(.dark .composer-main-panel),:global(.dark .composer-mode-rail) { background:#1d1f20; }
:global(.dark .composer-entry-surface) { background:#262829; }
:global(.dark .composer-tool),:global(.dark .composer-reference-tools),:global(.dark .composer-batch) { background:#303233; }
</style>

<style>
.creation-control-popover.studio-popover {
  padding:6px;
}
.creation-control-popover .parameter-label {
  display:block; margin:0; padding:4px 10px 6px;
  font-size:12px; line-height:16px; font-weight:400; color:var(--muted-foreground);
}
.creation-control-popover input[type="text"], .creation-control-popover input[placeholder] {
  height:32px; padding:0 10px; border-radius:6px; font-size:13px;
}
.creation-control-popover .duration-control {
  display:flex; align-items:center; gap:10px; padding:2px 10px 5px;
}
.creation-quality-popover .quality-options button,
.image-output-settings .parameter-options button {
  min-height:32px; padding:5px 10px; font-size:13px; line-height:18px;
}
.creation-quality-popover .quality-options small {
  margin-top:1px; font-size:12px; line-height:16px;
}
.creation-control-popover .image-output-settings { gap:12px; }
.background-hint { display:block; margin-top:6px; font-size:12px; line-height:1.5; color:var(--muted-foreground); }
.creation-control-popover .image-output-settings .duration-control {
  padding:0 10px 4px; gap:8px;
}
.image-output-settings .duration-control output {
  flex:0 0 4ch; font-size:13px; line-height:18px;
}
.video-duration-slider output { flex:0 0 6em; white-space:nowrap; }
.duration-control output { min-width:28px; font-size:13px; font-variant-numeric:tabular-nums; }
.creation-control-popover .duration-control input {
  flex:1; min-width:0; height:26px; padding:0; border:0; box-shadow:none;
  appearance:auto; accent-color:var(--primary); background:transparent; cursor:ew-resize;
}
.duration-control input:focus-visible { outline:2px solid var(--focus); outline-offset:2px; }
.composer-video-reference span { font-size:11px; }
/* 弹层挂载在创作栏外，与栏内操作共享悬停反馈。 */
@media (hover: hover) {
  :is(.creation-composer-bar, .creation-control-popover, .creation-reference-popover,
      .reference-scope-menu, .reference-sort-menu, .prompt-element-suggestions,
      .prompt-reference-preview, .creation-expanded)
    button:enabled:not([aria-disabled="true"]):where(:not(.reference-enlarge, .composer-generate, .cost-info)):hover {
    background-color: color-mix(in srgb, var(--foreground) 6%, var(--surface-hover));
    cursor: pointer;
  }

  .composer-submit > .composer-generate:enabled:hover,
  .generate-surface:hover:has(> .composer-generate:enabled) {
    background-color: color-mix(in srgb, var(--primary) 92%, white);
  }

  .creation-composer-bar button.composer-video-reference:enabled:hover {
    border-color: color-mix(in srgb, var(--foreground) 18%, var(--border));
  }

  .creation-composer-bar :is(textarea:enabled:not([readonly]), [contenteditable="true"], .prompt-element-tag):hover,
  .creation-control-popover input:enabled:hover {
    background-color: color-mix(in srgb, var(--foreground) 4%, transparent);
  }

  .creation-control-popover .duration-control:has(input:enabled:hover) {
    border-color: color-mix(in srgb, var(--foreground) 18%, var(--border));
  }
}

@media (hover: hover) and (prefers-reduced-motion: no-preference) {
  :is(.creation-composer-bar, .creation-control-popover, .creation-reference-popover,
      .reference-scope-menu, .reference-sort-menu, .prompt-element-suggestions,
      .prompt-reference-preview, .creation-expanded)
    :where(button, input, textarea, [contenteditable="true"], .duration-control, .generate-surface) {
    transition: background-color 140ms ease-out, border-color 140ms ease-out;
  }
}
</style>

<style scoped>
.frame-explanation { padding:6px 10px; margin:0; color:var(--muted-foreground); font-size:12px; line-height:1.6; }
.composer-generate.frame-resolve { background:var(--surface-hover); color:var(--foreground); box-shadow:none; }
.frame-resolve span { color:var(--muted-foreground); }
.video-method-options { display:grid; gap:2px; }
.video-method-options button { display:flex; align-items:center; gap:8px; padding:0 10px; height:36px; border:0; border-radius:9px; background:transparent; color:var(--foreground); font-size:13px; font-weight:600; cursor:pointer; }
.video-method-options button:is(:hover,:focus-visible) { background:var(--surface-hover); }
.video-method-options button[aria-pressed=true] svg:last-child { margin-left:auto; color:var(--primary); }
</style>
