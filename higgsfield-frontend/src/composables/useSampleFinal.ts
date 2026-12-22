import { computed, ref, watch } from 'vue'
import { submitGeneration, type SampleFinalFormat, type SampleFinalSource } from '@/api/generations'

export function useSampleFinal(sample: () => SampleFinalSource, open: (id: string) => void) {
  const resolution = ref<'1080p' | '4k'>('1080p')
  const outputFormat = ref<SampleFinalFormat>('mp4')
  const busy = ref(false)
  const error = ref('')
  watch([resolution, outputFormat], () => { error.value = '' })
  function finalFor(quality: '1080p' | '4k') {
    return sample().sampleFinals?.find(item =>
      item.resolution === quality && (item.outputFormat ?? 'mp4') === outputFormat.value)
  }
  const previous = computed(() => finalFor(resolution.value))
  async function submit() {
    if (busy.value) return
    const row = sample()
    if (previous.value && !previous.value.failed) {
      open(previous.value.id)
      return
    }
    busy.value = true
    error.value = ''
    try {
      // 同一样片、清晰度和格式在刷新后也复用回执，明确失败后才能重新生成。
      const key = `sample-final-${row.id}-${resolution.value}-${outputFormat.value}-${previous.value?.id ?? 'first'}`
      const result = await submitGeneration({
        projectId: row.projectId, modelVersionId: row.model.versionId, kind: 'video',
        sourceJobId: row.id, videoStage: 'final',
        parameters: { resolution: resolution.value, output_format: outputFormat.value },
        prompt: { schemaVersion: 1, type: 'doc', content: [] }, references: [],
      }, key)
      open(result.data.id)
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : '提交失败，可再次点击确认原请求结果'
    } finally {
      busy.value = false
    }
  }
  return { resolution, outputFormat, busy, error, previous, finalFor, submit }
}
