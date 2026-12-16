"""视频参考图的直传规则、只读检查和提交副本，预览与工作器共用。"""

import json
import math
import subprocess
from fractions import Fraction
import os
from decimal import Decimal, InvalidOperation
from hashlib import file_digest, sha256
from io import BytesIO

from PIL import Image, ImageOps

from module_higgsfield.entity.vo.provider_media_policy_vo import (
    DirectUploadPolicy,
    ImageDimensions,
    ProviderMediaPolicies,
)
from module_higgsfield.service.project_workspace_service import WorkspaceService

SD_MODELS = {
    f'mm-{site}-sd-{version}{tier}' for site in ('eva', 'nova') for version in ('2.0', '2.5') for tier in ('', '-fast')
}
SEEDANCE_25 = {'mm-eva-sd-2.5', 'mm-nova-sd-2.5'}
SD_DIMENSIONS = ImageDimensions(minEdge=300, maxEdge=6000, minRatio=0.4, maxRatio=2.5)


H3_MIME_LIMITS = {
    **{mime: 30_000_000 for mime in ('image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif')},
    **{mime: 50_000_000 for mime in ('video/mp4', 'video/quicktime')},
    'audio/mpeg': 15_000_000, 'audio/wav': 15_000_000,
}


def upload_policy(alias, version_id, configured=None):
    if configured is None and os.environ.get('HF_PROVIDER_MEDIA_POLICY'):
        try:
            configured = ProviderMediaPolicies.model_validate_json(os.environ['HF_PROVIDER_MEDIA_POLICY'])
        except ValueError:
            WorkspaceService.conflict('PROVIDER_MEDIA_POLICY_INVALID', '此模型的素材上传配置有误，请联系管理员')
    policy = configured.model_versions.get(str(version_id)) if configured else None
    if policy is None and alias == 'mm-h3':
        policy = DirectUploadPolicy(
            roles=['first_frame', 'last_frame', 'reference_image', 'reference_person', 'reference_video', 'reference_audio'],
            mimeLimits=H3_MIME_LIMITS,
            requiredSeconds=3600, evidenceRef='MiniMax H3 视频生成指南：参考素材输入规格',
        )
    if policy is None and alias in SD_MODELS:
        policy = DirectUploadPolicy(
            roles=['first_frame', 'last_frame', 'reference_image', 'reference_person', 'reference_video'] + (['reference_audio'] if alias in SEEDANCE_25 else []),
            imageDimensions=SD_DIMENSIONS if alias in SD_MODELS else None,
            mimeLimits={
                **({'audio/mpeg': 15_000_000, 'audio/wav': 15_000_000} if alias in SEEDANCE_25 else {}),
                **{mime: 20_000_000 for mime in ('image/png', 'image/jpeg', 'image/webp', 'image/gif')},
                **{mime: 500_000_000 for mime in ('video/mp4', 'video/quicktime', 'video/webm')},
            },
            requiredSeconds=3600,
            evidenceRef='网关上传限制及对应 Seedance 版本的输入图片规格',
        )
    if policy is None:
        WorkspaceService.conflict('PROVIDER_MEDIA_POLICY_MISSING', '此模型版本缺少素材上传规则，请联系管理员')
    if alias in SEEDANCE_25:
        # 上传网关可接受更大的文件，供模型读取的副本仍须满足模型输入规格。
        dims = policy.image_dimensions or SD_DIMENSIONS
        minimum = max(dims.min_edge, SD_DIMENSIONS.min_edge)
        maximum = min(dims.max_edge, SD_DIMENSIONS.max_edge)
        if minimum > maximum:
            WorkspaceService.conflict('PROVIDER_MEDIA_POLICY_INVALID', '通道尺寸与 Seedance 输入规格没有交集，请联系管理员')
        bounds = ImageDimensions(minEdge=minimum, maxEdge=maximum,
                                minRatio=max(dims.min_ratio, SD_DIMENSIONS.min_ratio),
                                maxRatio=min(dims.max_ratio, SD_DIMENSIONS.max_ratio))
        limits = {mime: min(limit, 29_999_999 if mime.startswith('image/') else 200_000_000)
                  for mime, limit in policy.mime_limits.items()}
        return policy.model_copy(update={'image_dimensions': bounds, 'mime_limits': limits})
    if alias in SD_MODELS and policy.image_dimensions is None:
        return policy.model_copy(update={'image_dimensions': SD_DIMENSIONS})
    return policy


