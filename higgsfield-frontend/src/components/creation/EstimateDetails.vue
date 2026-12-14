<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElTooltip } from 'element-plus'
import { IconInfoCircle } from '@tabler/icons-vue'
import type { ModelCapability } from '@/api/creation'
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from '@/components/ui/sheet'

const props = defineProps<{ model: ModelCapability; models: ModelCapability[]; amount: string; steps: string[]; materials: string[]; referenceOnly?: boolean }>()
const modelCode = computed(() => props.model.requestPreview?.model)
const title = computed(() => props.referenceOnly ? '查看同规格成片参考价' : '查看本次费用预估')
const trigger = ref<HTMLButtonElement>()
const hintOffset = ref(10)
function positionHint(event: Event) {
  const icon = event.currentTarget as HTMLElement
  const surface = icon.closest('.generate-surface')
  hintOffset.value = 10 + (surface ? icon.getBoundingClientRect().top - surface.getBoundingClientRect().top : 0)
}
// 素材详情是全屏对话框，费用抽屉留在它的焦点范围内。
const portalTarget = computed(() => trigger.value?.closest<HTMLElement>('.asset-preview-dialog') ?? undefined)
const editions = [
  { name: 'Nova', alias: 'mm-nova-sd-2.5' },
  { name: 'Eva', alias: 'mm-eva-sd-2.5' },
]
function matches(model: ModelCapability, alias: string) {
  return model.requestPreview?.model === alias || model.menuMeta.aliases.includes(alias)
}
const seedanceTable = computed(() => {
  if (!editions.some(edition => matches(props.model, edition.alias))) return
  const prices = new Map<string, string>()
  const resolutions = new Set<string>()
  const currencies = new Set<string>()
  for (const { name, alias } of editions) {
    const model = matches(props.model, alias) ? props.model :
      props.models.find(candidate => matches(candidate, alias) && candidate.requestPreview?.native === props.model.requestPreview?.native)
    for (const { dimensions, platformRate } of model?.availableVariants ?? []) {
      if (!dimensions.resolution || typeof dimensions.has_video_input !== 'boolean' || !platformRate) continue
      const quantity = Number(platformRate.unitQuantity)
      if (!(quantity > 0)) continue
      const resolution = dimensions.resolution.toLowerCase()
      resolutions.add(resolution)
      currencies.add(platformRate.currency)
      const price = Number(platformRate.unitPrice) * 1_000_000 / quantity
      prices.set([resolution, name, dimensions.has_video_input].join('/'), price.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 6 }) + ' ' + platformRate.currency)
    }
  }
  const columns = editions.flatMap(({ name }) => [false, true].map(video => ({
    label: name + (video ? ' 有参考视频' : ' 无参考视频'), key: name + '/' + video,
  })))
  const currency = currencies.size === 1 ? [...currencies][0] : undefined
  const order = ['480p', '720p', '1080p', '4k']
  const rows = [...resolutions].sort((a,b) => order.indexOf(a) - order.indexOf(b)).map(resolution => ({
    label: resolution === '4k' ? '4K' : resolution,
    cells: columns.map(column => {
      const value = prices.get(resolution + '/' + column.key)
      return value && currency ? value.split(' ')[0] : value ?? '—'
    }),
  }))
  return {
    heading: '输出分辨率', caption: '平台单价（' + (currency ? currency + ' / ' : '') + '百万 token）',
    columns: columns.map(column => column.label), rows,
  }
})

function formatPrice(price: number) {
  return price.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 8 })
}

