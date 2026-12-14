"""已核实图片端点的单张测试探针，不推断余额或独立鉴权接口。"""
import io
from module_higgsfield.service.gateway_image_test import probe_path, IMAGE_PATH
from dataclasses import dataclass
from exceptions.exception import ServiceWarning
from module_higgsfield.entity.vo.model_capability_vo import ModelCapabilities
from module_higgsfield.entity.vo.credential_test_result_vo import CredentialTestResult
from module_higgsfield.service.image_request_service import ImageRequestService
from module_higgsfield.service.image_response_service import ImageResponseService


class UnsupportedCredentialProbe(ValueError):
    """当前已核实探针无法满足该模型输入要求。"""


@dataclass(repr=False)
class CredentialImageProbeResult:
    diagnostic: CredentialTestResult
    image_fact: object | None = None


class CredentialTestImageProbeService:
    @staticmethod
    def compile(binding, options=None):
        native = probe_path(binding.config) == IMAGE_PATH
        if native and binding.model_kind != 'video':
            if binding.model_kind != 'image' or getattr(binding.model_version, 'gateway_alias', None) != 'mm-imagen2':
                raise UnsupportedCredentialProbe('该模型尚未接通新网关测试接口')
            if options:
                from module_higgsfield.entity.vo.credential_test_vo import ImageTestOptions
                import base64
                from PIL import Image, ImageDraw
                choice = ImageTestOptions.model_validate(options)
                editing = choice.operation == 'edit'
                prompt = '将参考图里的蓝色方块改为红色，保留白色背景和构图。' if editing else '白色摄影棚中的蓝色立方体，侧面柔光。'
                if choice.background == 'transparent':
                    prompt = '将蓝色方块改为红色，保留构图，去掉白底，背景透明。' if editing else '蓝色立方体，侧面柔光，背景透明。'
                prompt = choice.prompt.strip() or prompt
                params = choice.parameters()
                media, urls = [], {}
                if editing:
                    from pydantic import SecretStr
                    image = Image.new('RGB', (256, 256), 'white')
                    ImageDraw.Draw(image).rectangle((64, 64, 191, 191), fill='blue')
                    buffer = io.BytesIO()
                    image.save(buffer, format='PNG')
                    urls[0] = SecretStr('data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode())
                    media.append({'ordinal': 0, 'mediaType': 'image', 'mediaRole': 'reference_image'})
                capabilities = ModelCapabilities.model_validate(binding.model_version.capabilities)
                return ImageRequestService.compile('mm-imagen2', capabilities, {'parameters': params, 'compiled': {
                    'compilerVersion': 1, 'media': media, 'promptParagraphs': [[{'type': 'text', 'text': prompt}]]}},
                    urls, native=True)
            return {'model': 'mm-imagen2', 'prompt': '在白色背景上画一个蓝色圆形。', 'n': 1}
        if options:
            raise UnsupportedCredentialProbe('此连接不支持新网关图片测试')
        if binding.model_kind == 'video' and binding.model_version is not None and binding.config.adapter_version == 'videoplus-v1':
            if not binding.model_version.gateway_alias.startswith(('mm-eva-sd-', 'mm-nova-sd-')) and binding.model_version.gateway_alias != 'mm-h3':
                raise UnsupportedCredentialProbe('此视频模型没有已核实探针')
            from module_higgsfield.service.videoplus_request_service import VideoPlusRequestService
            capabilities = ModelCapabilities.model_validate(binding.model_version.capabilities)
            return VideoPlusRequestService.video(binding.model_version.gateway_alias, capabilities, {
                'parameters': {'duration': 4 if binding.model_version.gateway_alias == 'mm-h3' else 5, 'resolution': '2K' if binding.model_version.gateway_alias == 'mm-h3' else '720p', 'ratio': '16:9'},
                'compiled': {'compilerVersion': 1, 'media': [], 'promptParagraphs': [[{
                    'type': 'text', 'text': '海浪缓缓拍打沙滩，固定镜头，自然日光。'}]]}}, native=native)
        if (binding.model_kind != 'image' or binding.model_version is None
                or binding.config.adapter_version != 'videoplus-v1'):
            raise UnsupportedCredentialProbe('尚无该类型的已核实测试探针')
        try:
            capabilities = ModelCapabilities.model_validate(binding.model_version.capabilities)
            supplied = {'n': 1} if 'n' in capabilities.parameters_schema.properties else {}
            payload = ImageRequestService.compile(binding.model_version.gateway_alias, capabilities,
                {'parameters': supplied, 'compiled': {'compilerVersion': 1, 'media': [],
                 'promptParagraphs': [[{'type': 'text', 'text': 'Generate a plain blue circle on a white background.'}]]}})
            if payload.get('n', 1) != 1:
                raise ValueError('测试仅允许生成一张图片')
            return payload
        except (ValueError, ServiceWarning):
            raise UnsupportedCredentialProbe('模型能力配置不满足单张无参考图片测试') from None

    @staticmethod
    def parse(response, *, max_bytes, verify_media, native=False):
        """实际媒体验证与正常归档共用，返回用量事实供后续消费登记。"""
        if response.transport != 'response':
            return CredentialImageProbeResult(CredentialTestResult(transport=response.transport,
                authentication='unknown', acceptance='unknown', issue='TRANSPORT_UNKNOWN'))
        status = response.http_status
        if status in {401, 403}:
            return CredentialImageProbeResult(CredentialTestResult(transport='response', httpStatus=status,
                authentication='failed', acceptance='rejected', issue='AUTH_REJECTED'))
        diagnostic = dict(transport='response', httpStatus=status, authentication='unknown',
                          acceptance='unknown', issue='RESPONSE_INVALID')
        fact = None
        try:
            if native:
                from module_higgsfield.entity.vo.image_provider_fact_vo import ImageProviderFact
                body = response.body
                if status != 200 or not isinstance(body, dict) or not isinstance(body.get('data'), list) or len(body['data']) != 1:
                    raise ValueError('文生图测试需要单张图片响应')
                images = body['data']
                if body.get('_platformDownloadedImage'):
                    images = [{'b64_json': body['_platformDownloadedImage']}]
                fact = ImageProviderFact()
                ImageResponseService._metadata(body, fact)
                ImageResponseService._images({'images': images}, max_bytes, fact)
            else:
                fact = ImageResponseService.parse(status, response.body, max_bytes=max_bytes, expected_count=1)
            invalid = {'OUTPUT_COUNT_MISMATCH', 'DECLARED_FORMAT_INVALID', 'DECLARED_SIZE_INVALID'}
            if len(fact.images) != 1 or fact.rejected_ordinals or invalid.intersection(fact.issues):
                raise ValueError('测试输出数量或内容无效')
            data = fact.images[0].data.get_secret_value()
            if not (data.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff'))
                    or (data[:4] == b'RIFF' and data[8:12] == b'WEBP')):
                raise ValueError('测试结果不是支持的图片格式')
            metadata = verify_media(io.BytesIO(data))
            if not metadata['mime_type'].startswith('image/'):
                raise ValueError('测试结果不是图片')
            if fact.declared_format and metadata['mime_type'] != 'image/' + fact.declared_format:
                raise ValueError('测试图片格式与声明不一致')
            if (fact.declared_size and fact.declared_size != 'auto'
                    and fact.declared_size != f'{metadata["width"]}x{metadata["height"]}'):
                raise ValueError('测试图片尺寸与声明不一致')
            diagnostic.update(authentication='passed', acceptance='accepted', issue='NONE',
                              modelVerified=True, outputCount=1)
        except (ValueError, ServiceWarning):
            pass
        return CredentialImageProbeResult(CredentialTestResult(**diagnostic), fact)
