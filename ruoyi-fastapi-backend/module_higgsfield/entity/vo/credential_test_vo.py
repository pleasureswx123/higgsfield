"""测试请求必须明确确认潜在费用，不接受隐式布尔转换。"""
from pydantic import Field, StrictBool, field_validator
from module_higgsfield.entity.vo.project_workspace_vo import WorkspaceInput, BigId


from typing import Literal


class ImageTestOptions(WorkspaceInput):
    operation: Literal['generate', 'edit'] = 'generate'
    ratio: Literal['Auto', 'Custom', '1:1', '3:2', '2:3', '16:9', '9:16', '4:3', '3:4', '21:9'] = '1:1'
    resolution: Literal['1K', '2K', '4K'] = '2K'
    quality: Literal['auto', 'low', 'medium', 'high'] = 'medium'
    format: Literal['png', 'jpeg', 'webp'] = 'png'

    custom_size: str | None = Field(default=None, max_length=12)
    prompt: str = Field(default='', max_length=32000)
    background: Literal['auto', 'opaque', 'transparent'] | None = None
    compression: int | None = Field(default=None, ge=0, le=100, strict=True)
    moderation: Literal['auto', 'low'] | None = None

    def parameters(self):
        extra = {}
        if self.ratio == 'Custom':
            extra['custom_size'] = self.custom_size or ''
        if self.background:
            extra['background'] = self.background
        if self.moderation:
            extra['moderation'] = self.moderation
        if self.format in {'webp', 'jpeg'} and self.compression is not None:
            extra['output_compression'] = self.compression
        return dict(aspect_ratio=self.ratio, resolution=self.resolution, quality=self.quality,
                    output_format=self.format, n=1, **extra)


class CredentialTestCreate(WorkspaceInput):
    model_version_id: BigId | None = None
    cost_center_id: BigId
    image_test: ImageTestOptions | None = None
    acknowledge_potential_charge: StrictBool

    @field_validator('acknowledge_potential_charge')
    @classmethod
    def acknowledged(cls, value):
        if not value:
            raise ValueError('必须确认测试可能产生费用')
        return value


class CredentialTestPage(WorkspaceInput):
    page_num: int = Field(default=1, ge=1, le=1000000)
    page_size: int = Field(default=20, ge=1, le=100)
