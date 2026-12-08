/** 列表仅陈述已保存状态；不把发布或路由配置等同于供应商实时可用。 */
import { findVideoModel, supportsGatewayModel } from './videoModels.js'
export function usesGatewayCatalog(connection) {
  return connection?.currentVersion?.baseUrl?.replace(/\/+$/, '') === 'https://mode-gw.videoplus.cc/gw'
}

export function catalogChoice(alias, existing) {
  const code = alias.replaceAll('.', '-')
  const added = existing.some(row => row.code === code || row.versions?.some(version => version.gatewayAlias === alias))
  const kind = ['mm-imagen2', 'mm-nano-banana-2.1'].includes(alias) ? 'image'
    : alias === 'mm-h3' || /^mm-(?:eva|nova)-(?:sd|seedance)-/.test(alias) ? 'video' : ''
  return { alias, code, kind, added }
}

export function modelHubState(model, versions, routes, liveCatalog = false) {
  const supported = (model.code === 'mm-imagen2' && model.kind === 'image') || (model.kind === 'video' && !!findVideoModel(model.code) && (!liveCatalog || supportsGatewayModel(findVideoModel(model.code)?.alias)))
  const published = versions.filter(row => row.status === 'published')
  const enabled = published.length > 0 && routes?.some(row => row.modelId === model.id && row.enabled && row.credentials.length)
  if (enabled) return { label: '已配置全平台使用', tone: 'success', supported, next: '可前往制作端验证生成，也可查看当前配置。' }
  if (published.length && routes?.some(row => row.modelId === model.id) && !routes.some(row => row.modelId === model.id && row.enabled)) return { label: '已停用', tone: 'info', supported, next: '配置已保留，可直接重新启用，无需重复测试。' }
  if (routes === null && published.length) return { label: '开放状态未读取', tone: 'info', supported, next: '刷新状态或检查全平台配置权限。' }
  if (versions.length && versions.every(row => row.status === 'disabled'))
    return { label: '已停用', tone: 'info', supported, next: '原配置已保留，重新接入需配置新的能力版本。' }
  if (!supported) {
    let next = '开发需接通图片生成、结果保存和实际用量核算。'
    if (model.kind === 'video') next = '开发需接通视频生成、进度查询、成片保存和用量核算。'
    if (liveCatalog && /^mm-(nova|eva)-/.test(model.code)) next = '开发需先核实该模型可用的视频创建和查询接口。'
    return { label: '待适配', tone: 'warning', supported, next }
  }
  return { label: published.length ? '待全平台启用' : '待完成配置', tone: 'warning', supported,
    next: published.length ? '已有发布版本，继续确认价格并启用到全平台。' : '继续确认模型能力、价格和测试结果。已有记录会复用。' }
}

export function toggleModelRoutes(config, modelId, enabled) {
  if (!config.routes.some(row => row.modelId === modelId)) throw new Error('请先完成模型配置')
  return { revision: config.revision, routes: config.routes.map(row => ({ ...row, enabled: row.modelId === modelId ? enabled : row.enabled })) }
}
