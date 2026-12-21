"""仅按已核实的拒绝回执归类，面向用户只返回固定文案。"""

import re

from module_higgsfield.service.video_reference_padding import SEEDANCE_25


class SubmissionRejectionService:
    REASONS = {
        'IMAGE_CONTENT_SAFETY_REJECTED': (
            '生成失败 · 内容安全审核未通过',
            '供应商判定生成的图片可能不符合内容政策，已拒绝本次请求。请检查提示词和参考图，调整后再提交。',
        ),
        'INPUT_TEXT_PROMPT_REQUIRED': ('缺少文本提示词', '供应商未收到文本提示词。请补充提示词，若已填写，请联系管理员核对模型参数。'),
        'INPUT_IMAGE_PRIVACY_REJECTED': ('输入图片未通过隐私审核', '请检查图片是否涉及真人隐私，更换符合要求的图片后再提交。'),
        'INPUT_VIDEO_PRIVACY_REJECTED': ('输入视频未通过隐私审核', '请检查视频是否涉及真人隐私，更换符合要求的视频后再提交。'),
        'INPUT_REAL_PERSON_REJECTED': ('人物素材未通过审核', '供应商认为输入图片可能包含真人。请核对模型的人物素材要求，或更换符合要求的图片。'),
        'INPUT_IMAGE_ASPECT_RATIO': ('图片宽高比不符合要求', '请将图片宽高比调整到 0.39 至 2.50 之间。新提交的普通参考图、首帧和尾帧会自动补边。'),
        'SUBMISSION_AUTH_REJECTED': ('供应商授权失败', '请联系管理员核查模型的访问权限和接入配置。'),
        'SUBMISSION_RATE_REJECTED': ('请求频率或额度受限', '请稍后再试。若仍受限，请联系管理员检查供应商额度。'),
        'SUBMISSION_REJECTED': ('供应商拒绝提交', '请检查提示词、参考素材和模型参数。若仍失败，请联系管理员核查。'),
    }

    @staticmethod
    def _media_labels(exchange, kind, message):
        """按原请求的内容下标定位，再按同类素材编号。文本和音频不占图片序号。"""
        request = exchange.get('request')
        body = request.get('body') if isinstance(request, dict) else None
        if not isinstance(body, dict):
            return []
        content = body.get('content')
        if content is None:
            messages = body.get('messages')
            if not isinstance(messages, list) or len(messages) != 1 or not isinstance(messages[0], dict):
                return []
            content = messages[0].get('content')
        if not isinstance(content, list) or not all(isinstance(item, dict) for item in content):
            return []
        match = re.match(
            rf"^(?:litellm\.BadRequestError: )?The request failed because the input {kind} "
            r"((?:'content\[\d{1,5}\]' )+)may contain real person\b", message,
        )
        if not match:
            return []
        indices = {int(value) for value in re.findall(r'\[(\d+)\]', match[1])}
        positions = {}
        for index, item in enumerate(content):
            if item.get('type') != f'{kind}_url':
                continue
            number = len(positions) + 1
            label = f'第 {number} 张参考图' if kind == 'image' else f'第 {number} 段参考视频'
            if kind == 'image' and item.get('role') in ('first_frame', 'last_frame'):
                label = '首帧图片' if item['role'] == 'first_frame' else '尾帧图片'
            positions[index] = label
        if not indices <= positions.keys():
            return []
        # 请求中可能省略文本，也可能混排图片、音视频。按非文本顺序对应编译快照。
        media = [i for i, item in enumerate(content) if item.get('type') != 'text']
        return [(positions[i], media.index(i)) for i in sorted(indices)]

    @staticmethod
    def _portrait_advice(exchange, compiled, matches, kind):
        """仅为支持注册的线路提供标记入口，按本次提交的固定版本区分元素和独立素材。"""
        body = exchange['request']['body']
        if body.get('model') not in SEEDANCE_25 or not isinstance(compiled, dict):
            return ''
        media, sources = compiled.get('media'), compiled.get('sources')
        if not isinstance(media, list) or not isinstance(sources, list):
            return ''
        groups = {'element': [], 'asset': [], 'marked': []}
        for label, ordinal in matches:
            if ordinal >= len(media) or not isinstance(media[ordinal], dict):
                return ''
            item = media[ordinal]
            if item.get('ordinal') != ordinal or item.get('mediaType') != kind:
                return ''
            if item.get('mediaRole') == 'reference_person' or item.get('virtualPortrait') is True:
                groups['marked'].append(label)
                continue
            origins = {bool(source.get('elementRevisionId')) for source in sources
                       if isinstance(source, dict) and source.get('compiledOrdinal') == ordinal}
            if len(origins) != 1:
                return ''
            groups['element' if True in origins else 'asset'].append(label)
        steps = []
        if kind == 'video':
            if groups['asset']:
                steps.append('若' + '、'.join(groups['asset']) + '中仅包含虚构人物，请在「全部素材」打开对应视频菜单，选择「标记为虚拟人物」，再重新引用该视频。')
            if groups['element']:
                steps.append('若' + '、'.join(groups['element']) + '中的人物确为虚构角色，请在「项目元素库」为该角色开启「虚拟人物」，保存后重新引用新版元素。')
            if steps:
                steps.append('Seedance 2.5 会注册或复用视频素材，并使用素材 ID 生成。真人实拍视频请走真人授权流程或更换素材，不能标记为虚拟人物。')
            if groups['marked']:
                steps.append('、'.join(groups['marked']) + '已标记为虚拟人物，请更换合规视频或联系管理员核查注册记录。')
            return ''.join(steps)
        if groups['element']:
            steps.append('若' + '、'.join(groups['element']) + '中的人物确为虚构角色，请在「项目元素库」编辑对应角色，在「人物性质」中开启「虚拟人物」，保存后在创作栏重新引用新版元素。')
        if groups['asset']:
            steps.append('若' + '、'.join(groups['asset']) + '中的人物确为虚构角色，请在「全部素材」打开对应图片的菜单，选择「标记为虚拟人物」，再重新引用该图。')
        if steps:
            steps.append('Seedance 2.5 会注册或复用人物素材，注册通过后使用素材 ID 生成。真实人物照片请直接更换，不要标记为虚拟人物。')
        if groups['marked']:
            steps.append('、'.join(groups['marked']) + '提交时已标记为虚拟人物，无需重复标记。请更换符合要求的图片，或联系管理员核查注册记录。')
        return ''.join(steps)

    @classmethod
    def describe(cls, code, call, compiled=None):
        title, message = cls.REASONS[code]
        if code not in ('INPUT_REAL_PERSON_REJECTED', 'INPUT_IMAGE_PRIVACY_REJECTED', 'INPUT_VIDEO_PRIVACY_REJECTED'):
            return title, message
        exchange = cls.latest(call)
        response = exchange.get('response')
        error = response.get('error') if isinstance(response, dict) else None
        raw = error.get('message') if isinstance(error, dict) else None
        kind = 'video' if code == 'INPUT_VIDEO_PRIVACY_REJECTED' else 'image'
        matches = []
        if (isinstance(raw, str) and exchange.get('finishedAt') and exchange.get('transport') == 'response'
                and exchange.get('httpStatus') == call.http_status == 400
                and cls.classify(400, response, native=True) == code):
            matches = cls._media_labels(exchange, kind, raw)
        if not matches:
            return title, '无法确认具体素材编号。' + message
        labels = [label for label, _ in matches]
        subject = '、'.join(labels)
        action = '请移除或替换上述视频，选择不含可识别真人的片段后再生成。' if kind == 'video' else (
            '请更换对应的首帧或尾帧，使用不含可识别真人的图片后再生成。'
            if any('帧' in label for label in labels) else '请移除或替换上述图片，使用不含可识别真人的图片后再生成。'
        )
        action = cls._portrait_advice(exchange, compiled, matches, kind) or action
        return f'{subject}未通过隐私审核', f'供应商认为上述素材可能包含真人。{action}'

    @staticmethod
    def _privacy_rejection(http_status, body):
        """仅识别已核实的原生视频素材拒绝。有受理标识时继续核查。"""
        if http_status != 400 or body.get('id') != '':
            return None
        base, error = body.get('base_resp'), body.get('error')
        if not isinstance(base, dict) or base.get('status_code') != 1033 or not isinstance(error, dict):
            return None
        if error.get('code') == 'InputImageSensitiveContentDetected.PrivacyInformation':
            return 'INPUT_IMAGE_PRIVACY_REJECTED'
        if error.get('code') == 'InputVideoSensitiveContentDetected.PrivacyInformation':
            return 'INPUT_VIDEO_PRIVACY_REJECTED'
        return None

    @staticmethod
    def classify(http_status, body, *, native=False, image=False):
        if not isinstance(body, dict) or any(
            key in body for key in ('task', 'task_id', 'taskId', 'choices', 'data', 'output', 'result', 'status')
        ):
            return None
        privacy = SubmissionRejectionService._privacy_rejection(http_status, body) if native else None
        if privacy:
            return privacy
        # 只识别已验证的输入拒绝，带有受理标识的响应仍需核查。
        error = body.get('error')
        if (http_status == 400 and isinstance(error, dict)
                and error.get('code') in ('400', 400)
                and isinstance(error.get('message'), str)
                and 'id' not in body and 'base_resp' not in body):
            message = error['message']
            if message.startswith('litellm.BadRequestError: A text prompt is required. Please provide text content.'):
                return 'INPUT_TEXT_PROMPT_REQUIRED'
            if (message.startswith('litellm.BadRequestError: The request failed because the input image ')
                    and 'may contain real person' in message):
                return 'INPUT_REAL_PERSON_REJECTED'
            if re.match(
                r'^litellm\.BadRequestError: Error while downloading image, error: expected the aspect ratio '
                r'to be between 0\.39 and 2\.50, but received image with aspect ratio: \d+(?:\.\d+)? instead\b',
                message,
            ):
                return 'INPUT_IMAGE_ASPECT_RATIO'
        if image and http_status in (400, 401, 403, 422, 429) and body.get('id') in (None, ''):
            base = body.get('base_resp')
            if (http_status == 400 and isinstance(base, dict) and base.get('status_code') == 400
                    and body.get('created') == 0 and isinstance(base.get('status_msg'), str)
                    and base['status_msg'].startswith('Your request was rejected by the content safety system.')):
                return 'IMAGE_CONTENT_SAFETY_REJECTED'
            if isinstance(error, dict) and any(error.get(key) for key in ('code', 'message', 'type')):
                return SubmissionRejectionService.fallback(http_status)
            if isinstance(error, str) and error.strip():
                return SubmissionRejectionService.fallback(http_status)
        return None

    @staticmethod
    def fallback(status):
        if status in (401, 403):
            return 'SUBMISSION_AUTH_REJECTED'
        if status == 429:
            return 'SUBMISSION_RATE_REJECTED'
        return 'SUBMISSION_REJECTED'

    @staticmethod
    def latest(call):
        exchanges = (call.request_metadata or {}).get('exchanges') or {}
        if not isinstance(exchanges, dict) or not all(isinstance(row, dict) for row in exchanges.values()):
            return {}
        if len(exchanges) == 1:
            return next(iter(exchanges.values()))
        # 多次交换缺少时间或最后时间相同，无法确定哪一条是最终回执。
        if not exchanges or any(not isinstance(row.get('startedAt'), str) or not row['startedAt'] for row in exchanges.values()):
            return {}
        last = max(row['startedAt'] for row in exchanges.values())
        matches = [row for row in exchanges.values() if row['startedAt'] == last]
        return matches[0] if len(matches) == 1 else {}

    @classmethod
    def from_call(cls, call):
        """只读回放最后一次完整提交，保留历史状态和原始账单。"""
        if getattr(call, 'operation', None) not in ('video_submit', 'image'):
            return None
        if call.acceptance == 'rejected':
            code = getattr(call, 'business_code', None)
            if code in cls.REASONS:
                return code
            return cls.fallback(call.http_status)
        if (call.acceptance != 'unknown'
                or getattr(call, 'response_id', None) or getattr(call, 'upstream_task_id', None)):
            return None
        metadata = getattr(call, 'response_metadata', None) or {}
        if (metadata.get('transport') not in (None, 'response')
                or metadata.get('responseId') or metadata.get('upstreamTaskId')):
            return None
        latest = cls.latest(call)
        if (not latest.get('finishedAt') or latest.get('transport') != 'response'
                or latest.get('httpStatus') != call.http_status):
            return None
        return cls.classify(
            call.http_status, latest.get('response'), image=call.operation == 'image',
            native=call.operation == 'video_submit' and call.request_metadata.get('nativeVideo') is True,
        )