def reference_mode_policy(alias, rules):
    # 网关发布配置与底层模型分别限流；两类参考图最终使用相同的供应商角色。
    limit = None
    adaptive = alias == 'mm-eva-sd-2.5' or (alias == 'mm-nova-sd-2.5' and 'last_frame' in rules.roles)
    if adaptive:
        published = max((rule.max_count for role, rule in rules.roles.items()
                         if role in ('reference_image', 'reference_person')), default=0)
        limit = min(30, published, rules.max_total)
    elif alias in SD_MODELS or alias == 'mm-h3':
        limit = 9
    mode = {'maxReferenceImages': limit, 'adaptiveFrameRatio': adaptive}
    if adaptive:
        video = rules.roles.get('reference_video')
        mode['maxReferenceVideos'] = min(10, video.max_count, rules.max_total) if video else 0
    return mode


def seedance_frame_input(alias, media, rules, task_type=None):
    """混合参考或仅尾帧时按图片序号生成引导，不修改草稿和固定版本快照。"""
    if alias not in SEEDANCE_25 or task_type in ('edit', 'extend'):
        return media, ''
    roles = {item['mediaRole'] for item in media}
    frames = {'first_frame', 'last_frame'}
    if not roles & frames or ('first_frame' in roles and roles <= frames):
        return media, ''
    rule = rules.roles.get('reference_image')
    if not rule or 'image' not in rule.media_types:
        raise ValueError('该线路未开放参考图，不能通过提示词引导首尾画面')
    images = 0
    labels = {}
    projected = []
    for item in media:
        role = item['mediaRole']
        if item['mediaType'] == 'image':
            images += 1
        if role in frames:
            labels[role] = f'图片 {images}'
            item = {**item, 'mediaRole': 'reference_image'}
        projected.append(item)
    if sum(row['mediaRole'] == 'reference_image' for row in projected) > rule.max_count:
        raise ValueError(f'首尾画面与普通参考图合计最多 {rule.max_count} 张，请减少图片')
    instructions = [f'以{labels[role]}作为{position}画面' for role, position in (
        ('first_frame', '开始'), ('last_frame', '结束')
    ) if role in labels]
    return projected, '视频' + '，'.join(instructions) + '。尽量保持对应画面的构图和主体外观一致。'


def check_audio_inputs(media, task_type):
    clips = [item for item in media if item['mediaRole'] == 'reference_audio']
    if not clips:
        return
    if any(item['mediaRole'] in ('first_frame', 'last_frame') for item in media):
        raise ValueError('当前创作方式不支持参考音频')
    total = Decimal(0)
    for item in clips:
        try:
            seconds = Decimal(str(item.get('seconds')))
        except InvalidOperation:
            raise ValueError('音频缺少有效时长，请重新上传') from None
        if not seconds.is_finite() or not 2 <= seconds <= 30:
            raise ValueError('每段参考音频需要 2～30 秒')
        if item.get('mimeType') not in ('audio/mpeg', 'audio/wav') or not 0 < int(item['byteSize']) <= 15_000_000:
            raise ValueError('参考音频须为 MP3 或 WAV，每个文件最多 15 MB')
        total += seconds
    if len(clips) > 10 or total > 30:
        raise ValueError('最多添加 10 段参考音频，总时长不能超过 30 秒')


def check_h3_inputs(media):
    if media and all(item.get('mediaType') == 'audio' for item in media):
        raise ValueError('请先添加参考图或视频，再添加参考音频')
    totals = {'audio': Decimal(0), 'video': Decimal(0)}
    for item in media:
        kind = item['mediaType']
        limit = H3_MIME_LIMITS.get(item.get('mimeType'), 0)
        if not limit or not 0 < int(item.get('byteSize') or 0) <= limit:
            raise ValueError('H3 输入文件格式或大小不符合要求：图片最多 30 MB，视频 50 MB，音频 15 MB')
        if kind in totals:
            try:
                seconds = Decimal(str(item.get('seconds')))
            except InvalidOperation:
                raise ValueError('参考片段缺少有效时长') from None
            if not seconds.is_finite() or not 2 <= seconds <= 15:
                raise ValueError('H3 每段参考视频或音频须为 2～15 秒')
            totals[kind] += seconds
        if kind in ('image', 'video'):
            w, h = item.get('width') or 0, item.get('height') or 0
            if not (256 <= min(w, h) and max(w, h) <= 5760):
                raise ValueError('H3 输入图像与视频的宽、高须在 256～5760 像素之间')
            if not 0.4 <= w / h <= 2.5:
                raise ValueError('H3 输入图片和参考视频的宽高比须在 2:5～5:2 之间')
    if any(total > 15 for total in totals.values()):
        raise ValueError('H3 参考视频、参考音频的总时长分别最多为 15 秒')


