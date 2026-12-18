import type { GenerationSummary } from '@/api/generations'

export function preparationFailure(row: GenerationSummary) {
  if (['finished', 'blocked'].includes(row.orchestrationState) && row.upstreamState === 'not_submitted'
    && row.diagnostic?.code === 'ASSET_REGISTRATION_REJECTED') return row.diagnostic
}

export function pendingGeneration(row: GenerationSummary) {
  return (!['finished', 'blocked', 'submission_unknown'].includes(row.orchestrationState)
    && !['failed', 'cancelled'].includes(row.upstreamState))
    || (row.orchestrationState !== 'submission_unknown' && row.archiveSummary.pending > 0)
}

/** 全部素材包含子目录，具体目录只展示直接存到这里的任务。 */
export function galleryGenerations(rows: GenerationSummary[], project: string, folder: string | null) {
  return rows.filter(row => row.projectId === project && row.kind !== 'chat'
    && (!folder || row.folderId === folder) && pendingGeneration(row))
    .sort((a, b) => Date.parse(b.createTime) - Date.parse(a.createTime))
}

export function submissionIssue(row: GenerationSummary) {
  if (row.orchestrationState !== 'submission_unknown' && row.upstreamState !== 'failed') return
  if (row.submissionIssue) return row.submissionIssue
  // 兼容只提供隐私审核状态的旧接口。
  const media = row.requestState === 'input_image_privacy_rejected' ? '图片'
    : row.requestState === 'input_video_privacy_rejected' ? '视频' : ''
  if (media) return { title: `输入${media}未通过隐私审核`, message: `供应商因隐私审核拒绝了输入${media}。请检查素材是否涉及真人隐私，更换符合要求的素材后再提交。` }
}

/** 展示真实执行阶段；等待超时仅提示延迟，不改写任务结果。 */
export function generationFeedback(row: GenerationSummary, now = Date.now()) {
  const state = row.orchestrationState
  const age = Math.max(0, now - Date.parse(row.createTime))
  const result = (label: string, description: string, busy = false, tone = 'neutral', spinning = false) => ({ label, description, busy, tone, spinning })
  if (row.upstreamState === 'failed' && row.executionIssue)
    return result(row.executionIssue.title, row.executionIssue.message, false, 'danger')
  const rejection = preparationFailure(row)
  if (rejection) return result('生成失败', rejection.message, false, 'danger')
  const issue = submissionIssue(row)
  if (issue) return result(row.submissionIssue ? issue.title : issue.title.replace('隐私审核', '审核'), issue.message, false, 'danger')
  if (state === 'submission_unknown' && row.requestState === 'gateway_timeout') {
    return result('供应商网关超时', '网关返回 HTTP 504，平台未取得生成结果。上游是否完成及是否扣费仍待核实。', false, 'warning')
  }
  if (state === 'submission_unknown') return row.requestState === 'transport_error'
    ? result('结果暂未确认', '未收到完整的生成结果，暂时无法确认是否成功或扣费。系统不会自动重新生成；请查看详情，必要时联系管理员核查。', false, 'warning')
    : result('结果暂未确认', '暂时无法确认是否生成成功。系统不会自动重新生成，请勿重复提交同一任务；可查看详情或继续其他创作。', false, 'warning')
  if (row.upstreamState === 'failed' || state === 'blocked') return result('生成失败', '本次任务未完成，可查看记录中的具体原因。', false, 'danger')
  if (row.upstreamState === 'cancelled') return result('已取消', '任务已取消。')
  if (row.archiveSummary.failed) return result('保存异常', '部分结果未保存成功，已保存的结果仍可查看。', false, 'warning')
  if (row.archiveSummary.pending) return result('保存结果中', '生成结果正在保存到素材库，请勿重复提交。', true, 'progress', true)
  if (state === 'finished') return result(row.archiveSummary.ready ? '已完成' : '已结束', row.archiveSummary.ready ? `已保存 ${row.archiveSummary.ready} 个结果，可在素材列表中查看。` : '任务已结束，暂无可见结果。', false, row.archiveSummary.ready ? 'success' : 'neutral')
  if ((state === 'accepted' || state === 'preparing') && row.queueReason === 'channel_paused')
    return result('等待供应商恢复', '通道短时间内多次出现故障。任务已保存，恢复后自动继续，无需重新提交。', false, 'warning')
  if (state === 'accepted' && row.queueReason === 'capacity_unknown') return result('排队暂时延迟', '任务已保存，后台正在核对可用名额。轮到本任务时会自动开始，无需重新提交。', false, 'warning')
  if (state === 'accepted' && row.queueReason === 'capacity_full') return result('等待生成名额', '生成服务当前名额已满，空出后会自动执行。本任务已保存，无需重复提交。', false, 'neutral')
  if (state === 'accepted') return age >= 120000
    ? result('请求尚未发出', '任务已保存，但尚未向生成服务发送请求，因此暂无生成结果。无需重复提交。', true, 'warning')
    : result('等待启动', '任务已保存，正在等待后台开始执行，尚未发送至生成服务。', true, 'progress', true)
  if (state === 'preparing') return result('准备素材中', '正在校验输入并准备参考素材，尚未开始生成。', true, 'progress', true)
  if (state === 'submitting') {
    if (row.requestState === 'response_received') return result('处理响应中', '已收到供应商响应，正在解析生成结果。', true, 'progress', true)
    if (row.requestState === 'transport_error') return result('通信异常', '本次调用未取得有效响应，正在确认结果，请勿重复提交。', true, 'warning')
    if (row.requestState === 'awaiting_response') return result('等待响应', '已发起生成请求，正在等待供应商响应，请勿重复提交。', true, 'progress', true)
    return result('正在提交', '正在向生成服务发送请求，请勿重复提交。', true, 'progress', true)
  }
  if (row.upstreamState === 'queued') return result('服务排队中', '生成服务已接收请求，正在等待处理。', true, 'progress', true)
  return result('生成中', '生成服务正在处理，完成后结果会自动保存到素材库。', true, 'progress', true)
}

/** 任务受理即结束提交；后台排队和生成由状态卡展示，不锁住创作入口。 */
export function generationSubmissionFeedback() {
  return { busy: false, label: '生成', spinning: false }
}

/** 只展示本机可证明的阶段，不虚构供应商百分比和预计完成时间。 */
export function generationStage(row: GenerationSummary) {
  if (preparationFailure(row) || row.orchestrationState === 'submission_unknown' || row.orchestrationState === 'blocked' || ['failed', 'cancelled'].includes(row.upstreamState) || row.archiveSummary.failed) return -1
  if (row.archiveSummary.pending || row.executionStage === 'results_saving' || row.orchestrationState === 'finished') return 3
  if (row.orchestrationState === 'accepted') return 0
  if (row.orchestrationState === 'preparing') return 1
  return 2
}

export function generationElapsed(row: GenerationSummary, now: number) {
  if (generationStage(row) < 0 || (row.orchestrationState === 'finished' && !row.archiveSummary.pending)) return ''
  const started = Date.parse(row.createTime)
  if (!Number.isFinite(started) || !Number.isFinite(now)) return ''
  const seconds = Math.max(0, Math.floor((now - started) / 1000))
  const duration = seconds < 60 ? `${seconds} 秒` : seconds < 3600 ? `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒` : `${Math.floor(seconds / 3600)} 小时 ${Math.floor(seconds % 3600 / 60)} 分`
  return `${row.orchestrationState === 'accepted' ? '已等待' : '已用时'} ${duration}`
}
