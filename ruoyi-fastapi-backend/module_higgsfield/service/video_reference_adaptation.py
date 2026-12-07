"""Seedance 标准版参考视频的时长分配与提交副本。"""

import os
import subprocess
from decimal import Decimal, InvalidOperation, ROUND_DOWN
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from module_higgsfield.service.video_reference_padding import check_video_inputs, check_video_stream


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


def video_needs_copy(storage, key, item, length, policy):
    if 'reference_video' not in policy.roles:
        raise ValueError('当前通道没有开放视频参考')
    try:
        check_video_inputs([item])
        check_video_stream(storage, key, item['mimeType'])
        if length == Decimal(item['seconds']) and int(item['byteSize']) <= policy.mime_limits.get(item['mimeType'], 0):
            return False
    except ValueError:
        pass
    if not policy.mime_limits.get('video/mp4'):
        raise ValueError('当前通道没有开放 MP4 兼容副本上传')
    return True


def prepare_video(storage, key, item, length, tail, policy):
    if not video_needs_copy(storage, key, item, length, policy):
        return None
    w, h = item.get('width'), item.get('height')
    if not w or not h:
        raise ValueError('无法读取原视频尺寸，请重新上传')
    ratio = max(0.4, min(2.5, w / h))
    width = round(720 * max(1, ratio) / 2) * 2
    height = round(720 / min(1, ratio) / 2) * 2
    start = Decimal(item['seconds']) - length if tail else 0
    limit = min(200_000_000, policy.mime_limits['video/mp4'])
    bitrate = min(4_000_000, int(limit * 7 / float(length)) - 160_000)
    if bitrate < 100_000:
        raise ValueError('通道容量过小，无法生成兼容视频副本')
    filters = (f'fps=30,scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
               f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1')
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
                '-map', '0:a:0?', '-map_metadata', '-1', '-vf', filters, '-c:v', 'libx264',
                '-threads', '2', '-pix_fmt', 'yuv420p', '-preset', 'fast', '-b:v', str(bitrate),
                '-maxrate', str(bitrate), '-bufsize', str(bitrate), '-c:a', 'aac', '-b:a', '128k',
                '-movflags', '+faststart', str(output)], capture_output=True, check=True, timeout=180, **extra)
        except (OSError, subprocess.SubprocessError):
            raise ValueError('无法自动转换参考视频，请检查文件是否损坏及 FFmpeg 是否可用') from None
        if not 0 < output.stat().st_size <= limit:
            raise ValueError('转换后的视频超出通道容量，请减少片段时长')
        data = output.read_bytes()
        return data, 'video/mp4', sha256(data).hexdigest()
