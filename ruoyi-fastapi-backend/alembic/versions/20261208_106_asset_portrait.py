"""为项目素材保存共享的虚拟人物标记。"""
from alembic import op
import sqlalchemy as sa

revision = '20261208_106'
down_revision = '20261207_105'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('hf_asset', sa.Column('is_fictional_person', sa.Boolean(), nullable=False,
                  server_default=sa.false(), comment='是否标记为虚拟人物'))


def downgrade():
    op.drop_column('hf_asset', 'is_fictional_person')
