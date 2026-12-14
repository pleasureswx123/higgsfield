/** 用户确认的供应商能力预设；价格和凭据由各自管理入口维护。 */
export function mmImagen2Capabilities(native = false) {
  return {
    variantDimensions: {},
    parametersSchema: {
      type: 'object', additionalProperties: false,
      properties: {
        aspect_ratio: { type: 'string', enum: ['Auto', '1:1', '3:2', '2:3', '16:9', '9:16', '4:3', '3:4', '21:9', ...(native ? ['Custom'] : [])] },
        resolution: { type: 'string', enum: ['1K', '2K', '4K'] },
        quality: { type: 'string', enum: ['auto', 'low', 'medium', 'high'] },
        n: { type: 'integer', minimum: 1, maximum: 10 },
        output_format: { type: 'string', enum: ['png', 'jpeg', 'webp'] },
        output_compression: { type: 'integer', minimum: 0, maximum: 100 },
        ...(native ? { custom_size: { type: 'string', maxLength: 12 }, background: { type: 'string', enum: ['auto', 'opaque', 'transparent'] } } : {}),
        moderation: { type: 'string', enum: native ? ['auto', 'low'] : ['auto'] },
      },
      required: ['aspect_ratio', 'resolution', 'quality', 'n', 'output_format'], conditions: [],
    },
    referenceRules: { roles: { reference_image: { mediaTypes: ['image'], minCount: 0, maxCount: 16 } }, maxTotal: 16 },
    defaultParameters: { aspect_ratio: 'Auto', resolution: '2K', quality: 'auto', n: 1, output_format: 'png', moderation: 'auto', ...(native ? { background: 'auto' } : {}) },
    presentation: { aliases: ['mm-imagen2'], family: 'gpt-image-2', releaseLabel: '尺寸映射 v1', market: 'unspecified', tier: 'standard' },
    estimatePolicy: null,
  }
}

/** 只扩展背景，不用新模型预设覆盖原有尺寸、张数或参考图限制。 */
export function transparentImageDraft(version) {
  const { region, gatewayAlias, underlyingModelId, schemaVersion } = version
  const capabilities = JSON.parse(JSON.stringify(version.capabilities))
  const fields = capabilities.parametersSchema.properties
  if (gatewayAlias !== 'mm-imagen2' || fields.background || !fields.output_format?.enum?.some(v => ['png', 'webp'].includes(v)))
    throw new Error('请核对当前版本的背景和图片格式配置')
  fields.background = mmImagen2Capabilities(true).parametersSchema.properties.background
  capabilities.defaultParameters.background = 'auto'
  return { region, gatewayAlias, underlyingModelId, schemaVersion, capabilities }
}
