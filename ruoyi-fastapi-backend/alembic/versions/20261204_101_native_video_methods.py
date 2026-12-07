"""为新版 VideoPlus 已发布的标准版视频模型补齐创作方式。"""

import sqlalchemy as sa
from alembic import op

revision = '20261204_101'
down_revision = '20261203_100'
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("""
        UPDATE hf_model_profile_version v
        SET capabilities = jsonb_set(v.capabilities, '{parametersSchema,properties}',
                '{"omni_reference_task_type":{"type":"string","enum":["edit","extend"]},
                  "extend_direction":{"type":"string","enum":["before","after"]}}'::jsonb
                || (v.capabilities #> '{parametersSchema,properties}')),
            revision = v.revision + 1, update_time = CURRENT_TIMESTAMP, update_by = 'migration_101'
        FROM hf_model_profile m
        JOIN hf_provider_connection p ON p.connection_id = m.connection_id
        JOIN hf_provider_connection_version c ON c.connection_version_id = p.current_version_id
        WHERE v.model_id = m.model_id AND m.kind = 'video' AND v.status = '2'
          AND v.gateway_alias IN ('mm-eva-sd-2.5', 'mm-nova-sd-2.5')
          AND rtrim(c.base_url, '/') = 'https://mode-gw.videoplus.cc/gw'
          AND (v.capabilities #> '{referenceRules,roles}') ? 'reference_video'
          AND NOT ((v.capabilities #> '{parametersSchema,properties}') ?& ARRAY['omni_reference_task_type','extend_direction'])
    """))


def downgrade():
    # 历史草稿和已受理任务仍依赖这两个能力字段。
    pass
