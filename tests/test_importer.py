import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
import load_portal_file


class ProductKeyTests(unittest.TestCase):
    def test_standard_gtin_is_canonicalized(self):
        self.assertEqual(load_portal_file.product_key("7290003126958", "עוגיות", "city-market", "029"), "07290003126958")

    def test_barcode_embedded_in_item_name_is_recovered(self):
        self.assertEqual(load_portal_file.product_key("7", "~7290003126958", "city-market", "029"), "07290003126958")

    def test_short_internal_code_is_scoped_to_its_branch(self):
        self.assertEqual(load_portal_file.product_key("100", "עגבניה", "rami-levy", "039"), "LOCAL:rami-levy:039:100")
        self.assertNotEqual(load_portal_file.product_key("100", "עגבניה", "rami-levy", "039"), load_portal_file.product_key("100", "עגבניה", "city-market", "029"))

    def test_missing_code_or_name_is_not_imported(self):
        self.assertIsNone(load_portal_file.product_key("", "עגבניה", "rami-levy", "039"))
        self.assertEqual(load_portal_file.product_key("8", "~7290003126958x", "city-market", "029"), "LOCAL:city-market:029:8")

    def test_import_keeps_local_products_and_recovers_embedded_barcode(self):
        xml = """<?xml version="1.0" encoding="utf-8"?>
<Root><StoreID>029</StoreID><Items>
<Item><ItemCode>7290003126958</ItemCode><ItemName>עוגיות ברקוד</ItemName><ItemPrice>13.90</ItemPrice></Item>
<Item><ItemCode>7</ItemCode><ItemName>~7290003072804</ItemName><ItemPrice>18.90</ItemPrice></Item>
<Item><ItemCode>100</ItemCode><ItemName>עגבניה</ItemName><ItemPrice>8.90</ItemPrice></Item>
<Item><ItemCode>101</ItemCode><ItemName>שקיל כללי</ItemName><ItemPrice>0.00</ItemPrice></Item>
<Item><ItemCode>102</ItemCode><ItemName></ItemName><ItemPrice>3.90</ItemPrice></Item>
</Items></Root>"""
        with tempfile.TemporaryDirectory() as tmp:
            xml_path = Path(tmp) / "sample.xml"
            db_path = Path(tmp) / "prices.db"
            xml_path.write_text(xml, encoding="utf-8")
            argv = ["load_portal_file.py", str(xml_path), "--chain", "city-market", "--store-id", "029", "--db", str(db_path)]
            with patch.object(sys, "argv", argv):
                load_portal_file.main()
            db = sqlite3.connect(db_path)
            rows = db.execute("SELECT gtin, name FROM products ORDER BY gtin").fetchall()
            prices = db.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
            db.close()
        self.assertEqual(prices, 3)
        ids = {r[0] for r in rows}
        self.assertIn("07290003126958", ids)
        self.assertIn("07290003072804", ids)
        self.assertIn("LOCAL:city-market:029:100", ids)
        self.assertNotIn("LOCAL:city-market:029:101", ids)
        self.assertNotIn("LOCAL:city-market:029:102", ids)


if __name__ == "__main__":
    unittest.main()