const pricingTable = computed(() => {
  if (seedanceTable.value) return seedanceTable.value
  const variants = props.model.availableVariants ?? []
  const image = variants.find(v => Object.keys(v.dimensions).length === 0)?.imageTokenPrice
  if (image) {
    const prices = image.perToken
    const perMillion = (rate: string) => formatPrice(Number(rate) * 1_000_000)
    const text = perMillion(prices.text_input)
    const output = perMillion(prices.output)
    return {
      heading: '生成方式', caption: '平台单价（' + image.currency + ' / 百万 token）',
      columns: ['文本输入', '图片输入', '图片输出'],
      rows: [
        { label: '纯文生图', cells: [text, '不适用', output] },
        { label: '使用参考图或编辑原图', cells: [text, perMillion(prices.image_input), output] },
      ],
    }
  }
  const columns = new Set<string>()
  const rows = variants.flatMap(({ dimensions, mediaPrice }) => {
    if (!dimensions.resolution || !mediaPrice?.items.length) return []
    const values = new Map<string, string>()
    for (const item of mediaPrice.items) {
      const imageTier = item.code === 'input_images'
      const start = Number(item.start)
      const end = item.end === null ? null : Number(item.end)
      const unit = imageTier ? '张' : '秒'
      let label = imageTier ? '参考图' : '视频'
      if (end !== null) label += start ? '第 ' + (start + 1) + '～' + end + ' ' + unit : '前 ' + end + ' ' + unit
      else if (start) label += '第 ' + (start + 1) + ' ' + unit + '起'
      label += '（每' + unit + '）'
      columns.add(label)
      if (Number(item.unitQuantity) > 0)
        values.set(label, formatPrice(Number(item.unitPrice) / Number(item.unitQuantity)) + ' ' + mediaPrice.currency)
    }
    return [{ label: dimensions.resolution, values }]
  })
  return {
    heading: '输出分辨率', caption: '平台单价', columns: [...columns],
    rows: rows.map(row => ({ label: row.label, cells: [...columns].map(key => row.values.get(key) ?? '—') })),
  }
})
</script>

