"""只开放已实现的恢复动作，管理原因不可为空。"""
import re
from decimal import Decimal
from typing import Literal
from pydantic import Field, field_validator, model_validator
from module_higgsfield.entity.vo.project_workspace_vo import WorkspaceInput, BigId


class SupplierReview(WorkspaceInput):
    acceptance: Literal['unknown', 'accepted', 'rejected']
    outcome: Literal['unknown', 'failed', 'generated', 'recovered', 'lost']
    charge: Literal['unknown', 'free', 'charged', 'refunding', 'refunded']
    supplier_request_id: str | None = Field(default=None, max_length=128, pattern=r'^[a-zA-Z0-9_.:-]+$')
    currency: Literal['USD', 'CNY'] = 'USD'
    amount: str | None = Field(default=None, pattern=r'^(0|[1-9]\d{0,11})(\.\d{1,10})?$')
    refund: str | None = Field(default=None, pattern=r'^(0|[1-9]\d{0,11})(\.\d{1,10})?$')

    @model_validator(mode='after')
    def consistency(self):
        if self.acceptance != 'accepted' and self.outcome != 'unknown':
            raise ValueError('确认已受理后才能登记生成结果')
        if self.charge in ('unknown', 'free'):
            if self.amount is not None or self.refund is not None:
                raise ValueError('待核实或未扣费时无需填写金额')
        elif not self.amount or Decimal(self.amount) <= 0:
            raise ValueError('请填写大于零的实际扣费金额')
        if self.charge == 'refunded':
            if not self.refund or not 0 < Decimal(self.refund) <= Decimal(self.amount):
                raise ValueError('退款须大于零且不能超过扣费金额')
        elif self.refund is not None:
            raise ValueError('仅已退款可填写实际退款金额')
        return self


class IncidentAction(WorkspaceInput):
    review: SupplierReview | None = None
    revision: BigId
    action: Literal['retry_archive', 'requery', 'close_tracking', 'confirm_not_accepted', 'supplier_review']
    reason: str = Field(min_length=1, max_length=4000)
    evidence_ref: str | None = Field(default=None, min_length=1, max_length=255, pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$')
    acknowledge_supplier_stopped: Literal[True] | None = None

    @model_validator(mode='after')
    def required_evidence(self):
        if (self.action == 'supplier_review') != (self.review is not None):
            raise ValueError('核查内容与操作不匹配')
        if self.review:
            if not self.evidence_ref:
                raise ValueError('请填写工单号或凭证编号')
            for text in (self.reason, self.evidence_ref, self.review.supplier_request_id or ''):
                if re.search(r'(?i)https?://|data:|bearer\s|authorization|api[_-]?key|sk-[\w-]{10,}', text):
                    raise ValueError('请移除密钥、链接等敏感内容')
        if self.action in {'close_tracking', 'confirm_not_accepted'} and not self.evidence_ref:
            raise ValueError('此治理操作必须填写证据引用')
        if self.action == 'close_tracking' and self.acknowledge_supplier_stopped is not True:
            raise ValueError('释放名额前必须确认已核实供应商任务停止或未运行')
        return self

    @field_validator('reason')
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('治理原因不能为空')
        return value.strip()
