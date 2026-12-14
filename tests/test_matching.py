import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
import matching
import normalize
import quality


def row(g, name, prices_infos):
    return [g, name, "", {pk: p for pk, (p, _) in prices_infos.items()}, {pk: dict(i) for pk, (_, i) in prices_infos.items()}]


KG = {"q": 1, "u": 'ק"ג', "f": "g", "z": 1000, "w": 1}


class ProduceMatchTests(unittest.TestCase):
    def test_same_fruit_with_different_local_codes_becomes_one_product(self):
        g = {
            "LOCAL:carrefour:407:1556": row("LOCAL:carrefour:407:1556", "בננה מובחרת", {"1": (1090, KG)}),
            "LOCAL:freshmarket:022:999949": row("LOCAL:freshmarket:022:999949", "בננה", {"2": (990, {"q": 1, "w": 1})}),
            "LOCAL:netiv-hachesed:042:438": row("LOCAL:netiv-hachesed:042:438", "בננה", {"3": (890, KG)}),
            "07290000964775": row("07290000964775", "בננה", {"4": (1090, KG)}),
        }
        rep = {}
        self.assertEqual(matching.merge_weighted_produce(g, rep), 1)
        self.assertEqual(list(g), ["LOCAL:produce:בננה"])
        self.assertEqual(g["LOCAL:produce:בננה"][3], {"1": 1090, "2": 990, "3": 890, "4": 1090})

    def test_singular_and_plural_produce_names_merge(self):
        g = {
            "LOCAL:a:1:1": row("LOCAL:a:1:1", "בננה", {"1": (990, KG)}),
            "LOCAL:b:2:1": row("LOCAL:b:2:1", "בננות", {"2": (1090, KG)}),
        }
        self.assertEqual(matching.merge_weighted_produce(g, {}), 1)

    def test_organic_or_frozen_variants_stay_separate(self):
        g = {
            "LOCAL:a:1:1": row("LOCAL:a:1:1", "פילה סלמון", {"1": (8900, KG)}),
            "LOCAL:b:2:1": row("LOCAL:b:2:1", "פילה סלמון קפוא", {"2": (6900, KG)}),
        }
        self.assertEqual(matching.merge_weighted_produce(g, {}), 0)
        self.assertEqual(len(g), 2)

    def test_store_with_two_rows_of_the_same_name_is_not_guessed(self):
        g = {
            "LOCAL:a:1:1": row("LOCAL:a:1:1", "גזר", {"1": (490, KG)}),
            "LOCAL:a:1:2": row("LOCAL:a:1:2", "גזר", {"1": (690, KG)}),
            "LOCAL:b:2:1": row("LOCAL:b:2:1", "גזר", {"2": (590, KG)}),
        }
        self.assertEqual(matching.merge_weighted_produce(g, {}), 0)

    def test_price_gap_too_large_is_not_merged_and_is_reported(self):
        g = {
            "LOCAL:a:1:1": row("LOCAL:a:1:1", "ענבים", {"1": (990, KG)}),
            "LOCAL:b:2:1": row("LOCAL:b:2:1", "ענבים", {"2": (2990, KG)}),
        }
        rep = {}
        self.assertEqual(matching.merge_weighted_produce(g, rep), 0)
        self.assertEqual(rep["produce_groups_skipped_total"], 1)

    def test_packaged_items_and_per_100g_are_never_merged(self):
        g = {
            "07290000000001": row("07290000000001", "בננה", {"1": (790, {"q": 100, "u": "גרם", "f": "g", "z": 100})}),
            "07290000000002": row("07290000000002", "בננה", {"2": (790, {"q": 100, "u": "גרם", "f": "g", "z": 100})}),
        }
        self.assertEqual(matching.merge_weighted_produce(g, {}), 0)


class UnitInferenceTests(unittest.TestCase):
    def test_unit_from_name_when_quantity_is_in_base_units(self):
        g = {"1": row("1", "ספרינג תות בננה 1.5 ליטר", {"1": (850, {"q": 1500, "p": 1, "m": "ליחידת מידה"})})}
        self.assertEqual(matching.infer_missing_units(g), 1)
        i = g["1"][4]["1"]
        self.assertEqual((i["f"], i["z"], i["u"]), ("ml", 1500, 'מ"ל'))

    def test_unit_from_per_liter_label(self):
        g = {"1": row("1", "משקה", {"1": (890, {"q": 1.5, "p": 593, "m": "לליטר"})})}
        matching.infer_missing_units(g)
        self.assertEqual((g["1"][4]["1"]["f"], g["1"][4]["1"]["z"]), ("ml", 1500))

    def test_unit_from_another_branch_with_same_barcode(self):
        g = {"1": row("1", "דניאלה", {"1": (420, {"q": 88}), "2": (450, {"q": 88, "u": "גרם", "f": "g", "z": 88})})}
        matching.infer_missing_units(g)
        self.assertEqual(g["1"][4]["1"]["f"], "g")

    def test_no_evidence_means_no_guess(self):
        g = {"1": row("1", "מוצר ללא גודל", {"1": (500, {"q": 7})})}
        self.assertEqual(matching.infer_missing_units(g), 0)
        self.assertNotIn("f", g["1"][4]["1"])


