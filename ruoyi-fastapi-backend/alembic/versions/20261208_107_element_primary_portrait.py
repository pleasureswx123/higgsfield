"""为当前人物元素的主图补齐虚拟人物标记。"""
from alembic import op

revision = '20261208_107'
down_revision = '20261208_106'
branch_labels = None
depends_on = None


def upgrade():
    # 多个元素共享主图时，只回填现有性质一致的记录。
    op.execute("""
        UPDATE hf_asset a
        SET is_fictional_person = true, revision = a.revision + 1,
            update_time = CURRENT_TIMESTAMP, update_by = 'migration'
        FROM (
            SELECT v.asset_id, e.space_id
            FROM hf_element e
            JOIN hf_element_revision r ON r.revision_id = e.current_revision_id
            JOIN hf_element_revision_media m ON m.element_revision_id = r.revision_id AND m.is_primary = 'Y'
            JOIN hf_asset_version v ON v.version_id = m.asset_version_id
            WHERE e.del_flag = '0'
            GROUP BY v.asset_id, e.space_id
            HAVING bool_and(r.is_fictional_person)
        ) p
        WHERE a.asset_id = p.asset_id AND a.space_id = p.space_id
          AND a.media_type = 'image' AND a.del_flag = '0' AND NOT a.is_fictional_person
    """)


def downgrade():
    # 标记是可继续编辑的业务数据，回退迁移时保留用户的当前选择。
    pass