def check_image_roles(alias, media, rules):
    roles = [item['mediaRole'] for item in media]
    mode = reference_mode_policy(alias, rules)
    limit = mode['maxReferenceImages']
    if limit is not None and sum(role in ('reference_image', 'reference_person') for role in roles) > limit:
        raise ValueError(f'普通参考图和人物参考图合计最多 {limit} 张，请减少参考图')
    if 'maxReferenceVideos' in mode and roles.count('reference_video') > mode['maxReferenceVideos']:
        raise ValueError(f"当前模型最多可添加 {mode['maxReferenceVideos']} 段参考视频")
    if mode['adaptiveFrameRatio'] and set(roles) & {'first_frame', 'last_frame'}:
        if set(roles) - {'first_frame', 'last_frame'}:
            raise ValueError('首尾帧与普通参考素材不能混用，请选择一种模式')
        if 'first_frame' not in roles:
            raise ValueError('使用尾帧时请同时选择首帧')
    if alias == 'mm-h3' and set(roles) & {'first_frame', 'last_frame'} and set(roles) - {'first_frame', 'last_frame'}:
        raise ValueError('H3 的首尾帧与普通参考素材不能混用，请选择一种模式')


def read_video_stream(storage, key):
    """通过文件句柄只读探测原片，沿用平台配置的 ffprobe。"""
    with storage.open_key(key) as handle:
        name = str(handle.name) if os.name == 'nt' else f'/proc/self/fd/{handle.fileno()}'
        extra = {} if os.name == 'nt' else {'pass_fds': (handle.fileno(),)}
        try:
            result = subprocess.run([storage.policy.ffprobe, '-v', 'error', '-protocol_whitelist', 'file,pipe',
                '-show_entries', 'format_tags=major_brand:stream=codec_type,codec_name,avg_frame_rate',
                '-of', 'json', name], capture_output=True, check=True, timeout=15, **extra)
            metadata = json.loads(result.stdout)
            streams = metadata['streams']
            video = next(stream for stream in streams if stream['codec_type'] == 'video')
            fps = Fraction(video['avg_frame_rate'])
        except (OSError, StopIteration, KeyError, ValueError, ZeroDivisionError, subprocess.SubprocessError):
            raise ValueError('无法读取视频编码或帧率，请检查原片') from None
    return {
        'videoCodec': video.get('codec_name'),
        'frameRate': float(fps),
        'quickTime': metadata.get('format', {}).get('tags', {}).get('major_brand', '').strip() == 'qt',
        'audioCodecs': [s.get('codec_name') or 'unknown' for s in streams if s['codec_type'] == 'audio'],
    }


def check_video_stream(storage, key, mime, *, h3=False):
    validate_video_stream(read_video_stream(storage, key), mime, h3=h3)


def validate_video_stream(facts, mime, *, h3=False):
    fps = facts['frameRate']
    if h3:
        if facts.get('videoCodec') not in ('h264', 'hevc') or not 23.976 <= fps <= 60:
            raise ValueError('H3 视频须为 H.264 或 H.265 编码，帧率为 23.976～60 FPS')
        if any(codec not in ('aac', 'mp3') for codec in facts['audioCodecs']):
            raise ValueError('H3 视频音轨须为 AAC 或 MP3')
        return
    if facts['videoCodec'] not in ('h264', 'hevc') or not 24 <= fps <= 60:
        raise ValueError('视频须为 H.264 或 H.265 编码，帧率为 24～60 FPS')
    mov = mime == 'video/quicktime' or facts['quickTime']
    for codec in facts['audioCodecs']:
        if codec not in ('aac', 'mp3') and not (mov and codec.startswith('pcm_')):
            raise ValueError('视频音轨须为 AAC 或 MP3，MOV 也可使用 PCM')


def check_video_inputs(media, task_type=None):
    """按标准版规则校验视频，用入库时读取的媒体时长计算。"""
    videos = [item for item in media if item['mediaRole'] == 'reference_video']
    if task_type in ('edit', 'extend') and not videos:
        raise ValueError('请先选择待编辑或延长的原片')
    if len(videos) > 10:
        raise ValueError('最多可添加 10 段参考视频')
    total = Decimal(0)
    minimum = 4 if task_type == 'edit' else 2
    for index, item in enumerate(videos, 1):
        try:
            seconds = Decimal(str(item.get('seconds')))
        except InvalidOperation:
            raise ValueError(f'视频 {index} 缺少有效时长，请重新上传') from None
        if not seconds.is_finite() or not minimum <= seconds <= 30:
            raise ValueError(f'视频 {index} 时长须在 {minimum}～30 秒之间')
        if item.get('mimeType') not in ('video/mp4', 'video/quicktime') or int(item['byteSize']) > 200_000_000:
            raise ValueError(f'视频 {index} 需要 MP4 或 MOV 格式，且不能超过 200 MB')
        w, h = item.get('width') or 0, item.get('height') or 0
        if not (300 <= min(w, h) and max(w, h) <= 6000 and 407696 <= w*h <= 8847360 and 0.4 <= w/h <= 2.5):
            raise ValueError(f'视频 {index} 的尺寸、像素数或宽高比超出模型要求')
        total += seconds
    if total > 30:
        raise ValueError(f'参考视频合计 {total.normalize():f} 秒，超过 30 秒，请减少片段')
    return total


