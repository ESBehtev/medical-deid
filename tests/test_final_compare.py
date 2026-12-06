import unittest

from modeling.baseline import Entity, redact
from modeling.final_compare import quality, redaction_map


class FinalComparisonTests(unittest.TestCase):
    def test_redaction_mapping_preserves_remaining_positions(self):
        source = "Имя: Иванов. Глюкоза 5,4."
        spans = [Entity(5, 11, "PERSON")]
        redacted, mapping = redaction_map(source, spans)
        self.assertEqual(redacted, redact(source, spans))
        for index, original in enumerate(mapping):
            if original is not None:
                self.assertEqual(redacted[index], source[original])
        masked = set(range(5, 11))
        counts = quality(source, source, spans, masked)
        self.assertEqual(counts["fully_hidden"], 1)
        self.assertEqual(counts["extra_hidden_chars"], 0)

    def test_ocr_loss_is_not_credited_as_successful_masking(self):
        reference = "Имя: Иванов. Глюкоза 5,4."
        transcript = reference.replace("Иванов", "Иван0в")
        counts = quality(
            reference, transcript, [Entity(5, 11, "PERSON")], set(range(5, 11))
        )
        self.assertEqual(counts["ocr_loss"], 1)
        self.assertEqual(counts["fully_hidden"], 0)
