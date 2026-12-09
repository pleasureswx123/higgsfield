/** 供应商视频模型目录；登记不等于已经完成测试或启用。 */
export const videoModels = [
  ...['eva', 'nova'].flatMap(market => ['2.0', '2.5'].flatMap(version => [false, true].map(fast => {
    const alias = `mm-${market}-sd-${version}${fast ? '-fast' : ''}`
    return {
      alias, code: alias.replaceAll('.', '-'), kind: 'video',
      name: `SD ${version}${fast ? ' 快速版' : ' 标准版'} · ${market === 'eva' ? '国际站' : '国内站'}`,
      market, resolutions: fast ? ['480p', '720p'] : ['480p', '720p', '1080p'],
    }
  }))),
  { alias: 'mm-h3', code: 'mm-h3', kind: 'video', name: 'MiniMax H3', market: 'eva', resolutions: ['768P', '2K'] },
]

export function gatewaySeedance25(alias) {
  return ['mm-eva-sd-2.5', 'mm-nova-sd-2.5'].includes(alias)
}

export function supportsGatewayModel(alias) {
  return alias === 'mm-imagen2' || alias === 'mm-h3' || gatewaySeedance25(alias)
}

export function findVideoModel(code, native = false) {
  const preset = videoModels.find(model => model.code === code || model.alias === code)
  if (native && gatewaySeedance25(preset?.alias))
    return { ...preset, resolutions: [...preset.resolutions, '4k'] }
  return preset
}

/** SD 单价保留人民币基准，通过计价基数精确表达除以 6.69，不提前舍入美元。 */
export function sdPriceItems(alias, resolution, hasVideo) {
  const version = alias.includes('2.5') ? '2.5' : '2.0'
  const fast = alias.endsWith('-fast')
  const table = {
    '2.5': { normal: [42, 70], hd: [46, 77] },
    '2.5-fast': { normal: [38, 64], hd: [42, 71] },
    '2.0': { normal: [28, 46], hd: [31, 51], uhd: [16, 26] },
    '2.0-fast': { normal: [22, 37] },
  }
  const price = table[version + (fast ? '-fast' : '')][resolution === '1080p' ? 'hd' : resolution === '4K' ? 'uhd' : 'normal']
  if (!price) throw new Error('此规格没有供应商报价')
  return [{ itemCode: 'video_tokens', unit: 'token', unitQuantity: '6690000', unitPrice: String(price[hasVideo ? 0 : 1]),
    formulaTemplate: 'linear', quantityFrom: '0', quantityTo: null, freeReason: null }]
}

