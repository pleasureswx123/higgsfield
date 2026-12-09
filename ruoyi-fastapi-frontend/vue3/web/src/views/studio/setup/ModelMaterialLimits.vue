<script setup>
import { computed } from 'vue'

const props = defineProps({ model: { type: String, required: true } })

const seedance = {
  source: '火山方舟 Seedance 2.5 标准版',
  url: 'https://docs.volcengine.com/docs/ark/seedance-2-5?lang=zh',
  rows: [
    ['自由创作', '支持纯提示词或多素材参考。最多 30 张图片、10 段视频、10 段音频。'],
    ['首尾帧', '需要 1 张首帧图，可再加 1 张尾帧图。此模式仅使用帧图作为输入素材。'],
    ['编辑视频', '至少 1 段原片，可加参考图、视频和音频。原片和每段参考视频均为 4～30 秒，合计最多 30 秒。'],
    ['延长视频', '至少 1 段原片，可加参考图、视频和音频。原片计入视频数量和总时长。'],
    ['图片', 'JPEG、PNG、WebP、BMP、TIFF、GIF、HEIC、HEIF。每张小于 30 MB。'],
    ['视频', 'MP4、MOV，每段最多 200 MB。常规参考和延长模式每段 2～30 秒，所有视频合计最多 30 秒。帧率 24～60 FPS，视频编码 H.264 或 H.265。音轨支持 AAC、MP3，MOV 另支持 PCM。'],
    ['图片和视频尺寸', '宽、高各为 300～6000 px，宽高比为 0.4～2.5。视频总像素还须在 407,696～8,847,360 之间，输入分辨率档位为 480p、720p、1080p、4K。'],
    ['音频', 'WAV、MP3，每段 2～30 秒、最多 15 MB。所有音频合计最多 30 秒，与视频分别累计。'],
    ['请求与肖像素材', '请求体最多 64 MB。含真人人脸的参考图和视频需按官方肖像素材流程处理。'],
  ],
}

const specs = {
  'mm-eva-sd-2.5': seedance,
  'mm-nova-sd-2.5': seedance,
  'mm-imagen2': {
    source: 'OpenAI 图片编辑接口',
    url: 'https://developers.openai.com/api/reference/java/resources/images/methods/edit',
    rows: [
      ['自由创作', '可只写提示词，也可添加最多 16 张参考图。'],
      ['图片编辑', '需要原图和修改说明。原图计入 16 张上限，选择 1 张原图后最多再加 15 张参考图。输入素材仅支持图片。'],
      ['图片', 'PNG、JPEG、WebP，每张严格小于 50 MB。官方编辑接口未单列普通输入图的宽高、宽高比或合计容量上限。输出尺寸可独立于原图设置。'],
      ['局部编辑蒙版', '官方接口可选 PNG 蒙版，小于 4 MB，宽高与第一张输入图一致，仅作用于该图。当前供应商线路的蒙版透传尚未验证。'],
    ],
  },
  'mm-h3': {
    source: 'MiniMax 创建视频任务',
    url: 'https://platform.minimax.cn/docs/api-reference/video-generation-v2-create',
    rows: [
      ['自由创作', '需要非空提示词，可搭配参考素材。图片、视频、音频合计最多 12 项，各类型还须满足下列上限。'],
      ['首尾帧', '需要非空提示词，可选仅首帧、仅尾帧或首尾各 1 张图。此模式仅使用帧图作为输入素材。'],
      ['图片', '最多 9 张参考图。JPEG、PNG、WebP、HEIC、HEIF，每张最多 30 MB。首尾帧图适用相同文件规格。'],
      ['视频', '最多 3 段，每段 2～15 秒、最多 50 MB，合计最多 15 秒。MP4、MOV，视频编码 H.264 或 H.265，音轨编码 AAC 或 MP3，帧率 23.976～60 FPS。'],
      ['图片和视频尺寸', '宽、高各为 256～5760 px，宽高比为 0.4～2.5。'],
      ['音频', '最多 3 段 WAV 或 MP3，每段 2～15 秒、最多 15 MB，合计最多 15 秒。至少搭配 1 张参考图或 1 段参考视频。'],
      ['请求大小', '请求体最多 64 MB。以 URL 提交素材时，按请求中地址等字段所占字节计算。'],
    ],
  },
}

const spec = computed(() => specs[props.model])
</script>

<template>
  <section v-if="spec" class="material-limits" aria-label="官方素材限制">
    <header>
      <strong>官方素材限制</strong>
      <el-link :href="spec.url" target="_blank" rel="noopener noreferrer" type="primary">{{ spec.source }} ↗</el-link>
    </header>
    <table aria-label="创作方式与输入素材要求">
      <tbody>
        <tr v-for="[label, value] in spec.rows" :key="label">
          <th scope="row">{{ label }}</th>
          <td>{{ value }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<style scoped>
.material-limits { margin: 20px 0 24px; }
header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { padding: 8px 10px; border-bottom: 1px solid var(--el-border-color-lighter); text-align: left; vertical-align: top; line-height: 1.6; }
th { width: 8em; color: var(--el-text-color-primary); }
td { color: var(--el-text-color-regular); }
</style>
