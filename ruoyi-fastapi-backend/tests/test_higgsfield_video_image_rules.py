"""模型边界、超限文件转换与原图完整性回归。"""

import unittest
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

from PIL import Image

from module_higgsfield.entity.vo.provider_media_policy_vo import ImageDimensions, ProviderMediaPolicies
from module_higgsfield.service.image_reference_policy import image_edit_upload_policy
from module_higgsfield.service.video_reference_padding import check_image_roles, prepare_image, requires_copy, upload_policy


class VideoImageRulesTests(unittest.TestCase):
    def test_renditions(self):
        for alias, source_size, output_size in (
            ('mm-eva-sd-2.5', (200, 200), (300, 300)),
            ('mm-eva-sd-2.0-fast', (300, 750), None),
            ('mm-nova-sd-2.5', (300, 751), (301, 751)),
            ('mm-nova-sd-2.0', (7000, 700), (6000, 2400)),
            ('mm-h3', (200, 200), None),
        ):
            with self.subTest(alias=alias, size=source_size):
                stream = BytesIO()
                Image.new('RGB', source_size, 'red').save(stream, 'PNG')
                raw = stream.getvalue()
                storage = SimpleNamespace(
                    policy=SimpleNamespace(max_pixels=40_000_000), open_key=lambda key: BytesIO(raw)
                )
                item = dict(
                    mediaType='image',
                    mediaRole='reference_person',
                    mimeType='image/png',
                    byteSize=len(raw),
                    sha256=sha256(raw).hexdigest(),
                )
                result = prepare_image(storage, 'source', item, upload_policy(alias, 1), inspect_original=True)
                if output_size is None:
                    self.assertIsNone(result)
                else:
                    data, mime, digest = result
                    self.assertEqual((mime, digest), ('image/png', sha256(data).hexdigest()))
                    with Image.open(BytesIO(data)) as image:
                        self.assertEqual(image.size, output_size)
                        self.assertEqual(image.getpixel((image.width // 2, image.height // 2)), (255, 0, 0))

    def test_channel_and_model_input_limits_intersect(self):
        alias = 'mm-nova-sd-2.5'
        original = upload_policy(alias, 1)
        candidate = original.model_copy(update={
            'mime_limits': {'image/png': 40_000_000, 'image/jpeg': 10_000_000, 'video/mp4': 500_000_000},
            'image_dimensions': ImageDimensions(minEdge=100, maxEdge=4000, minRatio=0.25, maxRatio=2),
        })
        policy = upload_policy(alias, 1, ProviderMediaPolicies(modelVersions={'1': candidate}))
        self.assertEqual(policy.mime_limits, {'image/png': 29_999_999, 'image/jpeg': 10_000_000, 'video/mp4': 200_000_000})
        self.assertEqual(policy.image_dimensions, ImageDimensions(minEdge=300, maxEdge=4000, minRatio=0.4, maxRatio=2))

    def test_edit_image_uses_input_constraints_without_output_ratio(self):
        item = dict(mediaRole='reference_image', mediaType='image', mimeType='image/png', byteSize=20_000_000,
                    width=200, height=1800)
        self.assertFalse(requires_copy(item, image_edit_upload_policy()))
        self.assertTrue(requires_copy(dict(item, byteSize=20_000_001), image_edit_upload_policy()))
        self.assertTrue(requires_copy(dict(item, byteSize=50_000_000), image_edit_upload_policy(60_000_000)))

    def test_reference_videos_follow_lower_published_limit(self):
        media = [dict(mediaRole='reference_video')] * 11
        for published, limit in ((3, 3), (12, 10)):
            rules = SimpleNamespace(roles={'reference_video': SimpleNamespace(max_count=published)}, max_total=50)
            check_image_roles('mm-eva-sd-2.5', media[:limit], rules)
            with self.assertRaisesRegex(ValueError, f'{limit} 段'):
                check_image_roles('mm-eva-sd-2.5', media[:limit + 1], rules)

    def test_shared_reference_limit(self):
        media = [dict(mediaRole='reference_image')] * 8 + [dict(mediaRole='reference_person')] * 2
        rules = SimpleNamespace(roles={'reference_image': SimpleNamespace(max_count=9)}, max_total=15)
        with self.assertRaisesRegex(ValueError, '9 张'):
            check_image_roles('mm-eva-sd-2.5', media, rules)
        check_image_roles('mm-eva-sd-2.5', media[:9], rules)
        rules.roles['reference_image'].max_count = 30
        rules.max_total = 40
        check_image_roles('mm-eva-sd-2.5', [media[0]] * 30, rules)
        with self.assertRaisesRegex(ValueError, '30 张'):
            check_image_roles('mm-eva-sd-2.5', [media[0]] * 31, rules)