export function sdCapabilities(model, native = false) {
  const resolution = { type: 'string', enum: model.resolutions }
  const result = {
    variantDimensions: { resolution, has_video_input: { type: 'boolean' } },
    parametersSchema: { type: 'object', additionalProperties: false, properties: {
      resolution, duration: { type: 'integer', enum: [-1, ...Array.from({ length: 12 }, (_, i) => i + 4)] },
      ratio: { type: 'string', enum: ['adaptive', '16:9', '9:16', '4:3', '3:4', '1:1', '21:9'] },
      generate_audio: { type: 'boolean' }, bitrate_mode: { type: 'string', enum: ['standard', 'high'] },
      seed: { type: 'integer', minimum: -1, maximum: 2147483647 }, watermark: { type: 'boolean' },
      return_last_frame: { type: 'boolean' },
    }, required: ['resolution', 'duration', 'ratio'], conditions: [] },
    referenceRules: { roles: {
      reference_image: { mediaTypes: ['image'], maxCount: 9 },
      reference_person: { mediaTypes: ['image'], maxCount: 9 },
      first_frame: { mediaTypes: ['image'], maxCount: 1 },
      reference_video: { mediaTypes: ['video'], maxCount: 3 },
    }, maxTotal: 15 },
    defaultParameters: { resolution: '720p', duration: 5, ratio: '16:9', generate_audio: true, bitrate_mode: 'standard' },
    presentation: { aliases: [model.alias], family: 'SD', market: model.market === 'eva' ? 'overseas' : 'domestic',
      tier: model.alias.endsWith('-fast') ? 'fast' : 'standard', releaseLabel: '视频接入 v1' }, estimatePolicy: null,
  }
  if (gatewaySeedance25(model.alias)) {
    delete result.parametersSchema.properties.bitrate_mode
    delete result.defaultParameters.bitrate_mode
    result.parametersSchema.properties.output_format = { type: 'string', enum: ['mp4', 'mov'] }
    result.defaultParameters.output_format = 'mp4'
  }
  if (native && model.alias !== 'mm-h3') {
    if (gatewaySeedance25(model.alias)) {
      result.referenceRules.roles.reference_image.maxCount = 30
      result.referenceRules.roles.reference_video.maxCount = 10
      result.referenceRules.roles.reference_audio = { mediaTypes: ['audio'], maxCount: 10 }
      result.referenceRules.maxTotal = 50
    }
    result.parametersSchema.properties.duration.enum = [-1, ...Array.from({ length: 27 }, (_, i) => i + 4)]
    result.parametersSchema.properties.omni_reference_task_type = { type: 'string', enum: ['edit', 'extend'] }
    result.parametersSchema.properties.extend_direction = { type: 'string', enum: ['before', 'after'] }
    if (gatewaySeedance25(model.alias)) result.referenceRules.roles.reference_person.maxCount = 30
    else delete result.referenceRules.roles.reference_person
    result.referenceRules.roles.last_frame = { mediaTypes: ['image'], maxCount: 1 }
    return result
  }
  if (model.alias === 'mm-eva-sd-2.5') {
    result.referenceRules.maxTotal = 50
    result.referenceRules.roles.reference_image.maxCount = 30
    result.referenceRules.roles.reference_person.maxCount = 30
    result.referenceRules.roles.reference_video.maxCount = 10
    result.parametersSchema.properties.duration.enum = [-1, ...Array.from({ length: 27 }, (_, i) => i + 4)]
    result.parametersSchema.properties.omni_reference_task_type = { type: 'string', enum: ['edit', 'extend'] }
    result.parametersSchema.properties.extend_direction = { type: 'string', enum: ['before', 'after'] }
    result.referenceRules.roles.last_frame = { mediaTypes: ['image'], maxCount: 1 }
  }
  if (model.alias === 'mm-h3') {
    result.variantDimensions = { resolution }
    result.referenceRules.maxTotal = 12
    result.referenceRules.roles.reference_audio = { mediaTypes: ['audio'], maxCount: 3 }
    result.parametersSchema.properties.duration = { type: 'integer', minimum: 4, maximum: 15 }
    delete result.parametersSchema.properties.bitrate_mode
    delete result.parametersSchema.properties.seed
    delete result.parametersSchema.properties.watermark
    delete result.parametersSchema.properties.return_last_frame
    delete result.referenceRules.roles.reference_person
    result.referenceRules.roles.last_frame = { mediaTypes: ['image'], maxCount: 1 }
    result.defaultParameters = { resolution: '2K', duration: 5, ratio: '16:9', generate_audio: true }
    result.presentation.family = 'H3'
  }
  return result
}

/** 只将当前开放的分辨率映射到价格簿，保留供应商的十进制单价。 */
export function gatewayH3Pricing(rules, resolutions) {
  const invalid = () => { throw new Error('H3 供应商报价缺失或有冲突，请重新读取模型目录并核对计费规则') }
  if (!Array.isArray(rules)) invalid()
  const seconds = {}
  let image
  for (const rule of rules) {
    if (!rule || Number(rule.per) !== 1 || !/^(0|[1-9]\d*)(\.\d{1,10})?$/.test(String(rule.price))) invalid()
    const conditions = rule.conditions || {}
    if (rule.component === 'video_output' && rule.usage_field === 'total_seconds' && rule.unit === 'second') {
      const resolution = conditions.resolution
      if (Object.keys(conditions).length !== 1 || typeof resolution !== 'string' || Number(rule.free_quantity ?? 0) !== 0) invalid()
      if (!resolutions.includes(resolution)) continue
      if (Object.hasOwn(seconds, resolution) || Number(rule.price) <= 0) invalid()
      seconds[resolution] = String(rule.price)
    } else if (rule.component === 'input_image' && rule.usage_field === 'input_image_count' && rule.unit === 'image') {
      if (image || Object.keys(conditions).length || Number(rule.price) <= 0) invalid()
      const freeImages = Number(rule.free_quantity ?? 0)
      if (!Number.isSafeInteger(freeImages) || freeImages < 0) invalid()
      image = { freeImages, extraImage: String(rule.price) }
    } else invalid()
  }
  if (!image || resolutions.some(resolution => !Object.hasOwn(seconds, resolution))) invalid()
  return { seconds, ...image }
}

