/** 只允许同一查询在临时故障时保留旧结果，拒绝访问、资源失效等错误须清空。 */
export function canRetainList(cause: unknown) {
  const code = (cause as { code?: number })?.code
  return code == null || code === 0 || code === 408 || code === 429 || (code >= 500 && code < 600)
}
