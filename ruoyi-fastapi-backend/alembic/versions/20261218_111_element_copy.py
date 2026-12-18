"""制作人和负责人默认可复制元素，项目单独配置仍生效。"""

from alembic import op

revision = '20261218_111'
down_revision = '20261218_110'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        INSERT INTO hf_project_role_permission(role_id, permission_code, data_scope, create_by, update_by)
        SELECT role_id, 'element:copy', 'project', 'migration_111', 'migration_111'
        FROM hf_project_role WHERE code IN ('producer', 'admin')
        ON CONFLICT (role_id, permission_code) DO NOTHING
    """)


def downgrade():
    op.execute("""DELETE FROM hf_project_role_permission
        WHERE permission_code='element:copy' AND create_by='migration_111' AND update_by='migration_111'""")