/** 编辑报价使用十进制文本；汇率乘百万后为整数，避免先舍入美元单价。 */
export function editedVideoItems(alias, dimensions, form, native = false) {
  if (alias === 'mm-h3') {
    const quote = form.h3Quote
    const rate = quote?.seconds[dimensions.resolution]
    if (rate == null) throw new Error('请先读取当前分辨率的 H3 供应商报价')
    const free = String(quote.freeImages)
    const items = [{ itemCode: 'output_seconds', unit: 'second', unitQuantity: '1', unitPrice: rate, formulaTemplate: 'linear', quantityFrom: '0', quantityTo: null, freeReason: null }]
    if (quote.freeImages) items.push({ itemCode: 'input_images', unit: 'image', unitQuantity: '1', unitPrice: '0', formulaTemplate: 'tiered', quantityFrom: '0', quantityTo: free, freeReason: `前 ${free} 张输入图片免费` })
    items.push({ itemCode: 'input_images', unit: 'image', unitQuantity: '1', unitPrice: quote.extraImage, formulaTemplate: 'tiered', quantityFrom: free, quantityTo: null, freeReason: null })
    return items
  }
  if (native) {
    const row = form.videoPrices.find(item => item.resolution === dimensions.resolution)
    if (!row) throw new Error('缺少此分辨率的供应商报价')
    return [{ itemCode: 'video_tokens', unit: 'token', unitQuantity: '1000000',
      unitPrice: dimensions.has_video_input ? row.withVideo : row.withoutVideo,
      formulaTemplate: 'linear', quantityFrom: '0', quantityTo: null, freeReason: null }]
  }
  const positive = value => {
    const text = String(value).trim()
    if (!/^(0|[1-9]\d{0,7})(\.\d{1,10})?$/.test(text) || !/[1-9]/.test(text)) throw new Error('价格须为大于零的数字，最多 10 位小数')
    return text
  }
  const rate = String(form.exchangeRate).trim()
  if (!/^(0|[1-9]\d{0,3})(\.\d{1,6})?$/.test(rate) || !/[1-9]/.test(rate)) throw new Error('汇率须大于零，最多 6 位小数')
  const [whole, fraction = ''] = rate.split('.')
  const quantity = String(BigInt(whole) * 1000000n + BigInt(fraction.padEnd(6, '0')))
  const row = form.videoPrices.find(row => row.resolution === dimensions.resolution)
  if (!row) throw new Error('缺少此分辨率的价格')
  const items = sdPriceItems(alias, dimensions.resolution, dimensions.has_video_input)
  items[0].unitPrice = positive(dimensions.has_video_input ? row.withVideo : row.withoutVideo)
  items[0].unitQuantity = quantity
  return items
}

/** 按新网关目录的美元总 Token 报价匹配已开放规格。 */
export function gatewayVideoPrices(rules, resolutions) {
  const includes = (value, expected) => Array.isArray(value) ? value.includes(expected) : value === expected
  function price(resolution, hasVideo) {
    const matches = rules.filter(rule => includes(rule.conditions?.resolution, resolution) &&
      includes(rule.conditions?.has_video_input, hasVideo) && includes(rule.conditions?.model_family, '2-5-260628'))
    const rule = matches[0]
    if (matches.length !== 1 || Object.keys(rule.conditions).length !== 3 ||
        rule.usage_field !== 'total_tokens' || rule.unit !== 'token' || Number(rule.per) !== 1000000 ||
        Number(rule.free_quantity || 0) !== 0 || !/^(0|[1-9]\d*)(\.\d{1,10})?$/.test(String(rule.price)) || Number(rule.price) <= 0)
      throw new Error(`无法唯一匹配 ${resolution} 的供应商总 Token 报价，请核对模型目录`)
    return String(rule.price)
  }
  if (!Array.isArray(rules)) throw new Error('供应商未返回视频计费规则')
  return resolutions.map(resolution => ({ resolution, withVideo: price(resolution, true), withoutVideo: price(resolution, false) }))
}
