import json
import unittest
from html.parser import HTMLParser
from pathlib import Path


SITE = Path(__file__).resolve().parents[1] / "site"


class SiteLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.targets = []
        self.column_headers = {}
        self.table_id = None
        self.in_column_header = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.table_id = attrs.get("id")
            self.column_headers[self.table_id] = []
        if tag == "th" and attrs.get("scope") == "col":
            self.in_column_header = True
            self.column_headers[self.table_id].append("")
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag in {"a", "link", "script"}:
            target = attrs.get("src" if tag == "script" else "href")
            if target and "://" not in target:
                self.targets.append(target)

    def handle_data(self, data):
        if self.in_column_header:
            self.column_headers[self.table_id][-1] += data

    def handle_endtag(self, tag):
        if tag == "th":
            self.in_column_header = False
        if tag == "table":
            self.table_id = None


class ContestSiteTests(unittest.TestCase):
    def test_leaderboard_has_separate_tier_and_reference_tables(self):
        page = SiteLinks()
        page.feed((SITE / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(page.column_headers, {
            "tier-table": ["Method", "10k", "100k", "Full DB (~1.13M files)", "Cost"],
            "reference-table": ["Method", "Result", "Run"],
        })

    def test_unpublished_tier_scores_and_costs_are_not_populated(self):
        data = json.loads((SITE / "leaderboard.json").read_text(encoding="utf-8"))
        self.assertEqual([row["method"] for row in data["methods"]], [
            "Do nothing", "Rules", "Rules + model (one pass)", "Rules + model (fixed budget)",
        ])
        for row in data["methods"]:
            with self.subTest(method=row["method"]):
                self.assertEqual(row["scores"], {"10k": None, "100k": None, "full": None})
                self.assertIsNone(row["cost"])

    def test_local_navigation_and_assets(self):
        links = SiteLinks()
        links.feed((SITE / "index.html").read_text(encoding="utf-8"))
        for target in links.targets:
            with self.subTest(target=target):
                if target.startswith("#"):
                    self.assertIn(target[1:], links.ids)
                else:
                    self.assertTrue((SITE / target).exists())

    def test_reference_scores_include_scope_and_provenance(self):
        data = json.loads((SITE / "leaderboard.json").read_text(encoding="utf-8"))
        rows = data["referenceRuns"]
        self.assertEqual([
            (row["method"], row.get("passed"), row.get("total"), row.get("percent")) for row in rows
        ], [
            ("Rules", 116, 179, round(116 / 179 * 100, 1)),
            ("Rules", 160, 190, None),
            ("Rules + model", 170, 190, 89),
            ("Lean Upgrader · Shard 2", None, None, 98.2),
            ("Lean Upgrader · Shard 3", None, None, 98.8),
        ])
        self.assertIn("8 candidates each on 25 residual files", rows[2]["scope"])
        for reference in rows:
            with self.subTest(method=reference["method"], scope=reference["scope"]):
                self.assertTrue(reference["scope"])
                if reference["method"].startswith("Lean Upgrader"):
                    self.assertNotIn("source", reference)
                    self.assertEqual(reference["scope"], "Formalpedia corpus run")
                else:
                    self.assertTrue(reference["source"].startswith(
                        "https://github.com/marwahaha/universal-lean-adapter/"
                    ))

    def test_site_files_do_not_use_private_devin_links(self):
        for path in SITE.rglob("*"):
            if path.is_file():
                with self.subTest(path=path.relative_to(SITE)):
                    self.assertNotIn(b"devin.ai", path.read_bytes().lower())
