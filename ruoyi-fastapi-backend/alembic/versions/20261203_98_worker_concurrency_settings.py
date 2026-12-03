"""管理端参数配置提供图片、视频工作器的运行并发。"""
import sqlalchemy as sa
from alembic import op

revision = '20261203_98'
down_revision = '20261203_97'
branch_labels = None
depends_on = None


def upgrade():
    for kind, name in [('image', '图片生成并发'), ('video', '视频生成并发')]:
        op.get_bind().execute(sa.text("""
            INSERT INTO sys_config(config_name,config_key,config_value,config_type,create_by,create_time,remark)
            SELECT :name,CAST(:key AS varchar),'100','Y','migration_98',now(),
                   '每个该类型工作器同时处理的任务数（1 至 100）。调低后在途任务继续执行。'
            WHERE NOT EXISTS (SELECT 1 FROM sys_config WHERE config_key=:key)
        """), {'key': f'hf.worker.concurrency.{kind}', 'name': name})


def downgrade():
    # 保留管理员的配置，重新升级时继续使用。
    pass
