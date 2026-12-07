import json
import unittest
from html.parser import HTMLParser
from pathlib import Path


SITE = Path(__file__).resolve().parents[1] / "site"
TIER_SUMMARY = SITE.parent / "benchmarks" / "tiers" / "summary.json"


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
    def test_leaderboard_uses_report_card_columns(self):
        page = SiteLinks()
        page.feed((SITE / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(page.column_headers, {
            "tier-table": [
                "Method", "1k", "10k", "100k", "Full DB", "Compute GPU-hours",
                "Report", "LLM cost tokens + $",
            ],
        })

    def test_unpublished_tier_scores_and_costs_are_not_populated(self):
        data = json.loads((SITE / "leaderboard.json").read_text(encoding="utf-8"))
        self.assertEqual([row["method"] for row in data["methods"]], [
            "Do nothing", "Rules", "Rules + model (one pass)", "Rules + model (fixed budget)",
        ])
        for row in data["methods"]:
            with self.subTest(method=row["method"]):
                self.assertEqual(row["scores"], {"1k": None, "10k": None, "100k": None, "full": None})
                self.assertIsNone(row["compute"])
                self.assertIsNone(row["report"])
                self.assertIsNone(row["llmCost"])
                self.assertEqual(row["usesLlm"], row["method"].startswith("Rules + model"))
        summary = json.loads(TIER_SUMMARY.read_text(encoding="utf-8"))
        self.assertEqual(data["fullDbFiles"], summary["tiers"]["full"]["total"])

    def test_local_navigation_and_assets(self):
        links = SiteLinks()
        links.feed((SITE / "index.html").read_text(encoding="utf-8"))
        for target in links.targets:
            with self.subTest(target=target):
                if target.startswith("#"):
                    self.assertIn(target[1:], links.ids)
                else:
                    self.assertTrue((SITE / target).exists())

    def test_only_unranked_corpus_runs_are_kept(self):
        data = json.loads((SITE / "leaderboard.json").read_text(encoding="utf-8"))
        self.assertNotIn("referenceRuns", data)
        self.assertEqual(data["corpusRuns"], [
            {"shard": 2, "percent": 98.2},
            {"shard": 3, "percent": 98.8},
        ])

    def test_site_files_do_not_use_private_devin_links(self):
        for path in SITE.rglob("*"):
            if path.is_file():
                with self.subTest(path=path.relative_to(SITE)):
                    self.assertNotIn(b"devin.ai", path.read_bytes().lower())
