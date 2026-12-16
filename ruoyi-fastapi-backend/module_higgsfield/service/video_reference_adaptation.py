"""Seedance 标准版参考视频的时长分配与提交副本。"""

import os
import subprocess
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from module_higgsfield.service.video_reference_padding import check_video_inputs, read_video_stream, validate_video_stream


def check_selected_visuals(media):
    """在制作端预检和提交时按所选原素材校验尺寸与大小。"""
    for item in media:
        kind = item['mediaType']
        if kind not in ('image', 'video'):
            continue
        video = kind == 'video'
        label = f'第 {item["ordinal"] + 1} 项' + ('视频' if video else '图片')
        if video and item.get('mimeType') not in ('video/mp4', 'video/quicktime'):
            raise ValueError(f'{label}请选择 MP4 或 MOV')
        size = int(item['byteSize'])
        if video and size > 500_000_000:
            raise ValueError(f'{label}超过 500 MB，请压缩或更换视频')
        if not video and size >= 30_000_000:
            raise ValueError(f'{label}须小于 30 MB，请压缩或更换图片')
        width, height = item.get('width'), item.get('height')
        if not width or not height:
            raise ValueError(f'{label}缺少有效尺寸，请重新上传')
        dimensions = f'{label}尺寸为 {width} × {height}'
        if min(width, height) < 300 or max(width, height) > 6000:
            raise ValueError(f'{dimensions}，宽和高均须在 300～6000 像素之间')
        if not 0.4 <= width / height <= 2.5:
            raise ValueError(f'{dimensions}，宽高比须在 2:5～5:2 之间，请裁剪或更换素材')
        if video and not 407696 <= width * height <= 8847360:
            raise ValueError(f'{dimensions}，视频总像素须在 407,696～8,847,360 之间，请调整分辨率')


def selected_video_lengths(media, task_type):
    """按原始时长检查本次选择，避免超额片段被静默裁短。"""
    lengths = video_lengths(media, task_type)
    total = sum(Decimal(str(item['seconds'])) for item in media if item['mediaRole'] == 'reference_video')
    if total > 30:
        raise ValueError(f'参考视频合计 {total.normalize():f} 秒，超过 30 秒上限 {(total - 30).normalize():f} 秒，请移除或缩短片段。')
    return lengths


def video_lengths(media, task_type):
    """先保障各段最低时长，剩余时间按各段可用长度分配。"""
    videos = [item for item in media if item['mediaRole'] == 'reference_video']
    minimum = Decimal(4 if task_type == 'edit' else 2)
    if not videos and task_type in ('edit', 'extend'):
        raise ValueError('请先选择待编辑或延长的原片')
    if len(videos) > 10 or minimum * len(videos) > 30:
        raise ValueError(f'每段至少 {minimum} 秒，本次最多保留 {min(10, int(30 / minimum))} 段视频，请移除多余片段')
    lengths = {}
    for index, item in enumerate(videos, 1):
        try:
            seconds = Decimal(str(item.get('seconds')))
        except InvalidOperation:
            raise ValueError(f'第 {index} 段视频缺少有效时长，请重新上传') from None
        if not seconds.is_finite() or seconds < minimum:
            raise ValueError(f'第 {index} 段视频至少需要 {minimum} 秒，请更换较长的片段')
        lengths[item['ordinal']] = min(seconds, Decimal(30))
    if sum(lengths.values()) <= 30:
        return lengths
    budget = 30 - minimum * len(videos)
    excess = sum(lengths.values()) - minimum * len(videos)
    for key, seconds in lengths.items():
        lengths[key] = minimum + ((seconds - minimum) * budget / excess).quantize(Decimal('0.1'), rounding=ROUND_DOWN)
    return lengths


def video_needs_copy(storage, key, item, length, policy, *, facts=None):
    if 'reference_video' not in policy.roles:
        raise ValueError('当前通道没有开放视频参考')
    # 无法读取原片时直接报错，只有能探测的媒体才尝试生成兼容副本。
    facts = facts or read_video_stream(storage, key)
    try:
        check_video_inputs([item])
        validate_video_stream(facts, item['mimeType'])
        if length == Decimal(item['seconds']) and int(item['byteSize']) <= policy.mime_limits.get(item['mimeType'], 0):
            return False
    except ValueError:
        pass
    if not policy.mime_limits.get('video/mp4'):
        raise ValueError('当前通道没有开放 MP4 兼容副本上传')
    return True


def prepare_video(storage, key, item, length, tail, policy):
    facts = read_video_stream(storage, key)
    if not video_needs_copy(storage, key, item, length, policy, facts=facts):
        return None
    w, h = item.get('width'), item.get('height')
    if not w or not h:
        raise ValueError('无法读取原视频尺寸，请重新上传')
    # 合规原片保留画幅及帧率，奇数边长补齐到偶数。旧任务的越界尺寸仍沿用原有适配。
    filters = [] if 24 <= facts['frameRate'] <= 60 else ['fps=30']
    if 300 <= min(w, h) and max(w, h) <= 6000 and 407696 <= w*h <= 8847360 and 0.4 <= w/h <= 2.5:
        filters.append('pad=ceil(iw/2)*2:ceil(ih/2)*2')
    else:
        ratio = max(0.4, min(2.5, w / h))
        width = round(720 * max(1, ratio) / 2) * 2
        height = round(720 / min(1, ratio) / 2) * 2
        filters.extend([f'scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2',
                        f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2', 'setsar=1'])
    start = Decimal(item['seconds']) - length if tail else 0
    limit = min(200_000_000, policy.mime_limits['video/mp4'])
    bitrate = min(80_000_000, int(limit * 7 / float(length)) - 160_000)
    if bitrate < 100_000:
        raise ValueError('通道容量过小，无法生成兼容视频副本')
    with storage.open_key(key) as source, TemporaryDirectory() as directory:
        if file_digest(source, 'sha256').hexdigest() != item['sha256']:
            raise ValueError('原视频与固定素材版本不一致，请重新上传')
        source.seek(0)
        path = str(source.name) if os.name == 'nt' else f'/proc/self/fd/{source.fileno()}'
        extra = {} if os.name == 'nt' else {'pass_fds': (source.fileno(),)}
        output = Path(directory) / 'reference.mp4'
        try:
            subprocess.run([os.environ.get('HF_FFMPEG', 'ffmpeg'), '-nostdin', '-v', 'error',
                '-protocol_whitelist', 'file,pipe', '-format_whitelist', 'mov,matroska,webm,avi',
                '-threads', '2', '-ss', str(start), '-i', path, '-t', str(length), '-map', '0:v:0',
                '-map', '0:a:0?', '-map_metadata', '-1', '-vf', ','.join(filters), '-c:v', 'libx264',
                '-threads', '2', '-pix_fmt', 'yuv420p', '-preset', 'veryfast', '-crf', '18',
                '-maxrate', str(bitrate), '-bufsize', str(bitrate), '-c:a', 'aac', '-b:a', '128k',
                '-movflags', '+faststart', str(output)], capture_output=True, check=True, timeout=180, **extra)
        except (OSError, subprocess.SubprocessError):
            raise ValueError('无法自动转换参考视频，请检查文件是否损坏及 FFmpeg 是否可用') from None
        if not 0 < output.stat().st_size <= limit:
            raise ValueError('转换后的视频超出通道容量，请减少片段时长')
        data = output.read_bytes()
        return data, 'video/mp4', sha256(data).hexdigest()
