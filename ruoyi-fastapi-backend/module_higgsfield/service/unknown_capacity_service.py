"""回收已结束的异常调用占用的调度名额，保留原调用结果和费用记录。"""
from module_higgsfield.dao.unknown_capacity_dao import UnknownCapacityDao


class UnknownCapacityService:
    @staticmethod
    async def recover(db, now, worker):
        return await UnknownCapacityDao.release_finished(db, now, worker)
