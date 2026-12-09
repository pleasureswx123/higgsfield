<script setup>
defineProps({ quote: { type: Object, required: true } })
</script>

<template>
  <section aria-label="MiniMax H3 供应商报价">
    <div class="pricing-heading">
      <p class="pricing-hint">VideoPlus 模型列表报价。输入和输出视频按秒计费，超出免费额度的输入图片按张计费，均以美元结算。</p>
      <el-link href="https://platform.minimax.io/docs/pricing/overview#models/video" target="_blank" rel="noopener noreferrer" type="primary">MiniMax 官方定价 ↗</el-link>
    </div>
    <table aria-label="MiniMax H3 美元单价">
      <thead>
        <tr>
          <th scope="col">输出分辨率</th>
          <th scope="col">输出视频<small>每秒</small></th>
          <th scope="col">输入视频<small>每秒</small></th>
          <th scope="col">输入图片<small>每张<br>超出免费额度后</small></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="resolution in Object.keys(quote.seconds)" :key="resolution">
          <th scope="row">{{ resolution }}</th>
          <td>${{ quote.seconds[resolution] }}</td>
          <td>${{ quote.seconds[resolution] }}</td>
          <td>${{ quote.extraImage }}</td>
        </tr>
      </tbody>
    </table>
    <ul class="pricing-notes">
      <li><strong>输入图片</strong>　每次任务前 {{ quote.freeImages }} 张免费，超出部分每张 ${{ quote.extraImage }}。所有图片尺寸和输出分辨率均适用此单价。</li>
      <li><strong>输入视频</strong>　按参考视频的实际时长计费，每秒单价取自本次任务所选的输出分辨率。</li>
      <li><strong>创作方式</strong>　同一输出分辨率下，文生视频、首尾帧生视频和参考生成共用同一套单价，费用按实际用量计算。参考音频免费。</li>
    </ul>
  </section>
</template>

<style scoped>
.pricing-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 12px;
}
.pricing-hint {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-weight: 400;
  line-height: 1.7;
}
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
  line-height: 1.45;
  color: var(--el-text-color-regular);
}
th, td {
  padding: 9px clamp(4px, 1vw, 16px);
  text-align: right;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
th:first-child { text-align: left; }
thead th {
  color: var(--el-text-color-primary);
  border-color: var(--el-border-color);
  font-weight: 600;
}
small {
  display: block;
  font-weight: 400;
  font-size: 12px;
}
tbody th { font-weight: 400; }
td { font-variant-numeric: tabular-nums; }
.pricing-notes {
  display: grid;
  gap: 5px;
  margin: 12px 0 0;
  padding-inline-start: 1.4em;
  list-style: disc;
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-text-color-regular);
}
.pricing-notes strong {
  color: var(--el-text-color-primary);
}
</style>
