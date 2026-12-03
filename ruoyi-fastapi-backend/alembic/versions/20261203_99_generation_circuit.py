"""增加生成通道熔断与试发状态。"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, TIMESTAMP

revision = '20261203_99'
down_revision = '20261203_98'
branch_labels = None
depends_on = None


def upgrade():
    ts = TIMESTAMP(timezone=True)
    op.create_table('hf_generation_circuit',
        sa.Column('circuit_id', sa.BigInteger, primary_key=True, autoincrement=True, comment='通道状态编号'),
        sa.Column('connection_version_id', sa.BigInteger, nullable=False, comment='固定连接版本'),
        sa.Column('account_id', sa.BigInteger, nullable=False, comment='供应商账号'),
        sa.Column('kind', sa.String(16), nullable=False, comment='生成类型'),
        sa.Column('failures', ARRAY(ts), nullable=False, server_default=sa.text("'{}'"), comment='近期故障时间'),
        sa.Column('resume_time', ts, comment='允许尝试恢复的时间，空表示正常'),
        sa.Column('probe_job_id', sa.BigInteger, comment='当前试发的原任务'),
        sa.Column('successes', sa.Integer, nullable=False, server_default='0', comment='连续试发成功次数'),
        sa.Column('recovered_time', ts, comment='最近一次恢复时间'),
        sa.Column('create_by', sa.String(64), nullable=False, server_default='', comment='创建者'),
        sa.Column('update_by', sa.String(64), nullable=False, server_default='', comment='更新者'),
        sa.Column('create_time', ts, nullable=False, server_default=sa.func.now(), comment='创建时间'),
        sa.Column('update_time', ts, nullable=False, server_default=sa.func.now(), comment='更新时间'),
        sa.UniqueConstraint('connection_version_id','account_id','kind',name='uq_hf_generation_circuit'),
        comment='生成通道暂缓与恢复状态')


def downgrade():
    op.drop_table('hf_generation_circuit')
