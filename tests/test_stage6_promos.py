import pathlib
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "python"))
import promos  # noqa: E402


def _make_xml(promos_xml):
    return ET.fromstring(f"<Root>{promos_xml}</Root>")


class TestPromosFiltering(unittest.TestCase):
    def test_skips_coupon_club_basket_and_days_by_default(self):
        xml = _make_xml("""
        <Promotion>
          <PromotionDescription>2 ב-10</PromotionDescription>
          <PromotionStartDate>2026-12-01</PromotionStartDate>
          <PromotionEndDate>2026-12-31</PromotionEndDate>
          <MinQty>2</MinQty><DiscountedPrice>10</DiscountedPrice>
          <PromotionItems><Item><ItemCode>7290000000018</ItemCode></Item></PromotionItems>
        </Promotion>
        <Promotion>
          <PromotionDescription>מבצע לחברי מועדון</PromotionDescription>
          <PromotionStartDate>2026-12-01</PromotionStartDate>
          <PromotionEndDate>2026-12-31</PromotionEndDate>
          <ClubID>1</ClubID>
          <PromotionItems><Item><ItemCode>7290000000025</ItemCode></Item></PromotionItems>
        </Promotion>
        <Promotion>
          <PromotionDescription>קופון אסם 5 שח</PromotionDescription>
          <PromotionStartDate>2026-12-01</PromotionStartDate>
          <PromotionEndDate>2026-12-31</PromotionEndDate>
          <PromotionItems><Item><ItemCode>7290000000032</ItemCode></Item></PromotionItems>
        </Promotion>
        <Promotion>
          <PromotionDescription>הנחה מיוחדת</PromotionDescription>
          <PromotionStartDate>2026-12-01</PromotionStartDate>
          <PromotionEndDate>2026-12-31</PromotionEndDate>
          <AdditionalRestrictions><AdditionalIsCoupon>1</AdditionalIsCoupon></AdditionalRestrictions>
          <PromotionItems><Item><ItemCode>7290000000049</ItemCode></Item></PromotionItems>
        </Promotion>
        <Promotion>
          <PromotionDescription>קניה מעל 100 שח</PromotionDescription>
          <PromotionStartDate>2026-12-01</PromotionStartDate>
          <PromotionEndDate>2026-12-31</PromotionEndDate>
          <PromotionItems><Item><ItemCode>7290000000056</ItemCode></Item></PromotionItems>
        </Promotion>
        <Promotion>
          <PromotionDescription>מבצע סוף שבוע</PromotionDescription>
          <PromotionStartDate>2026-12-01</PromotionStartDate>
          <PromotionEndDate>2026-12-31</PromotionEndDate>
          <PromotionDays>1,2</PromotionDays>
          <PromotionItems><Item><ItemCode>7290000000063</ItemCode></Item></PromotionItems>
        </Promotion>
        """)
        kept = promos.parse(xml, "2026-12-17")
        self.assertEqual([g for g, _ in kept], ["07290000000018"])

        kept_all = promos.parse(xml, "2026-12-17", include_conditional=True)
        # Coupons with no numeric discount/price are still dropped even with include_conditional=True
        self.assertEqual(len(kept_all), 5)
        self.assertNotIn("07290000000049", [g for g, _ in kept_all])

    def test_skips_oversized_promo_list(self):
        items = "".join(f"<Item><ItemCode>{7290000000000 + i}</ItemCode></Item>" for i in range(promos.MAX_ITEMS_PER_PROMO + 1))
        xml = _make_xml(f"""
        <Promotion>
          <PromotionDescription>הנחה כללית</PromotionDescription>
          <PromotionStartDate>2026-12-01</PromotionStartDate>
          <PromotionEndDate>2026-12-31</PromotionEndDate>
          <PromotionItems>{items}</PromotionItems>
        </Promotion>
        """)
        self.assertEqual(promos.parse(xml, "2026-12-17"), [])

    def test_preserves_conds_when_unit_not_cheaper(self):
        xml = _make_xml("""
        <Promotion>
          <PromotionDescription>קופון 2 ב-20</PromotionDescription>
          <PromotionStartDate>2026-12-01</PromotionStartDate>
          <PromotionEndDate>2026-12-31</PromotionEndDate>
          <MinQty>2</MinQty><DiscountedPrice>20</DiscountedPrice>
          <PromotionItems><Item><ItemCode>7290000000018</ItemCode></Item></PromotionItems>
        </Promotion>
        """)
        res = promos.build("test", xml, "2026-12-17", {"07290000000018": 900}, include_conditional=True)
        self.assertIn("c", res["07290000000018"][0])
        self.assertNotIn("u", res["07290000000018"][0])


if __name__ == "__main__":
    unittest.main()
