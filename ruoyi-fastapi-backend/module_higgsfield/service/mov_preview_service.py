"""为浏览器临时封装 MOV，归档、下载和模型引用仍使用原件。"""

import asyncio
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from exceptions.exception import ServiceWarning


class MovPreviewService:
    gate = asyncio.Semaphore(2)

    @staticmethod
    def render(source, storage, stack):
        """兼容的 H.264 只换容器，PCM 等音轨转 AAC。临时文件随响应关闭。"""
        probe = Path(storage.policy.ffprobe)
        executable = os.environ.get('HF_FFMPEG') or str(probe.with_name('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'))
        path = str(source.name) if os.name == 'nt' else f'/proc/self/fd/{source.fileno()}'
        extra = {} if os.name == 'nt' else {'pass_fds': (source.fileno(),)}
        options = ['-v', 'error', '-protocol_whitelist', 'file,pipe', '-format_whitelist', 'mov']
        try:
            target = Path(stack.enter_context(TemporaryDirectory())) / 'preview.mp4'
            result = subprocess.run(
                [str(probe), *options, '-select_streams', 'v:0', '-show_entries', 'stream=codec_name,pix_fmt',
                 '-of', 'json', path], capture_output=True, check=True, timeout=15, **extra,
            )
            video = json.loads(result.stdout)['streams'][0]
            codec = ['-c:v', 'copy'] if video.get('codec_name') == 'h264' and video.get('pix_fmt') == 'yuv420p' else [
                '-c:v', 'libx264', '-threads', '2', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
                '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2',
            ]
            subprocess.run(
                [executable, '-nostdin', *options, '-threads', '2', '-i', path, '-map', '0:v:0', '-map', '0:a:0?',
                 '-map_metadata', '-1', '-map_chapters', '-1', *codec, '-c:a', 'aac', '-ac', '2',
                 '-movflags', '+faststart', str(target)], capture_output=True, check=True, timeout=100, **extra,
            )
            return stack.enter_context(target.open('rb'))
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
            raise ServiceWarning(message='MOV 预览转换失败，请下载原视频查看',
                                 data={'errorCode': 'MOV_PREVIEW_FAILED'}) from None