class NormalizeSizeTests(unittest.TestCase):
    def test_protein_grams_are_not_mistaken_for_package_weight(self):
        self.assertEqual(
            normalize.size_from_name('דנונה פרו 22 גר\' חלבון bowl בננה לל"ס 200 גרם'),
            ("g", 200.0, 1, 200.0),
        )
        self.assertIsNone(normalize.size_from_name("דנונה פרו 20 גר חלבון"))


class QualityGateTests(unittest.TestCase):
    stores = [{"id": 1, "chain": "x", "store_id": "1", "file_date": "13.12.2026"}]

    def test_truncated_download_is_an_error(self):
        g = {str(i): row(str(i), "p", {"1": (100, {})}) for i in range(10)}
        rep = quality.build_report(self.stores, g, {}, {"items": {"x-1": 100}, "coverage": {}, "produce": None})
        self.assertTrue(any("fell from" in e for e in rep["errors"]))

    def test_healthy_refresh_has_no_errors(self):
        g = {str(i): row(str(i), "p", {"1": (100, {"f": "g", "z": 100})}) for i in range(10)}
        rep = quality.build_report(self.stores, g, {"produce_groups_merged": 10}, {"items": {"x-1": 10}, "coverage": {"x-1": 1.0}, "produce": 10})
        self.assertEqual(rep["errors"], [])

    def test_produce_matcher_collapse_is_an_error(self):
        g = {"1": row("1", "p", {"1": (100, {"f": "g", "z": 1})})}
        rep = quality.build_report(self.stores, g, {"produce_groups_merged": 3}, {"items": {}, "coverage": {}, "produce": 500})
        self.assertTrue(any("produce matcher" in e for e in rep["errors"]))

    def test_single_bad_price_is_a_warning_but_many_are_errors(self):
        g = {str(i): row(str(i), "p", {"1": (0 if i < 1 else 100, {"f": "g", "z": 100})}) for i in range(1000)}
        rep = quality.build_report(self.stores, g, {}, None)
        self.assertEqual(rep["errors"], [])
        self.assertTrue(any("price <= 0" in w for w in rep["warnings"]))
        g = {str(i): row(str(i), "p", {"1": (0 if i < 100 else 100, {"f": "g", "z": 100})}) for i in range(1000)}
        self.assertTrue(quality.build_report(self.stores, g, {}, None)["errors"])




class RootPipelineFixTests(unittest.TestCase):
    def test_word_order_variants_in_weighted_produce_merge(self):
        g = {
            "LOCAL:a:1:1": row("LOCAL:a:1:1", "עגבניות שרי", {"1": (1290, KG)}),
            "LOCAL:b:2:1": row("LOCAL:b:2:1", "שרי עגבניה מובחרת", {"2": (1390, KG)}),
        }
        self.assertEqual(matching.merge_weighted_produce(g, {}), 1)

    def test_reconcile_step3_does_not_override_multi_branch_consensus(self):
        import export_static
        g = {
            "07290000000123": [
                "07290000000123",
                "חטיף 50 גרם",
                "אסם",
                {"1": 490, "2": 520},
                {
                    "1": {"q": 60, "u": "גרם", "f": "g", "z": 60},
                    "2": {"q": 60, "u": "גרם", "f": "g", "z": 60},
                },
            ]
        }
        export_static.reconcile_packs_and_units(g)
        self.assertEqual(g["07290000000123"][4]["1"]["z"], 60)
        self.assertEqual(g["07290000000123"][4]["2"]["z"], 60)

    def test_reconcile_step3_fixes_single_branch_outlier(self):
        import export_static
        g = {
            "07290000000124": [
                "07290000000124",
                "ביסקוויט 264 גרם",
                "אסם",
                {"1": 890, "2": 920},
                {
                    "1": {"q": 430, "u": "גרם", "f": "g", "z": 430},
                    "2": {"q": 264, "u": "גרם", "f": "g", "z": 264},
                },
            ]
        }
        export_static.reconcile_packs_and_units(g)
        self.assertEqual(g["07290000000124"][4]["1"]["z"], 264)

    def test_normalize_comma_decimal_and_clean_mfg(self):
        info = normalize.norm_info({"q": "1,5", "u": "ליטר", "p": 890, "m": "1 ליטר"})
        self.assertEqual((info["q"], info["f"], info["z"]), (1.5, "ml", 1500.0))
        self.assertEqual(normalize.clean_mfg("תנובה בע''מ\u200f"), 'תנובה בע"מ')


if __name__ == "__main__":
    unittest.main()
