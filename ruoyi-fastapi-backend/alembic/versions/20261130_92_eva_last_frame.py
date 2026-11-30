"""为已开放首帧的 EVA 2.5 标准版增加可选尾帧，保留原版本与任务快照。"""

from alembic import op

revision = '20261130_92'
down_revision = '20261109_91'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        WITH updated AS (
            UPDATE hf_model_profile_version
            SET capabilities=jsonb_set(capabilities, '{referenceRules,roles,last_frame}',
                    '{"mediaTypes":["image"],"minCount": 0,"maxCount": 1}'::jsonb),
                revision=revision+1, update_by='migration_92', update_time=CURRENT_TIMESTAMP
            WHERE gateway_alias='mm-eva-sd-2.5' AND status='2'
              AND (capabilities #>> '{referenceRules,roles,first_frame,maxCount}')::int > 0
              AND capabilities #> '{referenceRules,roles,last_frame}' IS NULL
            RETURNING model_version_id, capabilities #> '{referenceRules,roles,last_frame}' AS rule
        )
        INSERT INTO hf_audit_log (actor_kind,object_type,object_id,action,request_id,before_after,reason,
                                  create_by,update_by,create_time,update_time)
        SELECT 'system','model_profile_version',model_version_id::text,'model.last_frame_enabled',
               'migration_92_' || model_version_id,jsonb_build_object('before',NULL,'after',rule),
               '为已启用首帧的视频模型增加一张可选尾帧','migration_92','migration_92',
               CURRENT_TIMESTAMP,CURRENT_TIMESTAMP FROM updated
    """)


def downgrade():
    # 旧版已识别尾帧角色；保留能力以便继续读取使用尾帧的草稿与历史任务。
    pass
