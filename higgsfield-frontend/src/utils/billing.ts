/** 保留服务端十进制精度，仅去除无意义尾零，不转换为浮点数。 */
export function formatBillingDecimal(value: string | null | undefined): string {
  if (value == null || !/^(0|[1-9]\d*)(\.\d+)?$/.test(value)) return '待确认'
  if (!value.includes('.')) return value
  return value.replace(/0+$/, '').replace(/\.$/, '')
}

/** 预算可用额允许为负，不能以零掩盖实际超额。 */
export function formatBudgetDecimal(value: string): string {
  if (value.startsWith('-')) {
    const magnitude = formatBillingDecimal(value.slice(1))
    return magnitude === '待确认' ? magnitude : magnitude === '0' ? '0' : `-${magnitude}`
  }
  return formatBillingDecimal(value)
}

type TaskBilling = NonNullable<import('@/api/generations').GenerationSnapshot['billing']>
// 计费规则说明不代替平台账单，已有金额、争议和计费分项始终按原记录展示。
export function seedanceBillingPolicy(task: import('@/api/generations').GenerationSnapshot, rejected: boolean) {
  const bill = task.billing
  if (task.billingVisibility !== 'visible' || !bill || task.kind !== 'video' ||
      !/\bseedance[ -]*2\.5(?![.\d])/i.test(task.model.displayName)) return
  const rule = '仅对成功生成的视频计费。因审核等原因导致生成失败的，不收取费用。'
  const generated = task.upstreamState === 'succeeded' || task.archiveSummary.total > 0 || task.outputs.length > 0
  const failed = !generated && (task.upstreamState === 'failed' || rejected)
  const pending = bill.platform.amount === null && bill.platform.state === 'pending' && !bill.lines.length &&
    formatBillingDecimal(bill.adjustment) === '0'
  const expectedFree = failed && pending
  let note = ''
  if (generated && task.archiveSummary.failed > 0)
    note = '视频已生成，保存失败不影响生成费用。'
  else if (failed && (bill.platform.state === 'disputed' || (bill.platform.amount !== null && formatBillingDecimal(bill.platform.amount) !== '0') || (bill.platform.amount === null && bill.lines.length)))
    note = '生成失败，但账单有待核实的费用，请联系管理员核对。'
  else if (!generated && !failed && pending && (task.upstreamState === 'unknown' || task.orchestrationState === 'submission_unknown'))
    note = '供应商尚未确认生成结果，暂时无法判断是否收费。'
  return { rule, expectedFree, note }
}

type BillingLine = TaskBilling['lines'][number]

const billingItems: Record<string, [string, string]> = {
  input: ['输入 Token', 'Token'],
  output: ['输出 Token', 'Token'],
  video_tokens: ['视频 Token', 'Token'],
  text_input: ['文本输入 Token', 'Token'],
  image_input: ['图片输入 Token', 'Token'],
  output_seconds: ['视频计费时长', '秒'],
  reference_seconds: ['参考视频时长', '秒'],
  input_images: ['输入图片', '张'],
}

function tierLabel(line: BillingLine, unit: string): string {
  if (line.formulaTemplate !== 'tiered') return ''
  const start = formatBillingDecimal(line.quantityFrom)
  const end = line.quantityTo === null ? null : formatBillingDecimal(line.quantityTo)
  if (start === '待确认' || end === '待确认') return ''
  if (start === '0') return end ? `前 ${end} ${unit}` : ''
  if (unit === '张' && /^\d+$/.test(start) && (!end || /^\d+$/.test(end))) {
    const first = BigInt(start) + 1n
    return end ? `第 ${first}–${end} 张` : `第 ${first} 张起`
  }
  return end ? `超过 ${start} 至 ${end} ${unit} 的部分` : `超过 ${start} ${unit} 的部分`
}

/** 只排版已入账的十进制快照，舍入、分摊和合计均以服务端为准。 */
export function describeTaskBilling(billing: TaskBilling) {
  const { currency } = billing.platform
  const rules = new Map<string, { label: string; rate: string }>()
  const terms = new Set<string>()
  const used = new Set<string>()
  const rows = billing.lines.map((line) => {
    const [name, unit] = billingItems[line.itemCode] ?? ['计费分项', '单位']
    const tier = tierLabel(line, unit)
    const label = tier ? `${name}（${tier}）` : name
    const base = formatBillingDecimal(line.unitQuantity)
    const price = formatBillingDecimal(line.unitPrice)
    const quantity = formatBillingDecimal(line.quantity)
    const amount = formatBillingDecimal(line.amount)
    const rate = price === '0' ? '免费' : `${price} ${currency} / ${base} ${unit}`
    rules.set(JSON.stringify([label, rate]), { label, rate })
    if (price !== '0') {
      const divisor = base === '1' ? '' : ` ÷ ${base}`
      const measure = line.itemCode === 'input_images' ? label.replace('输入图片', '输入图片数') : label
      terms.add(`${measure}${divisor} × 单价`)
    }
    const empty = quantity === '0' && amount === '0'
    if (!empty) used.add(line.itemCode)
    const calculation = price === '0' ? `${quantity} ${unit}（免费）`
      : `${quantity} ${unit} × ${rate}`
    return { id: line.id, code: line.itemCode, name, label, empty, calculation, amount }
  })
  // 同一项目未使用的阶梯只保留一行，实际用过的免费额度仍单独展示。
  const details = rows.filter((row) => {
    if (!row.empty) return true
    if (used.has(row.code)) return false
    used.add(row.code)
    row.label = row.name
    row.calculation = `0 ${billingItems[row.code]?.[1] ?? '单位'}`
    return true
  })
  const adjustment = formatBudgetDecimal(billing.adjustment)
  const seconds = billing.lines.filter((line) => line.itemCode === 'output_seconds')
  const duration = seconds.length === 1 ? formatBillingDecimal(seconds[0].quantity) : null
  const requested = billing.requestedSeconds
  const subjects = billing.usage.subjects
  const subject = subjects.length === 1 ? subjects[0] : undefined
  const breakdown = subject?.inputSeconds != null && subject.generatedSeconds != null
    ? `输入 ${formatBillingDecimal(subject.inputSeconds)} 秒，输出 ${formatBillingDecimal(subject.generatedSeconds)} 秒，`
    : ''
  const durationNote = requested != null && requested > 0 && duration && duration !== '待确认'
    && duration !== String(requested)
    ? `请求生成 ${requested} 秒，${breakdown}本次按账单记录的 ${duration} 秒计费。` : ''
  return {
    hasDurationBreakdown: subjects.some((item) => item.inputSeconds != null || item.generatedSeconds != null),
    usesTokens: billing.lines.some((line) => billingItems[line.itemCode]?.[1] === 'Token'),
    rules: Array.from(rules.values()),
    formula: (Array.from(terms).join(' + ') || '0（各项均免费）') + (adjustment === '0' ? '' : ' + 费用调整'),
    adjustment, details, durationNote,
  }
}
