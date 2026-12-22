"""NAS 可见素材的查询参数和返回结构。"""

from typing import Literal

from pydantic import Field, field_validator, model_validator
from typing_extensions import Self

from module_higgsfield.entity.vo.project_workspace_vo import BigId, WorkspaceInput

MAX_ALIAS_LENGTH = 100


class NasPathQuery(WorkspaceInput):
    asset_id: BigId | None = Field(None, description='素材数字 ID，查询素材当前版本')
    element_id: BigId | None = Field(None, description='元素数字 ID，查询当前修订关联的全部素材')
    element_alias: str | None = Field(
        None, max_length=MAX_ALIAS_LENGTH + 1, description='制作端元素别名，可带 @，须同时填 projectId'
    )
    project_id: BigId | None = Field(None, description='仅按元素别名查询时必填，防止跨项目重名')

    @field_validator('element_alias')
    @classmethod
    def normalize_alias(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().removeprefix('@').strip()
        if not value or len(value) > MAX_ALIAS_LENGTH:
            raise ValueError('请填写有效的元素别名')
        return value

    @model_validator(mode='after')
    def check_target(self) -> Self:
        if sum(v is not None for v in (self.asset_id, self.element_id, self.element_alias)) != 1:
            raise ValueError('请只填一种编号：assetId、elementId 或 elementAlias')
        if bool(self.element_alias) != bool(self.project_id):
            raise ValueError('elementAlias 与 projectId 需要一起填写，按数字 ID 查询时请留空这两项')
        return self


class NasPathItem(WorkspaceInput):
    asset_id: str
    asset_name: str
    asset_version_id: str
    is_primary: bool | None = Field(description='是否为元素主素材，单查素材时为空')
    nas_path: str | None = Field(default=None, description='已验证的 Windows 共享文件完整路径，含文件名')
    directory_path: str | None = Field(default=None, description='可在 Windows 资源管理器打开的父目录')
    download_url: str | None = Field(default=None, description='相对于 API 入口的固定版本下载地址，需鉴权')
    status: Literal['ready', 'historical', 'unavailable', 'unmapped']
    message: str


class NasPathResult(WorkspaceInput):
    project_id: str
    element_id: str | None = None
    items: list[NasPathItem]
    message: str
