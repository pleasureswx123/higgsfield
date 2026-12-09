import type { DraftReference, ModelCapability } from '@/api/creation'
import type { ReferenceCandidate, ReferenceFile } from '@/api/references'

// 临时记录新选片段的时长；Symbol 不写入草稿或提交请求，恢复草稿后从素材版本读取。
const clipSeconds = Symbol('clipSeconds')
type MeasuredReference = DraftReference & { [clipSeconds]?: number }

export function seedanceDurationIssue(model: ModelCapability | null | undefined, seconds: number, kind: '视频' | '音频') {
  const total = Number(seconds.toFixed(6))
  if (!model?.videoReferenceMode?.adaptiveFrameRatio || total <= 30) return ''
  const excess = Number((total - 30).toFixed(6))
  return `参考${kind}合计 ${total} 秒，超过 30 秒上限 ${excess} 秒，请移除或缩短片段。`
}

export function isGptImage2(model?: ModelCapability | null) {
  return model?.kind === 'image' && (model.gptImageEdit ?? model.menuMeta?.aliases?.includes('mm-imagen2'))
}

export function imageFileIssue(mime: string, bytes: number) {
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(mime)) return '请选择 PNG、JPEG 或 WebP 图片'
  if (!Number.isFinite(bytes) || bytes <= 0) return '图片文件为空，请重新选择图片'
  return bytes >= 50_000_000 ? '请将图片压缩至小于 50 MB 后再添加' : ''
}

