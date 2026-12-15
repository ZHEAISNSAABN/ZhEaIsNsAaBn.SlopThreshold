import unittest
from decimal import Decimal

from quickstart_example.pricing import total_with_tax


class TotalWithTaxTests(unittest.TestCase):
    def test_adds_tax_and_rounds_to_cents(self) -> None:
        self.assertEqual(total_with_tax(Decimal("10.00"), Decimal("0.20")), Decimal("12.00"))

    def test_rejects_negative_subtotal(self) -> None:
        with self.assertRaises(ValueError):
            total_with_tax(Decimal("-1"), Decimal("0.20"))


if __name__ == "__main__":
    unittest.main()
