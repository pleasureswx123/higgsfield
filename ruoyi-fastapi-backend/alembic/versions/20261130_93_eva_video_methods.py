"""同步方舟标准版的参考额度、成片时长与编辑、延长参数。"""

import json

import sqlalchemy as sa
from alembic import op

revision = '20261130_93'
down_revision = '20261130_92'
branch_labels = None
depends_on = None


def upgrade():
    db = op.get_bind()
    rows = db.execute(sa.text("""
        SELECT model_version_id, capabilities FROM hf_model_profile_version
        WHERE gateway_alias='mm-eva-sd-2.5' AND status='2' FOR UPDATE
    """)).all()
    for version, capabilities in rows:
        roles = capabilities['referenceRules']['roles']
        if 'reference_video' not in roles:
            continue
        before = json.dumps(capabilities, ensure_ascii=False, sort_keys=True)
        for role, limit in [('reference_video', 10), ('reference_image', 30), ('reference_person', 30)]:
            if role in roles:
                roles[role]['maxCount'] = limit
        capabilities['referenceRules']['maxTotal'] = 50
        properties = capabilities['parametersSchema']['properties']
        properties['duration'] = {'type': 'integer', 'enum': [-1, *range(4, 31)]}
        properties['omni_reference_task_type'] = {'type': 'string', 'enum': ['edit', 'extend']}
        properties['extend_direction'] = {'type': 'string', 'enum': ['before', 'after']}
        after = json.dumps(capabilities, ensure_ascii=False, sort_keys=True)
        if before == after:
            continue
        db.execute(sa.text("""
            UPDATE hf_model_profile_version SET capabilities=CAST(:after AS jsonb), revision=revision+1,
                update_by='migration_93', update_time=CURRENT_TIMESTAMP WHERE model_version_id=:version
        """), {'after': after, 'version': version})
        db.execute(sa.text("""
            INSERT INTO hf_audit_log (actor_kind,object_type,object_id,action,request_id,before_after,reason,
                    create_by,update_by,create_time,update_time)
            VALUES ('system','model_profile_version',:id,'model.video_methods_enabled',:request,
                    jsonb_build_object('before',CAST(:before AS jsonb),'after',CAST(:after AS jsonb)),
                    '同步方舟视频编辑、延长与参考素材限制','migration_93','migration_93',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)
        """), {'id': str(version), 'request': f'migration_93_{version}', 'before': before, 'after': after})


def downgrade():
    # 旧版仍可读取历史参数；保留已发布模型与任务使用的参数定义。
    pass