export function referenceFileIssue(file: ReferenceFile, model?: ModelCapability | null, beforeUpload = false) {
  if (isGptImage2(model)) return imageFileIssue(file.mimeType, Number(file.byteSize))
  const h3 = model?.menuMeta?.family === 'H3' || model?.menuMeta?.aliases?.includes('mm-h3')
  const seedance = model?.videoReferenceMode?.adaptiveFrameRatio
  if (!h3 && !seedance) return ''
  if (!Number.isFinite(Number(file.byteSize)) || Number(file.byteSize) <= 0) return '素材为空，请重新选择'
  const kind = file.mimeType?.split('/')[0] || ''
  if (!beforeUpload && ['image', 'video'].includes(kind) && !(Number.isInteger(file.width) && Number(file.width) > 0 && Number.isInteger(file.height) && Number(file.height) > 0))
    return '无法读取素材宽高，请重新导出并上传，或更换素材'
  if (!['image', 'video', 'audio'].includes(kind)) return '请选择当前模式支持的图片、视频或音频文件'
  if (h3) {
    const limits: Record<string, number> = { 'image/png': 30, 'image/jpeg': 30, 'image/webp': 30,
      'image/heic': 30, 'image/heif': 30, 'video/mp4': 50, 'video/quicktime': 50, 'audio/wav': 15, 'audio/mpeg': 15 }
    const limit = limits[file.mimeType]
    if (!limit) {
      if (kind === 'video') return 'H3 参考视频格式须为 MP4 或 MOV，请转换格式或更换视频'
      if (kind === 'audio') return 'H3 参考音频格式须为 WAV 或 MP3，请转换格式或更换音频'
      return 'H3 参考图请选择 JPEG、PNG、WebP、HEIC 或 HEIF 格式'
    }
    if (Number(file.byteSize) > limit * 1_000_000) return `此素材超过 H3 单文件 ${limit} MB 上限，请压缩至 ${limit} MB 以内后再添加`
    const { width, height } = file
    if (width && height) {
      if (Math.min(width, height) < 256 || Math.max(width, height) > 5760)
        return `素材尺寸为 ${width} × ${height}，请将宽高分别调整到 256～5760 像素后再添加`
      if (Math.max(width / height, height / width) > 2.5)
        return `素材尺寸为 ${width} × ${height}，请将素材裁剪到 2:5～5:2 的宽高比后再添加`
    }
  } else if (kind === 'image' || kind === 'video') {
    const video = kind === 'video'
    const label = video ? '视频' : '图片'
    if (video && !['video/mp4', 'video/quicktime'].includes(file.mimeType)) return '参考视频请选择 MP4 或 MOV'
    if (video && Number(file.byteSize) > 200_000_000) return '每段参考视频最大为 200 MB，请压缩或更换视频'
    if (!video && !['image/jpeg', 'image/png', 'image/webp', 'image/bmp', 'image/tiff', 'image/gif', 'image/heic', 'image/heif'].includes(file.mimeType))
      return '参考图格式不支持，请转为 JPEG 或 PNG 后再添加'
    if (!video && Number(file.byteSize) >= 30_000_000) return '每张参考图片须小于 30 MB，请压缩或更换图片'
    const { width, height } = file
    if (width && height) {
      const size = `${label}尺寸为 ${width} × ${height}`
      if (Math.min(width, height) < 300 || Math.max(width, height) > 6000)
        return `${size}，请将宽和高分别调整到 300～6000 像素后再添加`
      if (width / height < 0.4 || width / height > 2.5)
        return `${size}，宽高比须在 2:5～5:2 之间，请裁剪或更换素材`
      if (video && (width * height < 407696 || width * height > 8847360))
        return `${size}，视频总像素须在 407,696～8,847,360 之间，请调整分辨率`
    }
  } else if (kind === 'audio' && (!['audio/wav', 'audio/mpeg'].includes(file.mimeType) || Number(file.byteSize) > 15_000_000)) {
    return !['audio/wav', 'audio/mpeg'].includes(file.mimeType) ? '请转换为 WAV 或 MP3 后再添加音频' : '参考音频最多 15 MB，请压缩至 15 MB 以内后再添加'
  }
  if (kind === 'audio' || kind === 'video') {
    const min = kind === 'video' && model?.inputMethod === 'edit' ? 4 : 2
    const max = h3 ? 15 : 30
    if (!beforeUpload && !(Number.isFinite(Number(file.seconds)) && Number(file.seconds) > 0))
      return '无法读取片段时长，请重新导出并上传，或更换素材'
    if (file.seconds != null && (Number(file.seconds) < min || Number(file.seconds) > max))
      return Number(file.seconds) < min
        ? `该片段仅 ${file.seconds} 秒，请换成至少 ${min} 秒的片段`
        : `该片段长 ${file.seconds} 秒，请截取 ${min}～${max} 秒后再添加`
  }
  if (kind === 'video' && !beforeUpload) {
    const minFps = h3 ? 23.976 : 24
    if (!file.videoCodec && file.frameRate == null)
      return '无法读取视频编码和帧率，请重新导出为 H.264 视频后上传，或更换素材'
    if (!file.videoCodec || !['h264', 'hevc'].includes(file.videoCodec))
      return '请将视频重新导出为 H.264 或 H.265 编码后上传'
    if (!Number.isFinite(file.frameRate) || Number(file.frameRate) < minFps || Number(file.frameRate) > 60)
      return `请将视频帧率设为 ${minFps}～60 FPS 后重新导出并上传`
    const pcm = !h3 && file.mimeType === 'video/quicktime'
    if (!Array.isArray(file.audioCodecs) || file.audioCodecs.some(codec =>
      !['aac', 'mp3'].includes(codec) && !(pcm && codec.startsWith('pcm_'))))
      return `请将视频音轨转为 AAC、MP3${pcm ? ' 或 PCM' : ''}，或移除音轨后重新上传`
  }
  return ''
}

/** 元素默认只选主图；显式多选按修订原顺序固定，拒绝混入其他来源。 */
export function selectReferenceMedia(
  candidate: ReferenceCandidate,
  selected?: string[],
): ReferenceCandidate {
  if (candidate.kind !== 'element') return candidate
  const ids = selected ?? [candidate.primaryAssetVersionId || candidate.assetVersionIds[0]!]
  if (!ids.length || ids.some((id) => !id || !candidate.assetVersionIds.includes(id)))
    throw new Error('请选择当前元素修订中的有效图片')
  return {
    ...candidate,
    assetVersionIds: candidate.assetVersionIds.filter((id) => ids.includes(id)),
  }
}

