"""对齐新版 Seedance 2.5 标准版的参考图和参考视频上限。"""

import sqlalchemy as sa
from alembic import op

revision = '20261204_102'
down_revision = '20261204_101'
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("""
        UPDATE hf_model_profile_version v
        SET capabilities = jsonb_set(jsonb_set(jsonb_set(v.capabilities,
                '{referenceRules,roles,reference_image,maxCount}', '30'),
                '{referenceRules,roles,reference_video,maxCount}', '10'),
                '{referenceRules,maxTotal}', '50'),
            revision = v.revision + 1, update_time = CURRENT_TIMESTAMP, update_by = 'migration_102'
        FROM hf_model_profile m
        JOIN hf_provider_connection p ON p.connection_id = m.connection_id
        JOIN hf_provider_connection_version c ON c.connection_version_id = p.current_version_id
        WHERE v.model_id = m.model_id AND m.kind = 'video' AND v.status IN ('0', '2')
          AND v.gateway_alias IN ('mm-eva-sd-2.5', 'mm-nova-sd-2.5')
          AND rtrim(c.base_url, '/') = 'https://mode-gw.videoplus.cc/gw'
          AND v.capabilities #>> '{referenceRules,roles,reference_image,maxCount}' = '9'
          AND v.capabilities #>> '{referenceRules,roles,reference_video,maxCount}' = '3'
          AND v.capabilities #>> '{referenceRules,maxTotal}' = '15'
    """))


def downgrade():
    # 保留已供草稿使用的额度，避免回退后已有草稿突然超限。
    pass
