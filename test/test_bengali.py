import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))

from components.bengali import (
    BengaliProcessor,
    _bengali_text_bounds,
    _group_ocr_lines,
    contains_bengali,
)


class BengaliTextDetectionTests(unittest.TestCase):
    def test_detects_bengali_script_but_not_english(self):
        self.assertTrue(contains_bengali('দাঁত ফোকলা'))
        self.assertFalse(contains_bengali('A Bengali poem'))


class BengaliOcrGroupingTests(unittest.TestCase):
    def test_groups_fragments_on_same_line_and_ignores_low_confidence_noise(self):
        results = [
            ([[10, 10], [38, 10], [38, 24], [10, 24]], 'কলম', 0.9),
            ([[42, 11], [115, 11], [115, 24], [42, 24]], 'খুঁজে পাচ্ছে না, তো', 0.8),
            ([[12, 42], [64, 42], [64, 56], [12, 56]], 'আমি তার কী জানি!', 0.9),
            ([[10, 72], [70, 72], [70, 84], [10, 84]], 'noise', 0.1),
        ]

        self.assertEqual(
            _group_ocr_lines(results),
            ['কলম খুঁজে পাচ্ছে না, তো', 'আমি তার কী জানি!'],
        )

    def test_text_bounds_use_confident_bengali_words_and_add_safe_padding(self):
        results = [
            ([[20, 30], [60, 30], [60, 50], [20, 50]], 'কবিতা', 0.9),
            ([[900, 800], [950, 800], [950, 820], [900, 820]], 'noise', 0.9),
            ([[100, 100], [150, 100], [150, 120], [100, 120]], 'লাইন', 0.1),
        ]

        self.assertEqual(
            _bengali_text_bounds(results, (1000, 1000)),
            (8, 18, 72, 62),
        )


class BengaliProcessorTests(unittest.IsolatedAsyncioTestCase):
    async def test_labels_machine_translation_as_unverified(self):
        image = 'data:image/png;base64,YWJj'
        with patch(
            'components.bengali._read_and_translate',
            return_value=(['বাংলা লাইন'], ['unreliable translation']),
        ):
            result = await BengaliProcessor().enrich([image], 'বাংলা text detected')

        self.assertIn('Unverified local Bengali-to-English machine translations', result)
        self.assertIn('Do not treat a nonsensical translation as meaning', result)


if __name__ == '__main__':
    unittest.main()
