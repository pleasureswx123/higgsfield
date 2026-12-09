"""补齐已登记 Seedance 2.5 模型的输出格式选择。"""

from alembic import op

revision = '20261209_109'
down_revision = '20261209_108'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        UPDATE hf_model_profile_version
        SET capabilities = jsonb_set(jsonb_set(capabilities,
                '{parametersSchema,properties,output_format}', '{"type":"string","enum":["mp4","mov"]}'),
                '{defaultParameters,output_format}', '"mp4"'),
            revision = revision + 1, update_by = 'migration_109', update_time = CURRENT_TIMESTAMP
        WHERE gateway_alias IN ('mm-eva-sd-2.5', 'mm-nova-sd-2.5')
          AND NOT (capabilities #> '{parametersSchema,properties}') ? 'output_format'
    """)


def downgrade():
    # 保留草稿可能已引用的输出格式，沿用模型能力迁移约定。
    pass
