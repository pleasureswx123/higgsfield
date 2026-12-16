import type { GenerationOutput } from '@/api/generations'

export function archiveFailureText(output: GenerationOutput) {
  if (output.archiveState !== 'archive_failed' || !output.archiveFailure) return ''
  const reason = output.archiveFailure === 'unsupported_format' ? '文件格式暂不支持归档' : '文件信息未通过校验'
  return '文件已下载，' + reason + '。自动重试已暂停，请联系管理员修复后重试归档，无需重新生成。'
}

type Progress = GenerationOutput['archiveProgress']
const size = (bytes: number) => (bytes / 1_000_000).toFixed(2) + ' MB'
const speed = (rate: number) => rate >= 1_000_000 ? size(rate) + '/s' : (rate / 1000).toFixed(1) + ' KB/s'

export function archiveProgressText(progress?: Progress) {
  if (progress?.stage === 'failed') return '本次保存中断，正在记录重试状态…'
  if (progress?.stage === 'verifying') return '正在校验视频文件…'
  if (progress?.stage === 'complete') return '正在保存到素材库…'
  if (!progress?.totalBytes) return '正在下载成片'
  return '正在下载成片 ' + Math.floor(100 * (progress.bytes ?? 0) / progress.totalBytes) + '%'
}

export function archiveTransferText(progress?: Progress) {
  if (!progress) return '正在连接下载服务…'
  const { bytes = 0, totalBytes, bytesPerSecond } = progress
  const amount = size(bytes)
  if (progress.stage !== 'downloading') return bytes ? '已接收 ' + amount : ''
  const parts = [totalBytes ? amount + ' / ' + size(totalBytes) : '已接收 ' + amount]
  if (bytesPerSecond && bytesPerSecond > 0) {
    parts.push(speed(bytesPerSecond))
    if (totalBytes && bytes < totalBytes) {
      const remaining = Math.ceil((totalBytes - bytes) / bytesPerSecond)
      parts.push('预计还需 ' + (remaining >= 60 ? Math.floor(remaining / 60) + ' 分 ' : '') + remaining % 60 + ' 秒')
    }
  } else parts.push('测速中…')
  return parts.join(' · ')
}

export function archiveTimingText(progress?: Progress) {
  if (progress?.stage !== 'complete') return ''
  const { bytes, elapsedSeconds, networkSeconds, writeSeconds, verifySeconds } = progress
  const parts = []
  if (bytes && elapsedSeconds) parts.push(size(bytes) + ' · 平均 ' + speed(bytes / elapsedSeconds))
  if (networkSeconds != null && writeSeconds != null && verifySeconds != null) {
    const duration = (seconds: number) => seconds < 0.01 ? '< 0.01 秒' : seconds.toFixed(2) + ' 秒'
    parts.push('网络接收 ' + duration(networkSeconds) + ' · 存储写入 ' + duration(writeSeconds) + '（可同时进行）')
    parts.push('文件校验 ' + duration(verifySeconds))
  }
  return parts.join('\n')
}
