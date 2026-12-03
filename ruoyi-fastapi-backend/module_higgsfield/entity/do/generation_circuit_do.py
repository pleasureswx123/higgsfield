"""供应商生成通道熔断状态，各工作器共享。"""
from sqlalchemy import BigInteger, Column, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, TIMESTAMP

from module_higgsfield.entity.do.asset_do import ContentRecord


class HfGenerationCircuit(ContentRecord):
    __tablename__ = 'hf_generation_circuit'
    __table_args__ = (UniqueConstraint('connection_version_id', 'account_id', 'kind', name='uq_hf_generation_circuit'),
                      {'comment': '生成通道暂缓与恢复状态', 'info': {'migration_managed': True}})
    circuit_id = Column(BigInteger, primary_key=True, autoincrement=True, comment='通道状态编号')
    connection_version_id = Column(BigInteger, nullable=False, comment='固定连接版本')
    account_id = Column(BigInteger, nullable=False, comment='供应商账号')
    kind = Column(String(16), nullable=False, comment='生成类型')
    failures = Column(ARRAY(TIMESTAMP(timezone=True)), nullable=False, server_default=text("'{}'"), comment='近期故障时间')
    resume_time = Column(TIMESTAMP(timezone=True), comment='允许尝试恢复的时间，空表示正常')
    probe_job_id = Column(BigInteger, comment='当前试发的原任务')
    successes = Column(Integer, nullable=False, server_default='0', comment='连续试发成功次数')
    recovered_time = Column(TIMESTAMP(timezone=True), comment='最近一次恢复时间')
