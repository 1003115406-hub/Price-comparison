import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))

# promos.py only needs these helpers for non-MatrixCatalog sources.
rl_stub = types.ModuleType("ramilevy_fetch")
rl_stub.USER = "test-user"
rl_stub.PASSWORD = ""
rl_stub.BASE = "https://example.invalid"
rl_stub.request = lambda *args, **kwargs: b""
rl_stub.csrf = lambda page: ""
rl_stub.stamp = lambda name, store: ""
sys.modules.setdefault("ramilevy_fetch", rl_stub)

import promos


class PromotionStatusTests(unittest.TestCase):
    def test_status_records_success_failure_and_skip(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "promos"
            out.mkdir()
            old_file = out / "sample-2.json"
            old_file.write_text('{"old":true}', encoding="utf-8")
            summary = Path(tmp) / "step-summary.md"

            def fetch(store):
                inner = "1" if store == "1" else "wrong"
                return f"PromoFull-{store}.xml", f"<Root><StoreID>{inner}</StoreID></Root>".encode()

            with patch.object(promos, "STORES", {
                "sample-1": ("fake", "1"),
                "sample-2": ("fake", "2"),
                "sample-3": ("fake", "3"),
            }), patch.object(promos, "FETCH", {"fake": fetch}), \
                 patch.object(promos, "shelf_prices", side_effect=[{"123": 100}, {"123": 100}, None]), \
                 patch.object(promos, "OUT", out), patch.object(promos, "today_il", return_value="2026-12-14"), \
                 patch.object(sys, "argv", ["promos.py"]), patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                promos.main()

            status = json.loads((out / "status.json").read_text(encoding="utf-8"))
            self.assertEqual((status["updated"], status["failed"], status["skipped"], status["total"]), (1, 1, 1, 3))
            self.assertEqual(status["stores"]["sample-1"]["status"], "updated")
            self.assertEqual(status["stores"]["sample-2"]["status"], "failed_previous_file_kept")
            self.assertEqual(status["stores"]["sample-3"]["status"], "skipped_no_price_file")
            self.assertEqual(old_file.read_text(encoding="utf-8"), '{"old":true}')
            self.assertIn("נכשלו", summary.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
