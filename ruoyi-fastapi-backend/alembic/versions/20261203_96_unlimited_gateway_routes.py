"""支持显式不限并发，并解除已知图、视频默认通道的共享单任务限制。"""
from alembic import op

revision = '20261203_96'
down_revision = '20261202_95'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE hf_routing_policy ALTER COLUMN max_concurrency DROP NOT NULL")
    op.execute("COMMENT ON COLUMN hf_routing_policy.max_concurrency IS '候选凭据最大并发数，空值表示该策略不限'")
    # 只处理已确认共用同一凭据、均为 1 的两条默认路由，保留自定义上限与项目策略。
    op.execute("""
        WITH candidates AS (
            SELECT p.policy_id, p.credential_id, m.code
            FROM hf_routing_policy p
            JOIN hf_project_provider_config r ON r.config_id=p.project_provider_config_id
            JOIN hf_model_profile m ON m.model_id=r.model_id
            WHERE r.project_id IS NULL AND r.status='0' AND p.enabled='Y'
              AND p.max_concurrency=1 AND m.code IN ('mm-imagen2','mm-eva-sd-2-5')
        ), changed AS (
            UPDATE hf_routing_policy SET max_concurrency=NULL,update_by='migration_96',update_time=now()
            WHERE policy_id IN (SELECT policy_id FROM candidates WHERE credential_id IN (
                SELECT credential_id FROM candidates GROUP BY credential_id HAVING count(DISTINCT code)=2
            )) RETURNING project_provider_config_id
        ), routes AS (
            UPDATE hf_project_provider_config SET revision=revision+1,update_by='migration_96',update_time=now()
            WHERE config_id IN (SELECT project_provider_config_id FROM changed) RETURNING config_id
        )
        UPDATE hf_project_routing_set SET revision=revision+1,update_by='migration_96',update_time=now()
        WHERE project_id IS NULL AND EXISTS (SELECT 1 FROM routes)
    """)


def downgrade():
    # 旧版本只能保存正整数，回退时将不限策略恢复为串行。
    op.execute("UPDATE hf_routing_policy SET max_concurrency=1,update_time=now(),update_by='rollback_96' WHERE max_concurrency IS NULL")
    op.execute("ALTER TABLE hf_routing_policy ALTER COLUMN max_concurrency SET NOT NULL")
    op.execute("COMMENT ON COLUMN hf_routing_policy.max_concurrency IS '候选凭据最大并发数'")
