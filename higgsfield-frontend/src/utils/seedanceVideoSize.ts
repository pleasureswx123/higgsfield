// 火山方舟 Seedance 2.5 固定画幅规格，自动画幅在生成前没有确定的像素尺寸。
const sizes: Record<string, Record<string, string>> = {
  '16:9': { '480p': '854 × 480', '720p': '1280 × 720', '1080p': '1920 × 1080', '4k': '3840 × 2160' },
  '4:3': { '480p': '752 × 560', '720p': '1112 × 834', '1080p': '1664 × 1248', '4k': '3326 × 2494' },
  '1:1': { '480p': '640 × 640', '720p': '960 × 960', '1080p': '1440 × 1440', '4k': '2880 × 2880' },
  '3:4': { '480p': '560 × 752', '720p': '834 × 1112', '1080p': '1248 × 1664', '4k': '2494 × 3326' },
  '9:16': { '480p': '480 × 854', '720p': '720 × 1280', '1080p': '1080 × 1920', '4k': '2160 × 3840' },
  '21:9': { '480p': '992 × 432', '720p': '1470 × 630', '1080p': '2206 × 946', '4k': '4398 × 1886' },
}
export function seedanceOutputSizes(ratio: string, resolution: string) {
  const ratios = ratio === 'adaptive' ? Object.keys(sizes) : [ratio]
  return ratios.flatMap(key => {
    const size = seedanceVideoSize(key, resolution)
    if (!size) return []
    const [width, height] = size.split(' × ').map(Number)
    return [{ size, pixels: width! * height! }]
  }).sort((a, b) => a.pixels - b.pixels)
}

export function seedanceVideoSize(ratio: string, resolution: string) {
  return sizes[ratio]?.[resolution.toLowerCase()] ?? ''
}
