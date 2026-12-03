"""解除遗留的单任务通道限制，禁止再次配置为一单。"""
from alembic import op

revision = '20261203_100'
down_revision = '20261203_99'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("LOCK TABLE hf_routing_policy IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""
        WITH changed AS (
            UPDATE hf_routing_policy SET max_concurrency=NULL,update_by='migration_100',update_time=now()
            WHERE max_concurrency=1 RETURNING project_provider_config_id
        ), routes AS (
            UPDATE hf_project_provider_config SET revision=revision+1,update_time=now()
            WHERE config_id IN (SELECT project_provider_config_id FROM changed) RETURNING project_id
        )
        UPDATE hf_project_routing_set s SET revision=revision+1,update_time=now()
        WHERE EXISTS (SELECT 1 FROM routes WHERE routes.project_id IS NOT DISTINCT FROM s.project_id)
    """)
    _constraint('>1')


def _constraint(comparison):
    op.drop_constraint('ck_hf_routing_policy', 'hf_routing_policy', type_='check')
    op.create_check_constraint('ck_hf_routing_policy', 'hf_routing_policy',
                               f"priority>=0 AND max_concurrency{comparison} AND enabled IN ('Y','N')")


def downgrade():
    # 回退只恢复旧配置能力，保留已经生效的不限并发设置。
    _constraint('>0')
