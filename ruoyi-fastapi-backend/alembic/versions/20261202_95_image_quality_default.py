"""按 GPT Image 2 官方规则更新旧预设的默认画质。"""

from alembic import op

revision = '20261202_95'
down_revision = '20261202_94'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        WITH changed AS (
            UPDATE hf_model_profile_version
            SET capabilities = jsonb_set(capabilities, '{defaultParameters,quality}', '"auto"'),
                revision = revision + 1, update_by = 'migration_95', update_time = CURRENT_TIMESTAMP
            WHERE gateway_alias = 'mm-imagen2'
              AND capabilities #>> '{defaultParameters,quality}' = 'high'
              AND (capabilities #> '{parametersSchema,properties,quality,enum}') ? 'auto'
            RETURNING model_version_id
        )
        INSERT INTO hf_audit_log (
            actor_kind, object_type, object_id, action, request_id, before_after,
            reason, create_by, update_by, create_time, update_time
        )
        SELECT 'system', 'model_profile_version', model_version_id::text, 'model.image_default_quality',
               'migration_95_' || model_version_id, '{"before":{"quality": "high"},"after":{"quality": "auto"}}'::jsonb,
               '对齐图片模型默认画质', 'migration_95', 'migration_95',
               CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        FROM changed
    """)


def downgrade():
    # 保留已发布模型的默认画质，不覆盖管理员后续调整。
    pass
