"""生成图片和视频自动成为提交目录素材；由持有任务及输出锁的归档事务调用。"""

import re
import unicodedata

from module_higgsfield.entity.vo.asset_formats import media_extension
from module_higgsfield.dao.asset_dao import AssetDao
from module_higgsfield.dao.folder_dao import FolderDao
from module_higgsfield.entity.do.asset_do import HfAsset, HfAssetVersion, HfFolderEntry


class GeneratedAssetBindingService:
    @staticmethod
    def output_name(job, output, file):
        """从原始提示词摘取画面描述，保留任务号和输出序号以区分同题素材。"""
        prompt = job.input_snapshot.get('prompt') or {}
        paragraphs = prompt.get('content', []) if isinstance(prompt, dict) else []
        lines = [
            ''.join(node.get('text', '') for node in paragraph.get('content', [])
                    if node.get('type') == 'text')
            for paragraph in paragraphs
        ]
        text = re.sub(r'https?://\S+', ' ', '\n'.join(lines))
        # 引用标签用于选择素材，文件名只保留标签旁的画面描述。
        text = re.sub(r'(?:以\s*)?@(?:Image|Video|Audio|图像|图片|视频|音频)\s*\d+\s*(?:中的?|里的?)?', '', text, flags=re.I)
        clauses = re.split(r'[，。！？；：\n]|[,;!?]', text)
        parts = []
        for clause in clauses:
            clause = re.sub(r'为场景\s*$', '', clause)
            clause = re.sub(r'^\s*拍一段', '', clause)
            clause = re.sub(r'^\s*(?:请(?:帮我)?|帮我)?(?:生成|绘制|制作|创作)(?:一[张幅段个条])?', '', clause)
            clause = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', clause)
            clause = ' '.join(clause.split()).strip(' ._-')
            if not clause or re.fullmatch(r'\d+(?:\.\d+)?\s*秒|(?:单一)?连续镜头|一镜到底', clause):
                continue
            clause = ''.join(' ' if unicodedata.category(char).startswith('P') else char for char in clause)
            clause = ' '.join(clause.split())
            if not clause:
                continue
            parts.append(clause)
            if len(parts) == 2:
                break
        title = ' '.join(parts)[:24].rstrip().replace(' ', '-')
        fallback = '生成图片' if output.kind == 'image' else '生成视频'
        return f'{title or fallback}-{job.job_id}-{output.ordinal + 1}.{media_extension(file.mime_type)}'

    @staticmethod
    async def bind(db, job, output, file, now, worker):
        if job.input_snapshot.get('billingMode') != 'actual_usage' or output.kind not in {'image', 'video'}:
            return
        if output.actual_metadata.get('assetId'):
            return
        space = await FolderDao.space(db, job.project_id, lock=True)
        folder_id = job.input_snapshot.get('folderId')
        folder_id = int(folder_id) if folder_id else None
        folder = await FolderDao.get(db, folder_id) if folder_id else None
        if space is None or (folder_id and (folder is None or folder.del_flag != '0' or folder.space_id != space.space_id or folder.folder_kind != 'media')):
            # 目录在生成期间删除时保留已归档输出，不擅自改存其他目录。
            output.actual_metadata = {**output.actual_metadata, 'destinationIssue': '原目录不可用，请从任务详情另存素材'}
            return
        audit = dict(create_by=worker, update_by=worker, create_time=now, update_time=now)
        name = GeneratedAssetBindingService.output_name(job, output, file)
        metadata = {'mimeType': file.mime_type, 'width': file.width, 'height': file.height}
        if file.seconds is not None:
            metadata['seconds'] = str(file.seconds)
        asset = await AssetDao.add(db, HfAsset, space_id=space.space_id, asset_name=name,
            media_type=output.kind, create_user_id=job.actor_id, revision=1, del_flag='0', **audit)
        version = await AssetDao.add(db, HfAssetVersion, asset_id=asset.asset_id, version_no=1,
            file_id=file.file_id, source_output_id=output.output_id, create_user_id=job.actor_id,
            media_metadata=metadata, **audit)
        asset.current_version_id = version.version_id
        await AssetDao.add(db, HfFolderEntry, space_id=space.space_id, folder_id=folder_id,
            asset_id=asset.asset_id, revision=1, **audit)
        output.actual_metadata = {**output.actual_metadata, 'assetId': str(asset.asset_id)}
