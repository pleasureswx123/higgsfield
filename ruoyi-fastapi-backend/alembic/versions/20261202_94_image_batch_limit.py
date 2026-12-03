"""按 GPT Image 2 官方规则更新旧预设的单次生成张数。"""

from alembic import op

revision = '20261202_94'
down_revision = '20261130_93'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        WITH changed AS (
            UPDATE hf_model_profile_version
            SET capabilities = jsonb_set(capabilities, '{parametersSchema,properties,n,maximum}', '10'),
                revision = revision + 1, update_by = 'migration_94', update_time = CURRENT_TIMESTAMP
            WHERE gateway_alias = 'mm-imagen2'
              AND capabilities #>> '{parametersSchema,properties,n,type}' = 'integer'
              AND capabilities #>> '{parametersSchema,properties,n,minimum}' = '1'
              AND capabilities #>> '{parametersSchema,properties,n,maximum}' = '4'
              AND capabilities #>> '{parametersSchema,properties,n,enum}' IS NULL
            RETURNING model_version_id
        )
        INSERT INTO hf_audit_log (
            actor_kind, object_type, object_id, action, request_id, before_after,
            reason, create_by, update_by, create_time, update_time
        )
        SELECT 'system', 'model_profile_version', model_version_id::text, 'model.image_batch_limit',
               'migration_94_' || model_version_id, '{"before":{"maximum": 4},"after":{"maximum": 10}}'::jsonb,
               '将旧图片模型预设的单次生成上限调整为十张', 'migration_94', 'migration_94',
               CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        FROM changed
    """)


def downgrade():
    # 保留已用于草稿和历史任务的张数范围。
    pass
