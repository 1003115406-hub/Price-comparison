import unittest
from unittest.mock import patch

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import matrixcatalog_fetch as mc

CHAIN = "7290661400001"
SUBCHAIN = "7290661400001001"
BRANCH = "7290661400001001263"


def option(value, label, selected=False):
    marker = " selected" if selected else ""
    return f'<option value="{value}"{marker}>{label}</option>'


def select(name, options, onchange=""):
    return f'<select id="MainContent_{name}" name="ctl00$MainContent${name}" onchange="{onchange}">{options}</select>'


def page(stage):
    chain_options = option("-1", "הכל") + option(CHAIN, "מחסני השוק", stage > 0)
    sub_options = option("-1", "הכל")
    if stage >= 1:
        sub_options += option(SUBCHAIN, "מחסני השוק", stage > 1)
    branch_options = option("-1", "הכל")
    if stage >= 2:
        branch_options += option(BRANCH, "263 בנימין נתניה")
    ftypes = "".join(option(v, label, v == "pricefull") for v, label in [
        ("all", "הכל"), ("pricefull", "מחירים מלא"), ("promofull", "מבצעים מלא")
    ])
    return (
        f'<form><input type="hidden" name="__VIEWSTATE" value="stage{stage}">'
        + select("chain", chain_options, "javascript:setTimeout('__doPostBack(\\'ctl00$MainContent$chain\\', \\'\\')', 0)")
        + select("subChain", sub_options, "javascript:setTimeout('__doPostBack(\\'ctl00$MainContent$subChain\\', \\'\\')', 0)")
        + select("branch", branch_options)
        + select("fileType", ftypes)
        + '<input type="submit" id="MainContent_btnSearch" name="ctl00$MainContent$btnSearch" value="חפש"></form>'
    )


class MatrixCatalogWebFormsTests(unittest.TestCase):
    def _run_flow(self, file_type):
        result_page = '<a href="/files/' + file_type + '-7290661400001-263-20261214-060000.xml.gz">download</a>'
        calls = []

        def fake_fetch(_opener, url, data=None, **kwargs):
            calls.append((url, dict(data or {})))
            if data is None:
                return page(0).encode(), url
            target = data.get("__EVENTTARGET")
            if target == "ctl00$MainContent$chain":
                return page(1).encode(), url
            if target == "ctl00$MainContent$subChain":
                return page(2).encode(), url
            return result_page.encode(), url

        with patch.object(mc, "fetch_page", side_effect=fake_fetch):
            candidates, _ = mc._try_webforms(
                object(), "https://laibcatalog.co.il/NBCompetitionRegulations.aspx",
                "https://laibcatalog.co.il", "263", CHAIN, "מחסני השוק", file_type,
            )

        self.assertEqual(len(candidates), 1)
        chain_post = next(data for _, data in calls if data.get("__EVENTTARGET") == "ctl00$MainContent$chain")
        sub_post = next(data for _, data in calls if data.get("__EVENTTARGET") == "ctl00$MainContent$subChain")
        search_post = calls[-1][1]
        self.assertEqual(chain_post["ctl00$MainContent$chain"], CHAIN)
        self.assertEqual(sub_post["ctl00$MainContent$subChain"], SUBCHAIN)
        self.assertEqual(search_post["ctl00$MainContent$branch"], BRANCH)
        self.assertEqual(search_post["ctl00$MainContent$fileType"], file_type.lower())

    def test_pricefull_selects_exact_branch(self):
        self._run_flow("PriceFull")

    def test_promofull_selects_exact_branch(self):
        self._run_flow("PromoFull")

    def test_does_not_choose_a_different_branch(self):
        options = [(CHAIN + "001055", "055 ח. כהן"), (CHAIN + "001263", "263 בנימין נתניה")]
        self.assertEqual(mc.pick_branch_option(options, "263", CHAIN), CHAIN + "001263")
        self.assertIsNone(mc.pick_branch_option(options, "999", CHAIN))


if __name__ == "__main__":
    unittest.main()
