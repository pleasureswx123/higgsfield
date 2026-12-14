"""实际用量未知、部分、零值和计费语义，证据摘要不受返回字段顺序影响。"""

import unittest

from module_higgsfield.service.billing_calculation_service import BillingCalculationService
from module_higgsfield.service.image_response_service import ImageResponseService
from module_higgsfield.service.price_calculation_service import CalculationItem, PriceCalculationService
from module_higgsfield.service.usage_normalization_service import UsageNormalizationService


class UsageNormalizationTests(unittest.TestCase):
    def test_image2_redacted_receipts_with_both_price_versions(self) -> None:
        # 仅保留文生图和图片编辑回执的计数，图片用占位字节替代。两版价格分别离线核算。
        samples = [
            # 来源、输入总量、文本输入、图片输入、输出、总量、旧版金额、新版金额
            ('管理端文生图 #7', 22, 22, 0, 3568, 3590, '0.1071500000', '0.1071500000'),
            ('图片编辑 #27', 3059, 63, 2996, 157, 3216, '0.0200050000', '0.0289930000'),
            ('图片编辑 #31', 2343, 55, 2288, 5650, 7993, '0.1812150000', '0.1880790000'),
            ('图片编辑 #45', 1545, 37, 1508, 397, 1942, '0.0196350000', '0.0241590000'),
        ]
        output = CalculationItem(1, 'output', 'token', '1000000', '30', '0', None, 'linear')
        old = [output, CalculationItem(2, 'input', 'token', '1000000', '5', '0', None, 'linear')]
        split = [
            output,
            CalculationItem(2, 'text_input', 'token', '1000000', '5', '0', None, 'linear'),
            CalculationItem(3, 'image_input', 'token', '1000000', '8', '0', None, 'linear'),
        ]
        for name, inputs, text, image, outputs, total, legacy_amount, split_amount in samples:
            with self.subTest(receipt=name):
                usage = {
                    'input_tokens': inputs,
                    'input_tokens_details': {'text_tokens': text, 'image_tokens': image, 'cached_tokens': 0},
                    'output_tokens': outputs,
                    'output_tokens_details': {'text_tokens': 0, 'image_tokens': outputs},
                    'total_tokens': total,
                }
                body = {'data': [{'b64_json': 'AA=='}], 'usage': usage}
                fact = ImageResponseService.parse(200, body, max_bytes=1024, expected_count=1).usage_fact
                self.assertEqual(fact.raw_usage, usage)
                self.assertEqual(fact.completeness, 'available')
                for rules, expected in [(old, legacy_amount), (split, split_amount)]:
                    quantities = BillingCalculationService.quantities(rules, fact)
                    result = PriceCalculationService.calculate(
                        rules, quantities, calculation_scale=10, rounding_mode='half_up',
                    )
                    self.assertEqual(result['total'], expected)

    def test_image2_optional_evidence_keeps_billing_identity_and_filters_private_fields(self) -> None:
        base = {'input_tokens': 10, 'input_tokens_details': {'text_tokens': 6, 'image_tokens': 4}, 'output_tokens': 8}
        original = UsageNormalizationService.image(base)
        enriched = UsageNormalizationService.image({
            **base,
            'input_tokens_details': {**base['input_tokens_details'], 'cached_tokens': 3, 'extra': 'private'},
            'output_tokens_details': {'text_tokens': 1, 'image_tokens': 7, 'extra': 'private'},
            'total_tokens': 18,
        })
        self.assertEqual(original.raw_usage, base)
        self.assertEqual(enriched.payload_hash, original.payload_hash)
        self.assertEqual(enriched.raw_usage['input_tokens_details']['cached_tokens'], 3)
        self.assertEqual(enriched.raw_usage['output_tokens_details'], {'text_tokens': 1, 'image_tokens': 7})
        self.assertNotIn('private', enriched.model_dump_json())
        invalid = UsageNormalizationService.image({
            'total_tokens': 'private', 'input_tokens_details': {'cached_tokens': {'key': 'private'}},
            'output_tokens_details': {'image_tokens': 'private'},
        })
        self.assertNotIn('private', invalid.model_dump_json())
        self.assertEqual(invalid.completeness, 'unknown')
        self.assertIsNone(invalid.output_tokens)
        self.assertIsNone(invalid.input_tokens)

    def test_image_split_prices_require_both_input_counts(self) -> None:
        items = [CalculationItem(i, code, 'token', '1000000', price, '0', None, 'linear')
                 for i, (code, price) in enumerate([('text_input', '5'), ('image_input', '8'), ('output', '30')], 1)]
        raw = {'input_tokens': 100, 'output_tokens': 10}
        self.assertIsNone(BillingCalculationService.quantities(items, UsageNormalizationService.image(raw)))
        for partial in ({'text_tokens': 20}, {'image_tokens': 80}):
            incomplete = UsageNormalizationService.image({
                **raw, 'input_tokens_details': {**partial, 'cached_tokens': 0}, 'total_tokens': 110,
            })
            self.assertIsNone(BillingCalculationService.quantities(items, incomplete))
        raw['input_tokens_details'] = {'text_tokens': 20, 'image_tokens': 80}
        quantities = BillingCalculationService.quantities(items, UsageNormalizationService.image(raw))
        # 多张图片共享请求级用量，输出明细不叠加，缓存计数不改变既有单价。
        batch = ImageResponseService.parse(200, {
            'data': [{'b64_json': 'AA=='}, {'b64_json': 'AQ=='}],
            'usage': {
                **raw, 'total_tokens': 110,
                'input_tokens_details': {**raw['input_tokens_details'], 'cached_tokens': 5},
                'output_tokens_details': {'text_tokens': 0, 'image_tokens': 10},
            },
        }, max_bytes=1024, expected_count=2)
        self.assertEqual(len(batch.images), 2)
        self.assertEqual(BillingCalculationService.quantities(items, batch.usage_fact), quantities)
        result = PriceCalculationService.calculate(items, quantities, calculation_scale=10, rounding_mode='half_up')
        self.assertEqual(result['total'], '0.0010400000')
        with self.assertRaisesRegex(ValueError, '不能同时计费'):
            PriceCalculationService.calculate(
                [*items, CalculationItem(4, 'input', 'token', '1000000', '5', '0', None, 'linear')],
                quantities | {'inputTokens': '100'}, calculation_scale=10, rounding_mode='half_up',
            )
        raw['input_tokens_details']['text_tokens'] = 21
        self.assertIsNone(BillingCalculationService.quantities(items, UsageNormalizationService.image(raw)))

    def test_image_request_usage_not_multiplied_and_zero_is_available(self) -> None:
        fact = UsageNormalizationService.image({'input_tokens': 0, 'output_tokens': 12, 'image_count': 8})
        self.assertEqual((fact.input_tokens, fact.output_tokens, fact.completeness), (0, 12, 'available'))
        same = UsageNormalizationService.image({'output_tokens': 12, 'input_tokens': 0})
        self.assertEqual(fact.payload_hash, same.payload_hash)
        self.assertNotIn('image_count', fact.raw_usage)

    def test_missing_partial_invalid_values_are_not_zero(self) -> None:
        self.assertEqual(UsageNormalizationService.image(None).completeness, 'unknown')
        for value in (True, -1, 0.5, '12', 9223372036854775808, float('nan')):
            fact = UsageNormalizationService.image({'input_tokens': 4, 'output_tokens': value})
            self.assertEqual(fact.completeness, 'partial')
            self.assertIsNone(fact.output_tokens)
            self.assertIn('OUTPUT_TOKENS_INVALID', fact.issues)
        fact = UsageNormalizationService.image(
            {'input_tokens': 'https://secret.example/key', 'output_tokens': {'token': 'secret'}}
        )
        self.assertNotIn('secret', fact.model_dump_json())

    def test_video_completion_is_only_video_tokens(self) -> None:
        fact = UsageNormalizationService.video({'completion_tokens': 123, 'total_tokens': 456})
        self.assertEqual(fact.video_tokens, 123)
        self.assertIsNone(fact.input_tokens)
        self.assertIsNone(fact.output_tokens)
        self.assertEqual(fact.completeness, 'available')
        self.assertEqual(UsageNormalizationService.video({'total_tokens': 456}).completeness, 'unknown')
        changed = UsageNormalizationService.video({'completion_tokens': 124})
        self.assertNotEqual(changed.payload_hash, fact.payload_hash)