/** 候选角色对应的媒体类型沿用引用检索接口契约。 */
export function compatibleReferenceRoles(
  candidate: ReferenceCandidate,
  model?: ModelCapability | null,
): string[] {
  const mediaTypes: Record<string, string> = {
    reference_image: 'image',
    reference_person: 'image',
    first_frame: 'image',
    last_frame: 'image',
    reference_video: 'video',
    reference_audio: 'audio',
  }
  const roles = candidate.allowedMediaRoles.filter((role) => {
    if (!model) return true
    const rule = model.referenceRules.roles[role]
    return Boolean(rule && rule.maxCount > 0 && rule.mediaTypes.includes(mediaTypes[role] || ''))
  })
  if (candidate.kind === 'asset' && candidate.isFictionalPerson && roles.includes('reference_person'))
    return roles.filter(role => role !== 'reference_image')
  // 人物性质随元素固定修订返回，两个引用入口共用默认选择策略。
  if (
    candidate.kind === 'element' &&
    candidate.isFictionalPerson &&
    roles.includes('reference_person')
  )
    return ['reference_person', ...roles.filter((role) => role !== 'reference_person')]
  return roles
}

function checkCandidateFile(candidate: ReferenceCandidate, id: string, role: string, model?: ModelCapability | null, beforeUpload = false) {
  const file = candidate.files?.[id]
  if (!file && (isGptImage2(model) || model?.videoReferenceMode?.adaptiveFrameRatio || model?.menuMeta?.family === 'H3' || model?.menuMeta?.aliases?.includes('mm-h3')))
    throw new Error('缺少素材规格，请重新选择或重新上传素材')
  const rule = model?.referenceRules.roles[role]
  if (file && rule && !rule.mediaTypes.includes(file.mimeType?.split('/')[0] || ''))
    throw new Error('该位置不支持此类素材，请选择与当前用途匹配的文件')
  const issue = file && referenceFileIssue(file, model, beforeUpload)
  if (issue) throw new Error(issue)
}