<template>
  <Sheet>
    <ElTooltip placement="top" :offset="hintOffset" :show-after="280" :hide-after="0" :enterable="false"
      :content="title" :trigger="['hover', 'focus']" popper-class="composer-generation-hint"
      :popper-options="{ modifiers: [{ name: 'preventOverflow', options: { padding: 12 } }] }">
      <SheetTrigger as-child>
        <button ref="trigger" type="button" class="cost-info" :aria-label="title" @pointerenter="positionHint" @focus="positionHint"><IconInfoCircle :size="15" /></button>
      </SheetTrigger>
    </ElTooltip>
    <SheetContent :portal-target="portalTarget" side="right" class="cost-sheet" close-label="关闭费用预估">
      <header class="quote-head"><div><SheetTitle class="quote-title">{{ referenceOnly ? '同规格成片参考价' : '本次费用预估' }}</SheetTitle>
      <SheetDescription class="quote-model">{{ model.displayName }}</SheetDescription></div>
      <p class="cost-total">{{ amount }}</p></header>
      <section><h3>基础公式</h3>
        <dl class="formula base-formulas">
          <template v-if="modelCode === 'mm-imagen2'">
            <dt>输入用量估算</dt>
            <dd>文本 token ≈ 向上取整（ASCII 字符数 ÷ 4 + 其他字符数）</dd>
            <dd>每张输入图按缩放后 32 × 32 像素网格估算，按比例限制和 1,536 格预算调整。输入图 token ≈ 最终列数 × 行数。</dd>
            <dt>文生图</dt>
            <dd>预计金额 =（文本 token × 文本输入单价 + 单张输出 token × 张数 × 图片输出单价）÷ 1,000,000</dd>
            <dt>图片编辑或使用参考图</dt>
            <dd>预计金额 = 文生图费用 + 所有输入图的 token 合计 × 图片输入单价 ÷ 1,000,000</dd>
            <dt>单张输出用量</dt>
            <dd>低、中、高画质网格长边分别取 16、48、96。短边 = 就近取整（网格长边 × 像素短边 ÷ 像素长边），恰好一半取偶数。</dd>
            <dd>单张输出 token = 向上取整［网格长边 × 网格短边 ×（2,000,000 + 输出宽 × 输出高）÷ 4,000,000］</dd>
          </template>
          <template v-else-if="modelCode === 'mm-h3'">
            <dt>无参考视频或每段均为整数秒</dt>
            <dd>预计时长 = 输出秒数 + 参考视频总秒数</dd>
            <dt>参考视频含小数秒</dt>
            <dd>时长下限 = 输出秒数 + 各段参考视频分别向下取整后的秒数之和</dd>
            <dd>时长上限 = 输出秒数 + 各段参考视频分别向上取整后的秒数之和</dd>
            <dt>视频费用</dt>
            <dd>视频费用 = 预计时长 × 所选分辨率的每秒单价</dd>
            <dt>参考图费用</dt>
            <dd>每档费用 = 落入该档的图片张数 × 该档每张单价</dd>
            <dt>本次合计</dt>
            <dd>预计金额 = 视频费用 + 各档参考图费用之和</dd>
            <dd>有区间时，分别代入时长下限和上限，图片费用相同。</dd>
          </template>
          <template v-else>
            <dt>无参考视频</dt>
            <dd>预计帧数 = 输出秒数 × 24 + 1</dd>
            <dd>预计 token = 向下取整（预计帧数 × 输出宽 × 输出高 ÷ 1024）</dd>
            <dt>有参考视频</dt>
            <dd>普通用量 =（参考视频总秒数 + 输出秒数）× 输出宽 × 输出高 × 24 ÷ 1024</dd>
            <dd>最低参考时长 = 向上取整（输出秒数 × 2 ÷ 3）</dd>
            <dd>最低用量 = 四舍五入［（最低参考时长 + 输出秒数）× 输出宽 × 输出高 × 24 ÷ 1024］</dd>
            <dd>预计 token = 取较大值（普通用量，最低用量）</dd>
            <dt>本次合计</dt>
            <dd>预计金额 = 预计 token ÷ 1,000,000 × 对应档位的每百万 token 单价</dd>
          </template>
        </dl>
      </section>
      <section><h3>本次怎么算</h3>
        <ol v-if="steps.length" class="formula"><li v-for="(step, i) in steps" :key="i">{{ step }}</li></ol>
        <p v-else>{{ amount }}</p>
      </section>
      <section><h3>本次参考素材</h3>
        <ul v-if="materials.length"><li v-for="(material, i) in materials" :key="i">{{ material }}</li></ul>
        <p v-else>未添加参考素材</p>
      </section>
      <section class="rules"><h3>计费规则</h3>
        <template v-if="modelCode === 'mm-imagen2'">
          <p>单价均按每百万 token 计。文本字数和输入图网格为平台近似估算，实际用量以供应商回执为准。</p>
          <p>低、中、高画质的网格长边分别为 16、48、96。短边按图片宽高比取最近整数，恰好一半时取偶数。</p>
          <p>自动画质按低画质到高画质显示区间。自动尺寸按支持尺寸的用量范围估算。</p>
        </template>
        <template v-else-if="modelCode === 'mm-h3'">
          <p>没有参考视频时，参考视频秒数取 0。首帧、尾帧和参考图均按图片档位计费，免费档单价为 0。参考音频免费。</p>
          <p>小数秒按每段相邻的整数秒估算。区间仅供参考，供应商的取整方式尚未确认，实际费用以回执为准。</p>
        </template>
        <template v-else>
          <p>按当前模型、分辨率及是否有参考视频选价。输出宽、高以像素计，帧率按 24 帧/秒估算。样片按 480p，自动时长或自动画幅按可选范围估算。</p>
          <p>无参考视频时，根据平台历史任务回执多估 1 帧。有参考视频时，按实际输入总时长估算，不额外加帧。普通用量低于最低用量时，增加短视频可能不会改变预估金额。</p>
        </template>
      </section>
      <details><summary>{{ seedanceTable ? '查看 Seedance 2.5 平台收费标准' : '查看该模型的平台收费标准' }}</summary>
        <div v-if="pricingTable.rows.length" class="rate-comparison">
          <table>
            <caption>{{ pricingTable.caption }}</caption>
            <thead><tr><th scope="col">{{ pricingTable.heading }}</th><th v-for="column in pricingTable.columns" :key="column" scope="col">{{ column }}</th></tr></thead>
            <tbody><tr v-for="row in pricingTable.rows" :key="row.label">
              <th scope="row">{{ row.label }}</th><td v-for="(cell, index) in row.cells" :key="index">{{ cell }}</td>
            </tr></tbody>
          </table>
        </div>
        <p v-else>暂无平台报价</p>
      </details>
      <p class="cost-note">生成前按当前设置估算。任务完成后，可在生成详情查看实际用量与费用。</p>
    </SheetContent>
  </Sheet>
