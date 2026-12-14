"""样片报价使用实际输出参数和原始引用，不能暴露供应商凭据或素材地址。"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from module_higgsfield.dao.provider_call_dao import ProviderCallDao
from module_higgsfield.service.sample_video_service import SampleVideoService


class SampleEstimateTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_output_and_original_media(self):
        job = SimpleNamespace(job_id=34, input_snapshot={
            'parameters': {'ratio': 'adaptive', 'duration': -1},
            'compiled': {'media': [{'mediaRole': 'reference_video', 'seconds': '4.041667', 'fileId': 'secret'}]},
        })
        with patch.object(ProviderCallDao, 'sample_parameters', return_value={'ratio': '16:9', 'duration': 4}):
            self.assertEqual(await SampleVideoService.estimate_inputs(None, job), {
                'ratio': '16:9', 'duration': 4, 'references': [{'role': 'reference_video', 'seconds': '4.041667'}],
            })

    async def test_missing_media_is_not_treated_as_empty(self):
        job = SimpleNamespace(job_id=37, input_snapshot={'parameters': {'ratio': '16:9', 'duration': 5}})
        with patch.object(ProviderCallDao, 'sample_parameters', return_value=None):
            self.assertIsNone(await SampleVideoService.estimate_inputs(None, job))
            job.input_snapshot['compiled'] = {'media': []}
            self.assertEqual(await SampleVideoService.estimate_inputs(None, job),
                             {'ratio': '16:9', 'duration': 5, 'references': []})