export function appendCandidate(
  current: DraftReference[],
  candidate: ReferenceCandidate,
  role: string,
  model?: ModelCapability | null,
  beforeUpload = false,
): DraftReference[] {
  if (!compatibleReferenceRoles(candidate, model).includes(role))
    throw new Error('候选素材或当前模型不支持此引用角色')
  const versions = ['first_frame', 'last_frame'].includes(role)
    ? [candidate.primaryAssetVersionId || candidate.assetVersionIds[0]].filter(
        (id): id is string => !!id,
      )
    : candidate.assetVersionIds
  for (const id of versions) {
    checkCandidateFile(candidate, id, role, model, beforeUpload)
  }
  const fresh = versions.filter(
    (id) =>
      !current.some(
        (item) =>
          item.assetVersionId === id &&
          item.mediaRole === role &&
          item.elementRevisionId === (candidate.elementRevisionId || null),
      ),
  )
  if (!fresh.length) throw new Error('所选引用已经加入草稿')
  if (current.length + fresh.length > 200) throw new Error('一份草稿最多保存200项素材引用')
  if (model) {
    const byRole = new Set(current.map(item => item.mediaRole + ':' + item.assetVersionId))
    const beforeTotal = byRole.size
    for (const id of fresh) byRole.add(role + ':' + id)
    const roles = [...byRole].map(key => key.split(':')[0])
    const h3 = model.menuMeta?.family === 'H3' || model.menuMeta?.aliases?.includes('mm-h3')
    if (role === 'reference_audio' || role === 'reference_video') {
      if (h3 && role === 'reference_audio' && !roles.some(value => ['reference_video', 'reference_image'].includes(value)))
        throw new Error('请先添加参考图或视频，再添加参考音频')
      const ids = [...new Set([...current.filter(r => r.mediaRole === role).map(r => r.assetVersionId), ...fresh])]
      const measured = new Map(current.map(item => [item.assetVersionId, (item as MeasuredReference)[clipSeconds]]))
      const label = role === 'reference_video' ? '视频' : '音频'
      const durationOf = (id: string) => Number(candidate.files?.[id]?.seconds ?? measured.get(id) ?? model.referenceSeconds?.[id])
      const durations = ids.map(durationOf)
      if ((h3 || model.videoReferenceMode?.adaptiveFrameRatio) && !beforeUpload && model.referenceSeconds !== undefined &&
          durations.some(value => !Number.isFinite(value) || value <= 0))
        throw new Error(`暂时无法确认参考${label}时长，请稍后再选或重新上传素材`)
      const seconds = durations.reduce((sum, value) => sum + (Number.isFinite(value) ? value : 0), 0)
      const limit = h3 ? 15 : model.videoReferenceMode?.adaptiveFrameRatio ? 30 : Infinity
      if (Number(seconds.toFixed(6)) > limit) {
        const currentIds = new Set(current.filter(item => item.mediaRole === role).map(item => item.assetVersionId))
        const selected = [...currentIds].reduce((sum, id) => sum + (durationOf(id) || 0), 0)
        const format = (value: number) => Number(value.toFixed(6))
        throw new Error(`已选${label} ${format(selected)} 秒，加入后将超过 ${limit} 秒上限（合计约 ${format(seconds)} 秒）。请将参考${label}总时长至少减少 ${format(seconds - limit)} 秒。`)
      }
      if (role === 'reference_video' && model.inputMethod === 'edit' && ids.length * 4 > 30)
        throw new Error('视频编辑时每段至少 4 秒，参考视频合计最多 30 秒')
    }
    const mode = model.videoReferenceMode
    if (mode?.adaptiveFrameRatio && role === 'last_frame' && !roles.includes('first_frame'))
      throw new Error('请先选择首帧，再添加尾帧')
    if (mode?.adaptiveFrameRatio && roles.some(r => r === 'first_frame' || r === 'last_frame') &&
        roles.some(r => r !== 'first_frame' && r !== 'last_frame'))
      throw new Error('首尾帧与普通参考素材不能混用，请移除其他参考素材后设置首尾帧，或切到自由创作使用参考素材')
    const addedCount = byRole.size - beforeTotal
    const checkCount = (label: string, unit: string, after: number, limit: number) => {
      if (after > limit)
        throw new Error(`已选${label} ${after - addedCount} ${unit}，加入后将有 ${after} ${unit}，最多 ${limit} ${unit}。请少选或从创作栏移除 ${after - limit} ${unit}${label}。`)
    }
    if (mode?.maxReferenceImages != null && ['reference_image', 'reference_person'].includes(role))
      checkCount('参考图', '张', roles.filter(r => r === 'reference_image' || r === 'reference_person').length, mode.maxReferenceImages)
    const count = roles.filter(value => value === role).length
    const roleLimit = model.referenceRules.roles[role]!.maxCount
    if (role === 'reference_video')
      checkCount('参考视频', '段', count, Math.min(roleLimit, mode?.maxReferenceVideos ?? roleLimit))
    else if (role === 'reference_audio')
      checkCount('参考音频', '段', count, Math.min(roleLimit, mode?.adaptiveFrameRatio ? 10 : roleLimit))
    else
      checkCount('图片', '张', count, roleLimit)
    if (isGptImage2(model)) checkCount('图片', '张', byRole.size, 16)
    checkCount('素材', '项', byRole.size, model.referenceRules.maxTotal)
  }
  const next =
    current.reduce(
      (max, item) => (BigInt(item.referenceKey) > max ? BigInt(item.referenceKey) : max),
      0n,
    ) + 1n
  if (next > 9223372036854775807n) throw new Error('引用编号已达到上限，请新建草稿')
  const added = fresh.map((assetVersionId) => ({
      ...(candidate.files?.[assetVersionId]?.seconds != null ? { [clipSeconds]: Number(candidate.files[assetVersionId]!.seconds) } : {}),
      referenceKey: String(next),
      assetVersionId,
      elementRevisionId: candidate.elementRevisionId || null,
      mediaRole: role,
      ordinal: 0,
    }))
  const ordered = role === 'first_frame' && model?.videoReferenceMode?.adaptiveFrameRatio
    ? [...added, ...current] : [...current, ...added]
  return ordered.map((item, ordinal) => ({ ...item, ordinal }))
}

