/** 接入助手只补齐当前模型配置，不替换其他模型或其他供应商的路由。 */
export function appendSetupRoute(current, modelId, accountId, credentialId) {
  const routes = structuredClone(current.routes)
  const candidate = { credentialId, priority: 100, maxConcurrency: null }
  const existing = routes.find(row => row.modelId === modelId && row.accountId === accountId)
  if (existing) {
    existing.enabled = true
    if (!existing.credentials.some(row => row.credentialId === credentialId)) {
      existing.credentials.push(candidate)
    }
  } else {
    routes.push({ modelId, accountId, priority: 100, enabled: true,
      credentials: [candidate] })
  }
  return { revision: current.revision, routes }
}

export function imageCatalogPrices(rules) {
  const prices = new Map()
  for (const rule of rules || []) {
    if (Number(rule.per) !== 1000000 || rule.unit !== 'token' || Object.keys(rule.conditions || {}).length ||
        Number(rule.free_quantity ?? 0) !== 0 || prices.has(rule.usage_field) ||
        !/^(0|[1-9]\d{0,13})(\.\d{1,10})?$/.test(String(rule.price)) || Number(rule.price) <= 0)
      throw new Error('图片模型目录包含无法匹配的计价规则，请核对供应商报价')
    prices.set(rule.usage_field, String(rule.price))
  }
  const split = prices.size === 3
  const input = prices.get(split ? 'input_tokens_details.text_tokens' : 'input_tokens')
  const image = prices.get('input_tokens_details.image_tokens')
  const output = prices.get('output_tokens')
  if (!input || !output || (split ? !image : prices.size !== 2))
    throw new Error('图片模型目录缺少完整的输入和输出报价，请重新读取供应商目录')
  return { inputPrice: input, imageInputPrice: split ? image : null, outputPrice: output }
}

export function setupPriceItems(input, output, image = null) {
  const valid = value => /^(0|[1-9]\d{0,13})(\.\d{1,10})?$/.test(value) && Number(value) > 0
  if (!valid(input) || !valid(output) || (image !== null && !valid(image))) throw new Error('请输入大于零的美元单价，最多保留 10 位小数')
  const inputs = image === null ? [['input', input]] : [['text_input', input], ['image_input', image]]
  return [...inputs, ['output', output]].map(([itemCode, unitPrice]) => ({
    itemCode, unit: 'token', unitQuantity: '1000000', unitPrice,
    formulaTemplate: 'linear', quantityFrom: '0', quantityTo: null, freeReason: null,
  }))
}

export function sameSetupPrice(version, items) {
  const decimal = value => String(value).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')
  return version.items?.length === items.length && items.every(expected => version.items.some(actual =>
    actual.itemCode === expected.itemCode && actual.unit === expected.unit && actual.formulaTemplate === expected.formulaTemplate
    && decimal(actual.unitQuantity) === decimal(expected.unitQuantity) && decimal(actual.unitPrice) === decimal(expected.unitPrice)
    && decimal(actual.quantityFrom) === decimal(expected.quantityFrom)
    && (expected.quantityTo == null ? actual.quantityTo == null : decimal(actual.quantityTo) === decimal(expected.quantityTo))))
}

/** 历史事件可能多次修改同一区间，只取每个区间最新事实。 */
export function activeSetupActivation(history, now = Date.now()) {
  const seen = new Set()
  for (const event of history) {
    const activation = event.diff?.after
    if (!activation?.id || seen.has(activation.id)) continue
    seen.add(activation.id)
    if (Date.parse(activation.effectiveFrom) <= now &&
        (!activation.effectiveUntil || Date.parse(activation.effectiveUntil) > now)) return activation
  }
  return null
}

export const activeSetupPrice = (history, now) => Boolean(activeSetupActivation(history, now))

/** 读取所有分页，避免把第一页之外的已配数据误判为不存在。 */
export async function setupRows(loader, params = {}) {
  const rows = []
  for (let pageNum = 1; pageNum <= 1000; pageNum++) {
    const result = await loader({ ...params, pageNum, pageSize: 100 })
    rows.push(...(result.rows || []))
    if (result.hasNext === false || rows.length >= Number(result.total ?? rows.length)) return rows
    if (!result.rows?.length) throw new Error('分页数据不完整，请刷新后重试')
  }
  throw new Error('配置记录过多，请使用高级管理筛选')
}
