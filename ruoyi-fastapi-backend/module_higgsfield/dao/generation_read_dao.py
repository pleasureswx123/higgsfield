"""生成任务身份与固定输入读取。"""

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from module_higgsfield.dao.job_event_dao import JobEventDao
from module_higgsfield.entity.do.job_do import HfCreationJob, HfJobReference
from module_higgsfield.entity.do.model_do import HfModelProfile, HfModelProfileVersion
from module_higgsfield.entity.do.project_do import HfProject, HfProjectMember, HfProjectRolePermission
from module_higgsfield.entity.do.provider_call_do import HfProviderCall
from module_higgsfield.entity.do.generated_output_do import HfGeneratedOutput


from module_higgsfield.entity.do.asset_do import HfAsset, HfAssetVersion


class GenerationReadDao:
    @staticmethod
    async def upload_issue(db, job_id):
        return await db.scalar(select(HfProviderCall.response_metadata['issue'].astext).where(
            HfProviderCall.job_id == job_id, HfProviderCall.operation == 'upload'
        ).order_by(HfProviderCall.call_id.desc()).limit(1))

    @staticmethod
    def video_version(job_id):
        """定位原始归档的固定版本，避免播放素材后来替换的文件。"""
        return (select(HfAssetVersion.version_id).select_from(HfGeneratedOutput)
                .join(HfAssetVersion, HfAssetVersion.source_output_id == HfGeneratedOutput.output_id)
                .join(HfAsset, HfAsset.asset_id == HfAssetVersion.asset_id)
                .where(HfGeneratedOutput.job_id == job_id, HfGeneratedOutput.kind == 'video',
                       HfGeneratedOutput.archive_state == '2', HfGeneratedOutput.del_flag == '0',
                       HfAsset.del_flag == '0')
                .order_by(HfGeneratedOutput.ordinal, HfAssetVersion.version_id).limit(1))

    @staticmethod
    async def asset_stages(db, versions, project_id, actor_id=None):
        """按页追溯素材版本，只投影当前项目可见的阶段和清晰度。"""
        if not versions:
            return {}
        v = HfAssetVersion
        chain = select(v.version_id.label('root'), v.source_asset_version_id, v.source_output_id).where(
            v.version_id.in_(versions)).cte(recursive=True)
        chain = chain.union(select(chain.c.root, v.source_asset_version_id, v.source_output_id)
                            .join_from(chain, v, v.version_id == chain.c.source_asset_version_id))
        snap = HfCreationJob.input_snapshot
        query = (select(chain.c.root, snap['videoStage'].astext, snap['parameters']['resolution'].astext)
                 .join_from(chain, HfGeneratedOutput, HfGeneratedOutput.output_id == chain.c.source_output_id)
                 .join(HfCreationJob, HfCreationJob.job_id == HfGeneratedOutput.job_id)
                 .where(HfCreationJob.project_id == project_id, snap['videoStage'].astext.in_(('sample', 'final'))))
        if actor_id is not None:
            query = query.where(HfCreationJob.actor_id == actor_id)
        return {root: {'videoStage': stage, 'resolution': quality} for root, stage, quality in await db.execute(query)}

    @staticmethod
    async def sample_finals(db, job, actor_id):
        rows = await db.execute(select(
            HfCreationJob.job_id, HfCreationJob.input_snapshot['parameters']['resolution'].astext,
            HfCreationJob.input_snapshot['parameters']['output_format'].astext,
            HfCreationJob.upstream_state, GenerationReadDao.category_condition('active'),
            GenerationReadDao.video_version(HfCreationJob.job_id).correlate(HfCreationJob).scalar_subquery()
        ).where(HfCreationJob.project_id == job.project_id, HfCreationJob.actor_id == actor_id,
                HfCreationJob.input_snapshot['videoStage'].astext == 'final',
                HfCreationJob.input_snapshot['sourceJobId'].astext == str(job.job_id)
        ).order_by(HfCreationJob.job_id.desc()))
        return [{'id': str(identity), 'resolution': resolution, 'outputFormat': output_format or 'mp4', 'failed': state == '4',
                 'inProgress': active, 'assetVersionId': str(version) if version else None}
                for identity, resolution, output_format, state, active, version in rows]

    @staticmethod
    def category_condition(category):
        """按任务与输出事实分类，在分页前过滤；异常优先于进行中。"""
        def output_in(states):
            return select(HfGeneratedOutput.output_id).where(
                HfGeneratedOutput.job_id == HfCreationJob.job_id,
                HfGeneratedOutput.archive_state.in_(states),
            ).correlate(HfCreationJob).exists()
        attention = or_(HfCreationJob.orchestration_state.in_(('3', '6')),
                        and_(HfCreationJob.orchestration_state == '5', HfCreationJob.upstream_state == '0',
                             HfCreationJob.cancel_state == '0'),
                        and_(HfCreationJob.orchestration_state == '4', HfCreationJob.next_action_time.is_(None)),
                        HfCreationJob.upstream_state == '4', output_in(('3', '4')))
        active = and_(~attention, HfCreationJob.upstream_state != '5', or_(
            HfCreationJob.orchestration_state.in_(('0', '1', '2', '4')), output_in(('0', '1'))))
        return {'active': active, 'attention': attention, 'done': and_(~attention, ~active)}[category]

    @staticmethod
    async def latest_asset_query(db, job_id):
        return await db.scalar(select(HfProviderCall).where(
            HfProviderCall.job_id == job_id, HfProviderCall.operation == 'asset_get',
        ).order_by(HfProviderCall.create_time.desc(), HfProviderCall.call_id.desc()).limit(1))

    @staticmethod
    async def latest_execution_call(db, job_id):
        return await db.scalar(
            select(HfProviderCall)
            .where(HfProviderCall.job_id == job_id,
                   HfProviderCall.operation.in_(['image', 'video_submit', 'video_poll']))
            .order_by(HfProviderCall.create_time.desc(), HfProviderCall.call_id.desc()).limit(1)
        )

    @staticmethod
    def visible_jobs(actor_id, query):
        readable_project = (
            select(HfProjectRolePermission.role_id)
            .where(
                HfProjectRolePermission.role_id == HfProjectMember.role_id,
                HfProjectRolePermission.permission_code == 'project:read',
            )
            .correlate(HfProjectMember)
            .exists()
        )
        readable_job = (
            select(HfProjectRolePermission.role_id)
            .where(
                HfProjectRolePermission.role_id == HfProjectMember.role_id,
                HfProjectRolePermission.permission_code == 'generation:read',
                or_(
                    HfProjectRolePermission.data_scope == 'project',
                    and_(
                        HfProjectRolePermission.data_scope == 'own',
                        HfCreationJob.actor_id == actor_id,
                    ),
                ),
            )
            .correlate(HfProjectMember, HfCreationJob)
            .exists()
        )
        statement = (
            select(HfCreationJob)
            .join(
                HfProject,
                HfProject.project_id == HfCreationJob.project_id,
            )
            .join(HfProjectMember, HfProjectMember.project_id == HfProject.project_id)
            .where(
                HfProject.del_flag == '0',
                HfProjectMember.user_id == actor_id,
                HfProjectMember.status == '0',
                readable_project,
                readable_job,
            )
        )
        if query.project_id:
            statement = statement.where(HfCreationJob.project_id == int(query.project_id))
        if query.folder_id:
            statement = statement.where(HfCreationJob.input_snapshot['folderId'].as_string() == query.folder_id)
        elif query.root_folder:
            statement = statement.where(HfCreationJob.input_snapshot['folderId'].as_string().is_(None))
        if query.scope == 'mine':
            statement = statement.where(HfCreationJob.actor_id == actor_id)
        return statement

    @staticmethod
    def creator_ids(actor_id, query):
        return GenerationReadDao.visible_jobs(actor_id, query).with_only_columns(
            HfCreationJob.actor_id.label('creator_id'), maintain_column_froms=True
        )

    @staticmethod
    async def page(db, actor_id, query):
        statement = GenerationReadDao.visible_jobs(actor_id, query)
        if query.creator_id:
            statement = statement.where(HfCreationJob.actor_id == int(query.creator_id))
        if query.kind:
            statement = statement.where(HfCreationJob.kind == query.kind)
        if query.category:
            statement = statement.where(GenerationReadDao.category_condition(query.category))
        if query.state:
            statement = statement.where(
                HfCreationJob.orchestration_state == str(JobEventDao.ORCHESTRATION.index(query.state))
            )
        if query.from_time:
            statement = statement.where(HfCreationJob.create_time >= query.from_time)
        if query.to_time:
            statement = statement.where(HfCreationJob.create_time < query.to_time)
        total = await db.scalar(select(func.count()).select_from(statement.subquery()))
        rows = (
            await db.scalars(
                statement.order_by(
                    HfCreationJob.create_time.desc(),
                    HfCreationJob.job_id.desc(),
                )
                .offset((query.page_num - 1) * query.page_size)
                .limit(query.page_size)
                .with_for_update(read=True, of=HfCreationJob)
            )
        ).all()
        return rows, total

    @staticmethod
    async def job(db: AsyncSession, identity: int, lock=False) -> HfCreationJob | None:
        statement = select(HfCreationJob).where(HfCreationJob.job_id == identity)
        if lock:
            statement = statement.with_for_update(read=lock != 'write').execution_options(populate_existing=True)
        return await db.scalar(statement)

    @staticmethod
    async def model(db, version_id):
        return (
            await db.execute(
                select(HfModelProfile.model_id, HfModelProfile.display_name)
                .join(
                    HfModelProfileVersion,
                    HfModelProfileVersion.model_id == HfModelProfile.model_id,
                )
                .where(HfModelProfileVersion.model_version_id == version_id)
            )
        ).first()

    @staticmethod
    async def references(db: AsyncSession, identity: int) -> list[HfJobReference]:
        return list(
            (
                await db.scalars(
                    select(HfJobReference)
                    .where(
                        HfJobReference.job_id == identity,
                    )
                    .order_by(HfJobReference.ordinal)
                )
            ).all()
        )
