"""任务列表筛选，时间范围采用包含起点、不包含终点。"""

from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from module_higgsfield.entity.vo.project_workspace_vo import BigId, WorkspaceInput


class GenerationQuery(WorkspaceInput):
    creator_id: BigId | None = None
    project_id: BigId | None = None
    folder_id: BigId | None = None
    root_folder: bool = False
    scope: Literal['project', 'mine'] = 'project'
    kind: Literal['image', 'video', 'chat'] | None = None
    category: Literal['active', 'attention', 'done'] | None = None
    state: (
        Literal['accepted', 'preparing', 'submitting', 'submission_unknown', 'running', 'finished', 'blocked'] | None
    ) = None
    from_time: AwareDatetime | None = Field(default=None, alias='from')
    to_time: AwareDatetime | None = Field(default=None, alias='to')
    page_num: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @model_validator(mode='after')
    def valid_scope(self):
        if self.scope == 'project' and self.project_id is None:
            raise ValueError('项目范围必须提供项目编号')
        if self.from_time and self.to_time and self.from_time >= self.to_time:
            raise ValueError('结束时间必须晚于开始时间')
        return self


class GenerationActivityQuery(WorkspaceInput):
    """工作区合并状态读取；每批最多跟踪一百个任务，编号仍需逐项授权过滤。"""

    project_id: BigId
    page_num: int = Field(default=1, ge=1)
    tracked_ids: str = Field(default='', max_length=2000, pattern=r'^([1-9][0-9]{0,18}(,[1-9][0-9]{0,18}){0,99})?$')

    @model_validator(mode='after')
    def valid_ids(self):
        if any(int(value) > 9223372036854775807 for value in self.tracked_ids.split(',') if value):
            raise ValueError('任务编号超出范围')
        return self
