"""正式生成输入不接受客户端指定凭据、计价规格或金额。"""

from typing import Literal, Self

from pydantic import Field, JsonValue, model_serializer, model_validator

from module_higgsfield.entity.vo.project_workspace_vo import BigId
from module_higgsfield.entity.vo.reference_vo import PromptBody, Reference, ReferenceInput


class VideoReferenceCheck(ReferenceInput):
    task_type: Literal['edit', 'extend'] | None = None
    extend_direction: Literal['before', 'after'] | None = None
    project_id: BigId
    model_version_id: BigId
    prompt: PromptBody = Field(default_factory=PromptBody)
    references: list[Reference] = Field(max_length=200)


class GenerationInput(ReferenceInput):
    project_id: BigId
    kind: Literal['image', 'video']
    model_version_id: BigId
    parameters: dict[str, JsonValue]
    references: list[Reference] = Field(max_length=200)
    folder_id: BigId | None = None
    draft_id: BigId | None = None
    draft_revision: BigId | None = None
    video_stage: Literal['sample', 'final'] | None = None
    source_job_id: BigId | None = None
    target_element_id: BigId | None = None
    confirmed_unknown_job_id: BigId | None = None
    estimate_token: str | None = Field(default=None, min_length=1, max_length=4096)

    @model_validator(mode='after')
    def paired_draft(self) -> Self:
        if self.video_stage and self.kind != 'video':
            raise ValueError('样片模式仅适用于视频')
        if self.video_stage == 'sample' and self.parameters.get('resolution') != '480p':
            raise ValueError('样片只能生成 480p')
        if self.video_stage == 'final' and (
            not self.source_job_id or self.references or self.prompt.content or self.draft_id
            or set(self.parameters) - {'resolution', 'output_format'}
            or self.parameters.get('resolution') not in ('1080p', '4k')
            or self.parameters.get('output_format', 'mp4') not in ('mp4', 'mov')
        ):
            raise ValueError('请选择 1080p 或 4K 和 MP4 或 MOV 格式，其他输入沿用样片设置')
        if self.target_element_id is not None and self.kind != 'image':
            raise ValueError('目标元素仅支持图片生成')
        if (self.draft_id is None) != (self.draft_revision is None):
            raise ValueError('草稿ID与修订必须同时提供')
        return self

    @model_serializer(mode='wrap')
    def serialize_request(self, handler):
        # 新增可选上下文不能改变未使用此能力的历史幂等/估价签名。
        data = handler(self)
        if self.confirmed_unknown_job_id is None:
            data.pop('confirmedUnknownJobId', None)
            data.pop('confirmed_unknown_job_id', None)
        if self.video_stage is None:
            data.pop('videoStage', None)
            data.pop('video_stage', None)
        if self.target_element_id is None:
            data.pop('targetElementId', None)
            data.pop('target_element_id', None)
        return data
