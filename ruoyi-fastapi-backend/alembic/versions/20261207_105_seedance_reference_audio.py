"""为新版 Eva 和 Nova 标准线路登记自由创作参考音频。"""

from alembic import op

revision = '20261207_105'
down_revision = '20261204_104'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        UPDATE hf_model_profile_version v
        SET capabilities = jsonb_set(v.capabilities, '{referenceRules,roles,reference_audio}',
                '{"mediaTypes":["audio"],"minCount": 0,"maxCount": 10}'::jsonb),
            revision = v.revision + 1, update_time = CURRENT_TIMESTAMP, update_by = 'migration_105'
        FROM hf_model_profile m
        JOIN hf_provider_connection p ON p.connection_id = m.connection_id
        JOIN hf_provider_connection_version c ON c.connection_version_id = p.current_version_id
        WHERE v.model_id = m.model_id AND m.kind = 'video' AND v.status IN ('0', '2')
          AND v.gateway_alias IN ('mm-eva-sd-2.5', 'mm-nova-sd-2.5')
          AND rtrim(c.base_url, '/') = 'https://mode-gw.videoplus.cc/gw'
          AND v.capabilities #> '{referenceRules,roles,reference_video}' IS NOT NULL
          AND v.capabilities #> '{referenceRules,roles,reference_audio}' IS NULL
    """)


def downgrade():
    op.execute("""
        UPDATE hf_model_profile_version SET capabilities = capabilities #- '{referenceRules,roles,reference_audio}',
               revision = revision + 1, update_time = CURRENT_TIMESTAMP, update_by = 'rollback_105'
        WHERE update_by = 'migration_105' AND gateway_alias IN ('mm-eva-sd-2.5', 'mm-nova-sd-2.5')
    """)
