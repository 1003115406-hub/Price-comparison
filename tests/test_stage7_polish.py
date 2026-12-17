import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "python"))
import promos  # noqa: E402


class TestPromoDescClean(unittest.TestCase):
    def test_currency_and_internal_codes(self):
        self.assertEqual(promos.clean_promo_desc('100 ש - קופון ח"ע אסם סדרת 91344'), '100 ₪ - קופון אסם')
        self.assertEqual(promos.clean_promo_desc('25 ש"ח הנחה'), '25 ₪ הנחה')
        self.assertEqual(promos.clean_promo_desc('12 שח'), '12 ₪')
        self.assertEqual(promos.clean_promo_desc('2ב10'), '2 ב-10')
        self.assertEqual(promos.clean_promo_desc('30% הנחה'), '30% הנחה')


if __name__ == "__main__":
    unittest.main()
