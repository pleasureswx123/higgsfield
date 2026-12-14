import { computed, shallowRef, watch } from 'vue'
import { getModelCatalog, type ModelCapability } from '@/api/creation'
import type { SampleFinalSource } from '@/api/generations'
import { seedanceEstimate } from '@/utils/seedanceEstimate'

export function useSampleEstimate(source: () => SampleFinalSource, resolution: () => string, enabled: () => boolean) {
  const models = shallowRef<ModelCapability[]>([])
  const status = shallowRef('')
  watch([() => source().projectId, () => source().model.versionId, enabled], async ([projectId, versionId, active], _, cleanup) => {
    models.value = []
    status.value = ''
    if (!active) return
    const controller = new AbortController()
    cleanup(() => controller.abort())
    status.value = '正在读取成片报价…'
    try {
      const query = { projectId, kind: 'video' as const, pageNum: 1, pageSize: 100 }
      const { rows, total } = await getModelCatalog(query, controller.signal)
      if (controller.signal.aborted) return
      if (rows.length < total && !rows.some(row => row.versionId === versionId)) {
        const match = await getModelCatalog({ ...query, versionId }, controller.signal)
        rows.push(...match.rows)
      }
      if (controller.signal.aborted) return
      models.value = rows
      status.value = '样片对应模型暂无报价'
    } catch {
      if (!controller.signal.aborted) status.value = '成片报价读取失败，请重新打开详情'
    }
  }, { immediate: true })
  const model = computed(() => models.value.find(row => row.versionId === source().model.versionId && row.supportsVideoSample))
  const quote = computed(() => {
    const sample = source()
    const info = sample.sampleEstimate
    const steps: string[] = []
    const materials: string[] = []
    if (!model.value) return { label: status.value, steps, materials }
    if (!info?.duration || !info.ratio) return { label: '样片参数不完整，暂无法估价', steps, materials }
    const videos: (number | undefined)[] = []
    for (const ref of info.references) {
      const seconds = Number(ref.seconds)
      if (ref.role === 'reference_video') videos.push(seconds || undefined)
      const name = ({ reference_video: '参考视频', reference_audio: '参考音频', first_frame: '首帧', last_frame: '尾帧' } as Record<string, string>)[ref.role] ?? '参考图'
      materials.push(`素材 ${materials.length + 1} · ${name}${seconds ? ' · ' + seconds + ' 秒' : ''}`)
    }
    const label = seedanceEstimate({
      model: model.value, parameters: { resolution: resolution(), ratio: info.ratio, duration: info.duration },
      sample: false, videoSeconds: videos, readingMedia: false,
    }, steps)
    if (steps.length) steps.unshift(`沿用样片 #${sample.id} 的设置与素材，仅计算成片费用，不重复计入样片费用。`)
    return { label, steps, materials }
  })
  return { model, models, quote }
}
