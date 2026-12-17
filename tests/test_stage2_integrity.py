import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))

import build_db
import build_seo
import catalog


class Stage2CatalogHashTests(unittest.TestCase):
    def test_health_rating_dropped_when_ingredients_change(self):
        rows = {}
        old_rec = {"t": "שיבולת שועל, מים", "i": ["שיבולת שועל", "מים"], "l": "he", "s": "off"}
        old_rec["h"] = 8
        old_rec["hr"] = "על בסיס שיבולת שועל"
        old_rec["h_src"] = catalog.ingredients_hash(old_rec)
        rows[catalog.key("7290003126958")] = [catalog.key("7290003126958"), "ריבת חלב", "", old_rec]

        new_rec = {"t": "חלב, סוכר", "i": ["חלב", "סוכר"], "l": "he", "s": "manual"}
        catalog.set_ing(rows, "7290003126958", "ריבת חלב", new_rec)
        updated = rows[catalog.key("7290003126958")][3]
        self.assertNotIn("h", updated)
        self.assertNotIn("hr", updated)
        self.assertNotIn("h_src", updated)

    def test_health_rating_kept_when_ingredients_match(self):
        rows = {}
        old_rec = {"t": "חלב, מלח", "i": ["חלב", "מלח"], "l": "he", "s": "off"}
        old_rec["h"] = 7
        old_rec["hr"] = "רכיבים בסיסיים"
        old_rec["h_src"] = catalog.ingredients_hash(old_rec)
        rows[catalog.key("7290003126958")] = [catalog.key("7290003126958"), "גבינה", "", old_rec]

        same_rec = {"t": "חלב (98%), מלח (2%)", "i": ["חלב", "מלח"], "l": "he", "s": "manual"}
        catalog.set_ing(rows, "7290003126958", "גבינה", same_rec)
        updated = rows[catalog.key("7290003126958")][3]
        self.assertEqual(updated["h"], 7)
        self.assertEqual(updated["hr"], "רכיבים בסיסיים")


class Stage2SeoSafetyTests(unittest.TestCase):
    def test_safe_json_ld_escapes_script_close(self):
        out = build_seo._safe_json_ld({"name": "</script><script>alert(1)</script>"})
        self.assertNotIn("</script>", out)
        self.assertIn(r"<\/script>", out)
        parsed = json.loads(out)
        self.assertEqual(parsed["name"], "</script><script>alert(1)</script>")


class Stage2BuildDbAtomicityTests(unittest.TestCase):
    def test_existing_db_preserved_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            data_dir.mkdir()
            live_db = data_dir / "prices.db"
            live_db.write_bytes(b"GOOD_OLD_DB")
            (data_dir / "sources.json").write_text(
                json.dumps([{"glob": "missing/*.xml", "chain": "x", "store_id": "1", "name": "n", "address": "", "city": ""}]),
                encoding="utf-8",
            )
            with patch.object(build_db, "ROOT", root):
                with self.assertRaises(RuntimeError):
                    build_db.main()
            self.assertEqual(live_db.read_bytes(), b"GOOD_OLD_DB")
            self.assertFalse((data_dir / "prices.db.tmp").exists())


if __name__ == "__main__":
    unittest.main()
