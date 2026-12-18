"""解析素材注册与查询结果；人物生成引用始终保留素材 ID。"""

import re

from module_higgsfield.service.submission_rejection_service import SubmissionRejectionService


class VideoPlusAssetResponseService:
    @staticmethod
    def failed_query(call):
        """只解释本次查询请求与回执素材身份一致的明确拒绝。"""
        if not call or call.http_status != 200 or (call.response_metadata or {}).get('assetStatus') != 'Failed':
            return
        exchange = SubmissionRejectionService.latest(call)
        body = exchange.get('response')
        request = (exchange.get('request') or {}).get('body')
        if (not exchange.get('finishedAt') or exchange.get('httpStatus') != 200
                or not isinstance(body, dict) or body.get('Status') != 'Failed'
                or not isinstance(request, dict) or not request.get('Id') or request['Id'] != body.get('Id')):
            return
        return body

    @staticmethod
    def rejection_code(body):
        """兼容两种错误码层级，只对外提供可识别的固定说明。"""
        error = body.get('Error')
        error = error if isinstance(error, dict) else {}
        nested = error.get('Message')
        return (nested.get('Code') if isinstance(nested, dict) else None) or error.get('Code')

    @classmethod
    def rejection_reason(cls, body):
        code = cls.rejection_code(body)
        for kind, label in (('Video', '视频'), ('Image', '图片'), ('Audio', '音频')):
            if code == f'Input{kind}SensitiveContentDetected.PolicyViolation':
                return f'输入{label}可能涉及版权限制。'
            if code == f'Input{kind}SensitiveContentDetected.PrivacyInformation':
                return f'输入{label}可能涉及个人隐私。'
        return None

    @staticmethod
    def _success(http_status: int, body: object) -> dict:
        if not 200 <= http_status < 300 or not isinstance(body, dict):
            raise ValueError('素材接口响应无效')
        base = body.get('base_resp')
        if not isinstance(base, dict) or type(base.get('status_code')) is not int or base['status_code'] != 0:
            raise ValueError('素材接口未返回业务成功')
        return body

    @classmethod
    def registration(cls, http_status: int, body: object) -> str:
        identity = cls._success(http_status, body).get('Id')
        if not isinstance(identity, str) or not re.fullmatch(r'asset-[A-Za-z0-9_-]{1,128}', identity):
            raise ValueError('素材注册未返回有效 Id')
        return identity

    @classmethod
    def status(cls, http_status: int, body: object, *, expected_id: str, expected_type: str = 'Image') -> str:
        identity = cls.registration(http_status, body)
        if identity != expected_id or body.get('AssetType') != expected_type:
            raise ValueError('查询返回的素材身份或类型不一致')
        state = body.get('Status')
        # 不根据年龄、裸404或自由文本猜测失效。兼容明确且绑定当前身份的失效状态；
        # 文档尚未给出失效错误码，因此其他响应继续保守报错。
        if state not in {'Active', 'Processing', 'Failed', 'Expired', 'Deleted'}:
            raise ValueError('素材状态未知')
        return state

    @classmethod
    def reference(cls, http_status: int, body: object, *, expected_id: str, expected_type: str = 'Image') -> str:
        if cls.status(http_status, body, expected_id=expected_id, expected_type=expected_type) != 'Active':
            raise ValueError('人物素材尚未可用，不能提交生成')
        # 查询结果 URL 是下载地址，不能替换人物生成所需的 asset:// 引用。
        return 'asset://' + expected_id
