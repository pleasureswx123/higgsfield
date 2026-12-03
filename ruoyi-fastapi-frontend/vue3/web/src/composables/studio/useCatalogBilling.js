import { ref, watch } from 'vue'
import { readModelCatalog } from '@/api/studio/models'

export function useCatalogBilling(target) {
  const rules = ref([]), error = ref(''), loading = ref(false)
  const refresh = ref(0)
  watch([target, refresh], async ([model], _, onCleanup) => {
    let current = true
    onCleanup(() => { current = false })
    rules.value = []
    error.value = ''
    loading.value = !!model
    if (!model) return
    try {
      const { data } = await readModelCatalog(model.connectionId, true)
      const entries = data.filter(row => row.requestModelName.replaceAll('.', '-') === model.code)
      if (entries.length !== 1) throw new Error('当前供应商目录中无法唯一匹配此模型。')
      const raw = entries[0].billingConfig
      const config = typeof raw === 'string' ? JSON.parse(raw) : raw
      if (!Array.isArray(config?.rules) || !config.rules.length || config.rules.some(rule =>
        !rule || rule.price == null || !rule.unit || !rule.per || !rule.usage_field))
        throw new Error('供应商计费规则缺少用量或单价信息，需要核实。')
      if (current) rules.value = config.rules
    } catch (cause) {
      if (current) error.value = cause instanceof SyntaxError ? '供应商计费规则格式异常。' : cause.message || '读取计费规则失败。'
    } finally {
      if (current) loading.value = false
    }
  }, { immediate: true })
  return { rules, error, loading, retry: () => { refresh.value++ } }
}
