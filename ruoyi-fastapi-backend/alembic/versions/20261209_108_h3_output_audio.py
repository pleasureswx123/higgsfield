"""为已配置的 MiniMax H3 开放输出音频开关。"""
from alembic import op

revision = '20261209_108'
down_revision = '20261208_107'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        UPDATE hf_model_profile_version
        SET capabilities = jsonb_set(jsonb_set(capabilities,
                '{parametersSchema,properties,generate_audio}', '{"type":"boolean"}'),
                '{defaultParameters,generate_audio}', 'true'),
            revision = revision + 1, update_by = 'migration_108', update_time = CURRENT_TIMESTAMP
        WHERE gateway_alias = 'mm-h3'
          AND NOT (capabilities #> '{parametersSchema,properties}') ? 'generate_audio'
    """)


def downgrade():
    # 保留已在用的模型配置及管理员后续修改。
    pass
