"""为目录保存稳定的创建用户编号。"""

from alembic import op

revision = '20261218_110'
down_revision = '20261209_109'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE hf_folder ADD COLUMN create_user_id bigint")
    op.execute("COMMENT ON COLUMN hf_folder.create_user_id IS '目录创建用户编号，历史归属不明时为空'")
    # 同名账号、空账号及目录创建后才注册的账号均不认领历史目录。
    op.execute("""
        UPDATE hf_folder AS f SET create_user_id = u.user_id
        FROM (
            SELECT user_name, min(user_id) AS user_id, min(create_time) AS created
            FROM sys_user WHERE btrim(user_name) <> ''
            GROUP BY user_name HAVING count(*) = 1
        ) AS u
        WHERE f.create_by = u.user_name AND u.created <= f.create_time
    """)


def downgrade():
    op.execute("ALTER TABLE hf_folder DROP COLUMN create_user_id")
