"""所有制作模型的既有通道统一不限并发，记录旧值以支持回退。"""
from alembic import op

revision = '20261203_97'
down_revision = '20261203_96'
branch_labels = None
depends_on = None


def update_routes(restore=False):
    # 只推进实际变更的项目及全平台路由版本，使编辑中的旧表单失效。
    if restore:
        change = """
            UPDATE hf_routing_policy p
            SET max_concurrency=(a.before_after->>'previous')::integer,
                update_by='rollback_97', update_time=now()
            FROM (SELECT DISTINCT ON (object_id) object_id,before_after FROM hf_audit_log
                  WHERE action='unlimit_model_routes_97' AND object_type='routing_policy'
                  ORDER BY object_id,audit_id DESC) a
            WHERE p.policy_id::text=a.object_id AND p.max_concurrency IS NULL AND p.update_by='migration_97'
            RETURNING p.project_provider_config_id
        """
    else:
        change = """
            UPDATE hf_routing_policy SET max_concurrency=NULL,update_by='migration_97',update_time=now()
            WHERE max_concurrency IS NOT NULL RETURNING project_provider_config_id
        """
    op.execute(f"""
        WITH changed AS ({change}), routes AS (
            UPDATE hf_project_provider_config SET revision=revision+1,update_time=now()
            WHERE config_id IN (SELECT project_provider_config_id FROM changed) RETURNING project_id
        )
        UPDATE hf_project_routing_set s SET revision=revision+1,update_time=now()
        WHERE EXISTS (SELECT 1 FROM routes WHERE routes.project_id IS NOT DISTINCT FROM s.project_id)
    """)


def upgrade():
    op.execute("LOCK TABLE hf_routing_policy IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""
        INSERT INTO hf_audit_log(actor_kind,project_id,object_type,object_id,action,request_id,
                                 before_after,create_by,update_by,create_time,update_time)
        SELECT 'system',r.project_id,'routing_policy',p.policy_id::text,'unlimit_model_routes_97',
               'migration_97',jsonb_build_object('previous',p.max_concurrency,'current',NULL),
               'migration_97','migration_97',now(),now()
        FROM hf_routing_policy p JOIN hf_project_provider_config r ON r.config_id=p.project_provider_config_id
        WHERE p.max_concurrency IS NOT NULL
    """)
    update_routes()


def downgrade():
    update_routes(restore=True)