/** 多视频模型按序追加；单视频模型替换前检查已有提示词引用。 */
export function selectCandidate(
  current: DraftReference[],
  candidate: ReferenceCandidate,
  role: string,
  model?: ModelCapability | null,
  protectedKeys: string[] = [],
  beforeUpload = false,
): DraftReference[] {
  if (role === 'first_frame' || role === 'last_frame') {
    const old = current.find(item => item.mediaRole === role)
    if (!old) return appendCandidate(current, candidate, role, model, beforeUpload)
    const version = candidate.primaryAssetVersionId || candidate.assetVersionIds[0]
    if (old.assetVersionId === version && old.elementRevisionId === (candidate.elementRevisionId || null)) return current
    if (protectedKeys.includes(old.referenceKey)) throw new Error('提示词仍提及当前帧，请先移除对应提及再更换')
    return appendCandidate(current.filter(item => item !== old), candidate, role, model, beforeUpload)
  }
  if (role !== 'reference_video' || (model?.referenceRules.roles.reference_video?.maxCount ?? 0) > 1) return appendCandidate(current, candidate, role, model, beforeUpload)
  const videos = current.filter((item) => item.mediaRole === 'reference_video')
  if (videos.some((item) => protectedKeys.includes(item.referenceKey)))
    throw new Error('提示词仍提及当前视频，请先编辑提示词再替换')
  const remaining = current.filter((item) => item.mediaRole !== 'reference_video')
  const result = appendCandidate(
    remaining,
    { ...candidate, assetVersionIds: candidate.assetVersionIds.slice(0, 1) },
    role,
    model,
    beforeUpload,
  )
  const next =
    current.reduce(
      (max, item) => (BigInt(item.referenceKey) > max ? BigInt(item.referenceKey) : max),
      0n,
    ) + 1n
  if (next > 9223372036854775807n) throw new Error('引用编号已达到上限，请新建草稿')
  return result.map((item) =>
    item.mediaRole === 'reference_video' ? { ...item, referenceKey: String(next) } : item,
  )
}

export function moveReference(
  current: DraftReference[],
  index: number,
  offset: number,
): DraftReference[] {
  const target = index + offset
  if (target < 0 || target >= current.length) return current
  const result = [...current]
  ;[result[index], result[target]] = [result[target]!, result[index]!]
  return result.map((item, ordinal) => ({ ...item, ordinal }))
}

/** 用户确认升级后替换同一提及的固定来源，提示词引用键保持不变。 */
export function upgradeReferenceGroup(
  current: DraftReference[],
  key: string,
  oldRevision: string,
  candidate: ReferenceCandidate,
  model?: ModelCapability | null,
): DraftReference[] {
  const group = current.filter((item) => item.referenceKey === key)
  if (
    !group.length ||
    group.some((item) => item.elementRevisionId !== oldRevision) ||
    candidate.kind !== 'element' ||
    !candidate.elementRevisionId ||
    candidate.elementRevisionId === oldRevision
  )
    throw new Error('引用已变化，请重新检查元素修订')
  const compatible = compatibleReferenceRoles(candidate, model)
  // 显式升级才采用新修订的人物性质；不改变仍引用旧修订的草稿。
  const roles = [
    ...new Set(
      group.map((item) => {
        if (['reference_image', 'reference_person'].includes(item.mediaRole)) {
          if (candidate.isFictionalPerson && compatible.includes('reference_person'))
            return 'reference_person'
          if (compatible.includes('reference_image')) return 'reference_image'
        }
        return item.mediaRole
      }),
    ),
  ]
  const replacements: DraftReference[] = []
  for (const role of roles) {
    if (!compatibleReferenceRoles(candidate, model).includes(role))
      throw new Error('新修订与当前模型引用角色不兼容')
    const versions = ['first_frame', 'last_frame'].includes(role)
      ? [candidate.primaryAssetVersionId || candidate.assetVersionIds[0]]
      : candidate.assetVersionIds
    if (!versions.length || versions.some((id) => !id || !candidate.assetVersionIds.includes(id)))
      throw new Error('新修订没有可用图片')
    for (const id of new Set(versions)) {
      checkCandidateFile(candidate, id!, role, model)
      replacements.push({
        referenceKey: key,
        assetVersionId: id!,
        elementRevisionId: candidate.elementRevisionId,
        mediaRole: role,
        ordinal: 0,
      })
    }
  }
  const first = current.findIndex((item) => item.referenceKey === key)
  const result = current.flatMap((item, index) =>
    item.referenceKey === key ? (index === first ? replacements : []) : [{ ...item }],
  )
  if (result.length > 200 || (model && result.length > model.referenceRules.maxTotal))
    throw new Error('升级后引用数量超过限制，原引用已保留')
  if (
    model &&
    roles.some(
      (role) =>
        result.filter((item) => item.mediaRole === role).length >
        model.referenceRules.roles[role]!.maxCount,
    )
  )
    throw new Error('升级后该角色图片数量超过当前模型限制，原引用已保留')
  return result.map((item, ordinal) => ({ ...item, ordinal }))
}
