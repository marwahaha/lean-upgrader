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
        self.column_headers = []
        self.in_column_header = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "th" and attrs.get("scope") == "col":
            self.in_column_header = True
            self.column_headers.append("")
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag in {"a", "link", "script"}:
            target = attrs.get("src" if tag == "script" else "href")
            if target and "://" not in target:
                self.targets.append(target)

    def handle_data(self, data):
        if self.in_column_header:
            self.column_headers[-1] += data

    def handle_endtag(self, tag):
        if tag == "th":
            self.in_column_header = False


class ContestSiteTests(unittest.TestCase):
    def test_leaderboard_uses_three_compact_columns(self):
        page = SiteLinks()
        page.feed((SITE / "index.html").read_text(encoding="utf-8"))
        self.assertEqual([label.strip() for label in page.column_headers], ["Method", "Score", "Source"])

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
        rows = {row["entry"]: row for group in data["groups"] for row in group["rows"]}
        self.assertIsNone(rows["Do nothing"]["reference"])
        for entry, expected in {
            "Rules": round(116 / 179 * 100, 1),
            "Rules + model": 89,
            "Lean Upgrader · Shard 2": 98.2,
            "Lean Upgrader · Shard 3": 98.8,
        }.items():
            with self.subTest(entry=entry):
                reference = rows[entry]["reference"]
                self.assertEqual(reference["percent"], expected)
                self.assertTrue(reference["scope"])
                if entry.startswith("Lean Upgrader"):
                    self.assertEqual(reference["source"], "Corpus run")
                else:
                    self.assertTrue(reference["source"].startswith(
                        "https://github.com/marwahaha/universal-lean-adapter/"
                    ))

    def test_site_files_do_not_use_private_devin_links(self):
        for path in SITE.rglob("*"):
            if path.is_file():
                with self.subTest(path=path.relative_to(SITE)):
                    self.assertNotIn(b"devin.ai", path.read_bytes().lower())
