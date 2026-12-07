"""记录项目参考素材的提前准备调用。"""

import sqlalchemy as sa
from alembic import op

revision = '20261204_104'
down_revision = '20261204_103'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'hf_provider_call',
        sa.Column('preparation_project_id', sa.BigInteger(), comment='创作栏提前准备参考素材的项目ID'),
    )
    op.drop_constraint('ck_hf_call_subject', 'hf_provider_call')
    op.create_check_constraint(
        'ck_hf_call_subject',
        'hf_provider_call',
        'num_nonnulls(job_id, cost_center_id, preparation_project_id) = 1',
    )


def downgrade():
    op.drop_constraint('ck_hf_call_subject', 'hf_provider_call')
    op.create_check_constraint(
        'ck_hf_call_subject', 'hf_provider_call', '(job_id IS NOT NULL)<>(cost_center_id IS NOT NULL)'
    )
    op.drop_column('hf_provider_call', 'preparation_project_id')
