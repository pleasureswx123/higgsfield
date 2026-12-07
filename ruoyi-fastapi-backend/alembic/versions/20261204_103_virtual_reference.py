"""新版标准版视频模型支持虚拟人像参考图。"""

import sqlalchemy as sa
from alembic import op

revision = '20261204_103'
down_revision = '20261204_102'
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("""
        UPDATE hf_model_profile_version v
        SET capabilities = jsonb_set(v.capabilities, '{referenceRules,roles,reference_person}',
                v.capabilities #> '{referenceRules,roles,reference_image}'),
            revision = v.revision + 1, update_time = CURRENT_TIMESTAMP, update_by = 'migration_103'
        FROM hf_model_profile m
        JOIN hf_provider_connection p ON p.connection_id = m.connection_id
        JOIN hf_provider_connection_version c ON c.connection_version_id = p.current_version_id
        WHERE v.model_id = m.model_id AND m.kind = 'video' AND v.status IN ('0','2')
          AND v.gateway_alias IN ('mm-eva-sd-2.5', 'mm-nova-sd-2.5')
          AND rtrim(c.base_url, '/') = 'https://mode-gw.videoplus.cc/gw'
          AND (v.capabilities #> '{referenceRules,roles}') ? 'reference_image'
          AND NOT ((v.capabilities #> '{referenceRules,roles}') ? 'reference_person')
    """))


def downgrade():
    # 保留既有草稿的固定引用角色。
    pass
