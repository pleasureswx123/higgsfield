"""按生成内容核查重复风险，独立于请求幂等键和草稿修订。"""
from module_higgsfield.dao.generation_accept_dao import GenerationAcceptDao


def generation_content(snapshot):
    compiled = snapshot['compiled']
    params = dict(snapshot.get('providerParameters') or snapshot['parameters'])
    if params.get('output_format') == 'png':
        params.pop('output_compression', None)
    media = [(item['mediaRole'], str(item['assetVersionId'])) for item in compiled['media']]
    return (snapshot.get('videoStage'), {k: v for k, v in params.items() if v is not None},
            compiled['promptParagraphs'], media)


async def previous_unknown(db, user, payload, prepared):
    # 样片转成片按样片、清晰度和格式复用受理回执。
    if payload.video_stage == 'final':
        return None
    rows = await GenerationAcceptDao.unresolved_inputs(
        db, user.user.user_id, int(payload.project_id), payload.kind, int(prepared['modelVersionId'])
    )
    if not rows:
        return None
    content = generation_content(prepared['inputSnapshot'])
    for job_id, snapshot in rows:
        try:
            if generation_content(snapshot) == content:
                return str(job_id)
        except (KeyError, TypeError):
            # 早期不完整快照无法判为相同请求。
            continue
    return None
