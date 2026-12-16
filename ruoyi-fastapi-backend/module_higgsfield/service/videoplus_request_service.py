"""将固定引用快照编译为VideoPlus请求，不生成外部媒体地址。"""

import re

from pydantic import SecretStr

from module_higgsfield.entity.vo.model_capability_vo import ModelCapabilities
from module_higgsfield.service.video_reference_adaptation import video_lengths
from module_higgsfield.service.video_reference_padding import SEEDANCE_25, seedance_frame_input, check_audio_inputs, check_h3_inputs, check_image_roles, check_video_inputs
from module_higgsfield.service.model_capability_service import ModelCapabilityService
from utils.output_source_util import validate_output_source

VIDEO_PARAMETERS = {
    'resolution',
    'output_format',
    'duration',
    'ratio',
    'generate_audio',
    'bitrate_mode',
    'seed',
    'watermark',
    'execution_expires_after',
    'service_tier',
    'return_last_frame',
    'safety_identifier',
}
MEDIA_ROLES = {'image': {'first_frame', 'last_frame', 'reference_image', 'reference_person'}, 'video': {'reference_video'}, 'audio': {'reference_audio'}}
MEDIA_LABELS = {'image': '图片', 'video': '视频', 'audio': '音频'}


class VideoPlusRequestService:
    @staticmethod
    def video(
        gateway_alias: str,
        capabilities: ModelCapabilities,
        snapshot: dict,
        media_urls: dict[int, SecretStr] | None = None,
        *, native: bool = False,
    ) -> dict:
        if native and gateway_alias not in SEEDANCE_25 and gateway_alias != 'mm-h3':
            raise ValueError('此模型尚未接通新版视频生成')
        stage = snapshot.get('videoStage')
        if stage and (not native or gateway_alias not in SEEDANCE_25):
            raise ValueError('当前线路不支持样片模式')
        output_format = snapshot.get('parameters', {}).get('output_format')
        if output_format is not None and (gateway_alias not in SEEDANCE_25 or output_format not in ('mp4', 'mov')):
            raise ValueError('当前视频模型不支持指定的输出格式')
        if stage == 'final':
            resolution = snapshot['parameters']['resolution']
            if resolution not in ('1080p', '4k') or not snapshot.get('sampleReferenceId'):
                raise ValueError('样片引用或成片清晰度无效')
            return {'model': gateway_alias, 'content': [
                {'type': 'draft_task', 'draft_task': {'id': snapshot['sampleReferenceId']}}
            ], 'resolution': resolution, **({'output_format': output_format} if output_format else {})}
        supplied = dict(snapshot['parameters'])
        if gateway_alias in SEEDANCE_25:
            supplied.pop('bitrate_mode', None)
        parameters = ModelCapabilityService.parameters(capabilities, supplied)
        if gateway_alias in SEEDANCE_25:
            # 已发布的旧能力版本仍可能补回默认码率。
            parameters.pop('bitrate_mode', None)
        # 平台能力中的audio开关对应网关generate_audio，禁止两个名称产生歧义。
        if 'audio' in parameters:
            if 'generate_audio' in parameters:
                raise ValueError('音频参数存在重复映射')
            parameters['generate_audio'] = parameters.pop('audio')
        task_type = parameters.pop('omni_reference_task_type', None)
        direction = parameters.pop('extend_direction', None)
        if (task_type or direction) and not native and gateway_alias != 'mm-eva-sd-2.5':
            raise ValueError('当前模型不支持该创作方式')
        if direction and task_type != 'extend':
            raise ValueError('仅延长视频可以指定续接方向')
        if set(parameters) - VIDEO_PARAMETERS or parameters.get('service_tier', 'default') != 'default':
            raise ValueError('固定参数包含尚未开放的VideoPlus字段')
        compiled = snapshot['compiled']
        if compiled.get('compilerVersion') != 1:
            raise ValueError('不支持的固定输入编译版本')
        ModelCapabilityService.references(capabilities, compiled)
        urls = media_urls or {}
        media, guidance = seedance_frame_input(
            gateway_alias, compiled['media'], capabilities.reference_rules, task_type
        )
        if any(item['mediaType'] == 'audio' for item in media) and (not native or (gateway_alias not in SEEDANCE_25 and gateway_alias != 'mm-h3')):
            raise ValueError('此线路未开放参考音频')
        check_audio_inputs(media, task_type)
        check_image_roles(gateway_alias, media, capabilities.reference_rules)
        standard_25 = (native and gateway_alias in SEEDANCE_25) or gateway_alias == 'mm-eva-sd-2.5'
        seedance_frames = standard_25 and any(item['mediaRole'] == 'first_frame' for item in media)
        if seedance_frames:
            parameters['ratio'] = 'adaptive'
        if standard_25:
            if compiled.get('videoAdaptation') == 1:
                video_lengths(media, task_type)
            else:
                check_video_inputs(media, task_type)
            if task_type in ('edit', 'extend'):
                parameters['ratio'] = 'adaptive'
                if task_type == 'edit':
                    parameters['duration'] = -1
                parameters['omni_reference_task_type'] = task_type
            elif not native and any(item['mediaRole'].startswith('reference_') for item in media):
                parameters['omni_reference_task_type'] = 'reference'
        if gateway_alias == 'mm-h3':
            check_h3_inputs(media)
            if any(item['mediaRole'] in ('first_frame', 'last_frame') for item in media):
                parameters['ratio'] = 'adaptive'
            if not media and parameters.get('ratio') == 'adaptive':
                raise ValueError('H3 文生视频必须选择具体比例')
        if set(urls) != set(range(len(media))):
            raise ValueError('引用媒体尚未取得与固定序号对应的供应商可访问地址')
        labels, counters, contents = {}, {}, []
        for ordinal, item in enumerate(media):
            kind, role = item['mediaType'], item['mediaRole']
            if item['ordinal'] != ordinal or role not in MEDIA_ROLES.get(kind, set()):
                raise ValueError('引用顺序或媒体角色不受当前适配器支持')
            url = urls[ordinal].get_secret_value()
            # 仅在已标记的 Seedance 视频输入上允许使用审核通过的素材 ID。
            registered_video = (kind == 'video' and role == 'reference_video' and gateway_alias in SEEDANCE_25
                                and item.get('virtualPortrait') is True)
            if not ((kind == 'image' or registered_video) and re.fullmatch(r'asset://asset-[A-Za-z0-9_-]{1,128}', url)):
                validate_output_source(url)
            counters[kind] = counters.get(kind, 0) + 1
            labels[ordinal] = f'{MEDIA_LABELS[kind]} {counters[kind]}'
            field = f'{kind}_url'
            contents.append({'type': field, field: {'url': url}, 'role': 'reference_image' if role == 'reference_person' else role})
        paragraphs = []
        for paragraph in compiled['promptParagraphs']:
            segments = []
            for node in paragraph:
                if node['type'] == 'text':
                    segments.append(node['text'])
                elif node['type'] == 'reference':
                    segments.append('、'.join(labels[ordinal] for ordinal in node['ordinals']))
                else:
                    raise ValueError('不支持的提示词节点')
            paragraphs.append(''.join(segments))
        prompt = '\n'.join(paragraphs)
        if guidance:
            prompt = guidance + ('\n' + prompt if prompt.strip() else '')
        if task_type == 'edit':
            prompt = '编辑视频 1。' + prompt
        elif task_type == 'extend':
            prompt = ('向前延长视频 1。' if direction == 'before' else '向后延长视频 1。') + prompt
        if gateway_alias == 'mm-h3' and (not prompt.strip() or len(prompt) > 7000):
            raise ValueError('H3 提示词须为 1～7000 个字符')
        if stage == 'sample':
            if parameters.get('resolution') != '480p':
                raise ValueError('样片只能生成 480p')
            parameters['draft'] = True
        if not seedance_frames or prompt.strip():
            contents.insert(0, {'type': 'text', 'text': prompt})
        if native:
            return {'model': gateway_alias, 'content': contents, **parameters}
        content = contents if media else prompt
        return {'model': gateway_alias, 'messages': [{'role': 'user', 'content': content}], **parameters}