</template>

<style scoped>
.cost-info { pointer-events:auto; position:relative; z-index:1; display:inline-grid; place-items:center; width:22px; height:22px; padding:0; border:0; background:transparent; color:inherit; border-radius:50%; cursor:pointer; }
.cost-info:hover,.cost-info:focus-visible { background:color-mix(in srgb,currentColor 9%,transparent); }
.cost-info:focus-visible { outline:2px solid currentColor; outline-offset:1px; }
.cost-info:hover :deep(svg),.cost-info:focus-visible :deep(svg) { stroke-width:2.25; }
:global(.cost-sheet.cost-sheet) {
  box-sizing:border-box; width:min(860px, 100vw); max-width:none; padding:24px clamp(16px, 3vw, 32px);
  overflow-y:auto; background:var(--background); color:var(--foreground); font-size:12px; line-height:1.6;
}
.quote-head { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:0 28px 16px 0; border-bottom:1px solid var(--border); }
.quote-title,.cost-total,.cost-sheet h3,.cost-sheet summary { font-size:13px; font-weight:650; line-height:1.5; }
.quote-model,.cost-note { color:var(--muted-foreground); font-size:12px; }
.cost-total { text-align:right; font-variant-numeric:tabular-nums; }
.cost-sheet section,.cost-sheet details { margin:18px 0 0; }
.cost-sheet h3 { margin:0 0 7px; }
.formula { margin:0; padding:12px 16px; background:var(--muted); border:1px solid var(--border); border-radius:12px; list-style:none; }
.base-formulas dt { font-weight:650; }
.base-formulas dd + dt { margin-top:8px; }
.base-formulas dd { margin:2px 0 0; }
.base-formulas dd,.formula li { font-family:ui-monospace,Consolas,monospace; line-height:1.7; overflow-wrap:anywhere; }
.formula li + li { margin-top:5px; }
.cost-sheet section ul { list-style:disc; padding-left:18px; overflow-wrap:anywhere; }
.rules p + p { margin-top:6px; }
.cost-sheet details { padding-block:12px; border-block:1px solid var(--border); }
.cost-sheet summary { cursor:pointer; }
.cost-sheet table { width:100%; border-collapse:collapse; margin-top:8px; font-size:12px; font-variant-numeric:tabular-nums; }
.cost-sheet th,.cost-sheet td { padding:7px 8px; text-align:left; border-bottom:1px solid var(--border); }
.cost-sheet th { color:var(--muted-foreground); font-weight:600; }
.cost-sheet tr > :last-child { text-align:right; white-space:nowrap; }
.cost-sheet tbody tr:last-child td { border-bottom:0; }
.rate-comparison { overflow-x:auto; }
.rate-comparison table { min-width:500px; }
.rate-comparison caption { text-align:left; color:var(--muted-foreground); padding:2px 0 6px; }
.rate-comparison th,.rate-comparison td { padding:10px 8px; }
.rate-comparison thead th { color:var(--foreground); white-space:nowrap; }
.rate-comparison tbody th { color:inherit; font-weight:400; }
.rate-comparison tr > :not(:first-child) { text-align:right; }
.rate-comparison tbody tr:last-child th { border-bottom:0; }
.cost-note { margin-top:12px; }
@media (max-width:480px) {
  .quote-head { align-items:start; flex-direction:column; gap:6px; }
  .formula { padding:10px 12px; }
  .cost-sheet td,.cost-sheet th { padding-inline:4px; }
}
</style>
