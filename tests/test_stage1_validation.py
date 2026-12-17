import gzip
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))

import load_portal_file
import normalize
import quality


class Stage1NormalizeTests(unittest.TestCase):
    def test_thousands_separator_before_decimal_comma(self):
        self.assertEqual(normalize.size_from_name("קמח 1,000 גרם"), ("g", 1000.0, 1, 1000.0))
        self.assertEqual(normalize.size_from_name("שמן זית 1,250 מ\"ל"), ("ml", 1250.0, 1, 1250.0))
        self.assertEqual(normalize._num("1,000"), 1000)
        self.assertEqual(normalize._num("1,5"), 1.5)

    def test_nutrition_before_and_after_unit_ignored(self):
        self.assertEqual(
            normalize.size_from_name("משקה גו 27 גרם חלבון 340 מ\"ל"),
            ("ml", 340.0, 1, 340.0),
        )
        self.assertEqual(
            normalize.size_from_name("יוגורט חלבון 20 גרם 150 גרם"),
            ("g", 150.0, 1, 150.0),
        )
        self.assertEqual(
            normalize.size_from_name("משקה גו חלבון 27 גרם 340 מ\"ל"),
            ("ml", 340.0, 1, 340.0),
        )
        self.assertEqual(
            normalize.size_from_name("יוגורט 20 גרם חלבון 150 גרם"),
            ("g", 150.0, 1, 150.0),
        )

    def test_verbal_multipacks(self):
        self.assertEqual(
            normalize.size_from_name("שישיית מים נביעות 1.5 ליטר"),
            ("ml", 1500.0, 6, 9000.0),
        )
        self.assertEqual(
            normalize.size_from_name("שמיניית קוקה קולה 330 מ\"ל"),
            ("ml", 330.0, 8, 2640.0),
        )

    def test_gtin_check_digit(self):
        self.assertTrue(normalize.is_valid_gtin("7290003126958"))
        self.assertFalse(normalize.is_valid_gtin("7290003126950"))
        self.assertFalse(normalize.is_valid_gtin("12345"))

    def test_unit_price_per_base(self):
        up = normalize.unit_price_per_base(990, {"f": "g", "z": 340})
        self.assertIsNotNone(up)
        self.assertAlmostEqual(up[0], 291.176, places=2)
        self.assertEqual(up[1], "ל-100 גרם")


class Stage1QualityTests(unittest.TestCase):
    def test_absurd_unit_price_is_flagged(self):
        stores = [{"id": 1, "chain": "rami-levy", "store_id": "039", "file_date": "17.12.2026"}]
        grouped = {
            "07290003126958": [
                "07290003126958",
                "קרמיסימו",
                "",
                {"1": 1902},
                {"1": {"f": "g", "z": 1}},
            ]
        }
        rep = quality.build_report(stores, grouped, {"produce_groups_merged": 10})
        self.assertEqual(rep["stores"][0]["bad_unit_prices"], 1)
        self.assertTrue(any("absurd unit price" in w for w in rep["warnings"]))

    def test_cross_branch_size_disagreement_is_warned(self):
        stores = [
            {"id": 1, "chain": "rami-levy", "store_id": "039", "file_date": "17.12.2026"},
            {"id": 2, "chain": "shufersal", "store_id": "334", "file_date": "17.12.2026"},
        ]
        grouped = {
            "07290003126958": [
                "07290003126958",
                "מים",
                "",
                {"1": 1190, "2": 1190},
                {"1": {"f": "ml", "z": 1500}, "2": {"f": "ml", "z": 9000}},
            ]
        }
        rep = quality.build_report(stores, grouped, {"produce_groups_merged": 10})
        self.assertEqual(rep["size_disagreements"], 1)
        self.assertTrue(any("cross-branch size ratio" in w for w in rep["warnings"]))


class Stage1LoaderTests(unittest.TestCase):
    def test_store_id_mismatch_stops_import(self):
        xml = """<?xml version="1.0" encoding="utf-8"?>
<Root><StoreID>999</StoreID><Items>
<Item><ItemCode>7290003126958</ItemCode><ItemName>חלב</ItemName><ItemPrice>6.90</ItemPrice></Item>
</Items></Root>"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.xml"
            db = Path(tmp) / "prices.db"
            p.write_text(xml, encoding="utf-8")
            argv = ["load_portal_file.py", str(p), "--chain", "city-market", "--store-id", "029", "--db", str(db)]
            with patch.object(sys, "argv", argv):
                with self.assertRaises(SystemExit):
                    load_portal_file.main()

    def test_decompression_limit_rejects_oversized_gz(self):
        xml = b"<Root>" + (b"a" * 2048) + b"</Root>"
        gz = gzip.compress(xml)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.gz"
            p.write_bytes(gz)
            with patch.object(load_portal_file, "MAX_UNCOMPRESSED_BYTES", 512):
                with self.assertRaises(ValueError):
                    load_portal_file.read_xml(p)

    def test_decompression_limit_rejects_oversized_zip(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("PriceFull.xml", b"<Root>" + (b"a" * 2048) + b"</Root>")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.zip"
            p.write_bytes(buf.getvalue())
            with patch.object(load_portal_file, "MAX_UNCOMPRESSED_BYTES", 512):
                with self.assertRaises(ValueError):
                    load_portal_file.read_xml(p)


if __name__ == "__main__":
    unittest.main()