def requires_copy(item, policy):
    mime = item['mimeType']
    limit = policy.mime_limits.get(mime, 0)
    if item['mediaRole'] not in policy.roles:
        raise ValueError('模型上传通道不支持此引用角色，请更换素材用途')
    size = int(item['byteSize'])
    if size <= 0:
        raise ValueError('素材为空，请重新上传')
    if item['mediaType'] != 'image':
        if size > limit:
            raise ValueError('视频格式或文件大小超出模型上传范围，请更换参考视频')
        return False
    rule = policy.image_dimensions
    w, h = item.get('width'), item.get('height')
    transform = size > limit or (
        rule
        and w
        and h
        and (min(w, h) < rule.min_edge or max(w, h) > rule.max_edge or not rule.min_ratio <= w / h <= rule.max_ratio)
    )
    if transform and not any(k in policy.mime_limits for k in ('image/png', 'image/jpeg', 'image/webp')):
        raise ValueError('模型没有可用于自动转换的图片格式，请更换图片或联系管理员')
    return bool(transform)


def prepare_image(storage, key, item, policy, *, inspect_original=False, preserve_alpha=False):
    """对旧记录从原件补读尺寸；检查时验证来源及解码，始终只写内存。"""
    transform = requires_copy(item, policy)
    if (
        not inspect_original
        and not transform
        and (item.get('width') and item.get('height') or not policy.image_dimensions)
    ):
        return None
    with storage.open_key(key) as source:
        if file_digest(source, 'sha256').hexdigest() != item['sha256']:
            raise ValueError('原文件与素材版本不一致，请重新上传')
        source.seek(0)
        try:
            with Image.open(source) as original:
                if (
                    getattr(original, 'n_frames', 1) != 1
                    or original.width * original.height > storage.policy.max_pixels
                ):
                    raise ValueError('仅能处理平台像素上限内的单帧图片，请更换静态图片')
                transform = requires_copy(dict(item, width=original.width, height=original.height), policy)
                if not transform:
                    if inspect_original:
                        original.load()
                    return None
                picture = ImageOps.exif_transpose(original).convert('RGBA')
        except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValueError('图片无法安全解码，请重新上传有效的静态图片') from exc
    rule = policy.image_dimensions
    if rule:
        picture.thumbnail((rule.max_edge, rule.max_edge), Image.Resampling.LANCZOS)
        w, h = picture.size
        if max(w, h) < rule.min_edge:
            scale = rule.min_edge / max(w, h)
            picture = picture.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.LANCZOS)
        w, h = picture.size
        size = (
            max(w, rule.min_edge, math.ceil(h * rule.min_ratio)),
            max(h, rule.min_edge, math.ceil(w / rule.max_ratio)),
        )
    else:
        size = picture.size
    if math.prod(size) > storage.policy.max_pixels:
        raise ValueError('适配后的画布超出平台像素上限，请降低原图分辨率')
    transparent = preserve_alpha and picture.getchannel('A').getextrema()[0] < 255
    canvas = Image.new('RGBA' if transparent else 'RGB', size, 0)
    canvas.paste(picture, ((size[0] - picture.width) // 2, (size[1] - picture.height) // 2), None if transparent else picture)
    # 高噪点大图即使降低编码质量仍可能超限，逐步缩小上传副本。
    while True:
        for fmt, mime, options in [
            ('PNG', 'image/png', {}),
            ('JPEG', 'image/jpeg', {'quality': 90}),
            ('WEBP', 'image/webp', {'quality': 85}),
            ('JPEG', 'image/jpeg', {'quality': 70}),
        ]:
            if mime not in policy.mime_limits or transparent and fmt == 'JPEG':
                continue
            stream = BytesIO()
            canvas.save(stream, format=fmt, **options)
            if stream.tell() <= policy.mime_limits[mime]:
                data = stream.getvalue()
                return data, mime, sha256(data).hexdigest()
        shortest = min(canvas.size)
        minimum = rule.min_edge if rule else 1
        if shortest <= minimum:
            break
        scale = max(0.75, minimum / shortest)
        canvas = canvas.resize(tuple(max(minimum, int(edge * scale)) for edge in canvas.size),
                               Image.Resampling.LANCZOS)
    raise ValueError('自动压缩后仍超过模型上传大小限制，请换用较小的图片')
