"""实际用量未知、部分、零值和计费语义，证据摘要不受返回字段顺序影响。"""

import unittest

from module_higgsfield.service.billing_calculation_service import BillingCalculationService
from module_higgsfield.service.price_calculation_service import CalculationItem, PriceCalculationService
from module_higgsfield.service.usage_normalization_service import UsageNormalizationService


class UsageNormalizationTests(unittest.TestCase):
    def test_image_split_prices_require_both_input_counts(self) -> None:
        items = [CalculationItem(i, code, 'token', '1000000', price, '0', None, 'linear')
                 for i, (code, price) in enumerate([('text_input', '5'), ('image_input', '8'), ('output', '30')], 1)]
        raw = {'input_tokens': 100, 'output_tokens': 10}
        self.assertIsNone(BillingCalculationService.quantities(items, UsageNormalizationService.image(raw)))
        raw['input_tokens_details'] = {'text_tokens': 20, 'image_tokens': 80}
        quantities = BillingCalculationService.quantities(items, UsageNormalizationService.image(raw))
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
