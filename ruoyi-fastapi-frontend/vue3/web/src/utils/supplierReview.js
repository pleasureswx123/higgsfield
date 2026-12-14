export const acceptanceLabels = { unknown: '待核实', accepted: '已受理', rejected: '未受理' }
export const outcomeLabels = { unknown: '待核实', failed: '生成失败', generated: '生成成功，待恢复', recovered: '已恢复', lost: '无法恢复' }
export const chargeLabels = { unknown: '待核实', free: '未扣费', charged: '已扣费，待对账', refunding: '退款中', refunded: '已退款' }
export function reviewAdvice(review) {
  if (review.charge === 'refunding') return '请跟进退款进度，到账后追加退款凭证。'
  if (review.outcome === 'lost' && review.charge === 'charged') return '请向供应商申请退款或补偿，并交财务核对。'
  if (review.outcome === 'generated') return '请索取原始结果和用量，不要重新提交生成。'
  if (review.charge === 'charged' || review.charge === 'refunded') return '请将供应商账单或退款凭证交财务核对。'
  if (review.charge === 'unknown' || review.acceptance === 'unknown' ||
      (review.acceptance === 'accepted' && review.outcome === 'unknown')) return '请继续向供应商核实待确认事项。'
  return '请保留供应商凭证，供后续复核。'
}
