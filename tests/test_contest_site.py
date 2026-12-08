import json
import shutil
import subprocess
import unittest
from html.parser import HTMLParser
from itertools import combinations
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
        self.selects = {}
        self.tier_options = []
        self.categories = []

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
        if tag == "select":
            self.selects[attrs.get("id")] = attrs.get("aria-label")
        if tag == "input" and attrs.get("name") == "tier":
            self.tier_options.append((attrs["value"], attrs.get("type"), "checked" in attrs))
        if "data-category" in attrs:
            self.categories.append((attrs["data-category"], self.in_column_header))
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
    def test_progress_line_is_below_the_table_and_has_a_public_feed(self):
        page = (SITE / "index.html").read_text(encoding="utf-8")
        self.assertLess(page.index("</table>"), page.index('id="eval-progress"'))
        data = json.loads((SITE / "leaderboard.json").read_text(encoding="utf-8"))
        self.assertEqual(data["progressSource"],
                         "https://raw.githubusercontent.com/marwahaha/universal-lean-adapter/"
                         "devin/1796672408-eval-progress-data/site/leaderboard.json")

    def test_leaderboard_uses_report_card_columns(self):
        page = SiteLinks()
        html = (SITE / "index.html").read_text(encoding="utf-8")
        page.feed(html)
        self.assertIn("Practice (not official): same export, compiled unchanged on target, "
                      "counting only files that compile on source", html)
        self.assertNotIn("Scroll table for more", html)
        self.assertEqual(page.column_headers, {
            "tier-table": [
                "Ruleset", "Definitions", "Theorem statements", "Proofs", "Compute",
                "Report", "LLM cost",
            ],
        })
        self.assertIn("tier-label", page.ids)
        self.assertEqual(page.categories, [("definitions", True), ("statements", True), ("proofs", True)])

    def test_tier_switch_options(self):
        page = SiteLinks()
        page.feed((SITE / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(page.tier_options, [
            ("1k", "radio", True), ("10k", "radio", False),
            ("100k", "radio", False), ("full", "radio", False),
        ])

    def test_tier_guidance_explains_hidden_files_once(self):
        page = (SITE / "index.html").read_text(encoding="utf-8")
        self.assertEqual(page.count("hidden files"), 1)
        self.assertIn("We use hidden files for official scores so the test is fair.", page)
        self.assertNotIn("summary.json", page)
        self.assertNotIn('id="tier-summary"', page)

    def test_pinned_small_practice_counts_belong_only_to_the_confirmed_baseline(self):
        upgrades = json.loads((SITE / "leaderboard.json").read_text(encoding="utf-8"))["upgrades"]
        actual = {
            (upgrade["id"], ruleset["name"]): ruleset["results"]["practice"]
            for upgrade in upgrades
            for ruleset in upgrade["rulesets"]
            if "practice" in ruleset["results"]
        }
        self.assertEqual(actual, {
            ("v4.33.1-v4.34.0", "Do nothing"): {"1k-dev": {
                "definitions": {"passed": 20, "total": 31},
                "statements": {"passed": 56, "total": 99},
                "proofs": {"passed": 35, "total": 70},
            }}
        })

    @unittest.skipUnless(shutil.which("node"), "requires Node.js to exercise the leaderboard")
    def test_practice_results_apply_to_the_published_source_even_without_build_progress(self):
        subprocess.run(["node", "-e", """
            const assert = require("node:assert/strict");
            const fs = require("node:fs");
            const vm = require("node:vm");
            const {upgrades} = require("./leaderboard.json");
            const node = () => ({
                children: [], append(...children) { this.children.push(...children); },
                removeAttribute() {}, setAttribute() {}, querySelector: lookup,
                querySelectorAll: () => [], replaceChildren() {},
            });
            const elements = new Map();
            function lookup(selector) {
                if (!elements.has(selector)) elements.set(selector, node());
                return elements.get(selector);
            }
            let rows;
            lookup("#tier-table tbody").replaceChildren = (...value) => { rows = value; };
            lookup("#leaderboard-results").querySelectorAll = () => [
                {dataset: {category: "definitions", label: "Definitions"}},
                {dataset: {category: "statements", label: "Theorem statements"}},
                {dataset: {category: "proofs", label: "Proofs"}},
            ];
            const context = vm.createContext({
                document: {querySelector: lookup, createElement: node},
                fetch: () => new Promise(() => {}),
            });
            vm.runInContext(fs.readFileSync("leaderboard.js", "utf8"), context);
            const {renderProgress, renderUpgrade} = context;
            renderUpgrade(upgrades[0], "1k");
            assert.equal(rows[0].children[3].children[2].textContent, "35/70 · practice");
            const footer = lookup("#eval-progress");
            renderProgress({tier: "1k-dev", version: "v4.35.0", stage: "Statements",
                done: 0, total: 100, updated_at: "2026-12-07T22:09:00Z"});
            assert.equal(footer.hidden, false);
            assert.match(footer.textContent, /Practice check: 0% complete/);
            renderProgress({compile_counts: {"1k-dev": {
                "v4.35.0": {definitions: {passed: 0, total: 31}, proofs: {passed: 63, total: 70}},
                "v4.34.0": {proofs: {passed: 0, total: 70}},
                "v4.34.1": {proofs: {passed: 35, total: 70}},
            }}});
            assert.equal(footer.hidden, true);
            renderProgress({tier: "1k-dev", version: "v4.35.0"});
            assert.equal(footer.hidden, true);
            for (const from of ["v4.33.1", "v4.34.0", "v4.34.1"]) {
                const upgrade = upgrades.find(pair => pair.from === from && pair.to === "v4.35.0");
                renderUpgrade(upgrade, "1k");
                assert.equal(rows.length, upgrade.rulesets.length, from);
                const baseline = rows[0].children;
                assert.equal(baseline[0].textContent, "Do nothing");
                assert.deepEqual(Array.from(baseline.slice(1), cell => cell.children[0].textContent),
                    ["Definitions", "Theorem statements", "Proofs", "Compute", "Report", "LLM cost"]);
                const expected = {
                    "v4.33.1": ["0%", "TBD", "90%", "63/70 · practice"],
                    "v4.34.0": ["TBD", "TBD", "TBD", undefined],
                    "v4.34.1": ["TBD", "TBD", "TBD", undefined],
                }[from];
                assert.deepEqual([baseline[1].children[1], baseline[2].children[1],
                    baseline[3].children[1], baseline[3].children[2]?.textContent], expected);
                assert.equal(rows[1].children[3].children[1], "TBD");
                renderUpgrade(upgrade, "10k");
                assert.equal(rows[0].children[3].children[1], "TBD");
            }
            const laterPair = upgrades.find(pair => pair.id === "v4.34.0-v4.34.1");
            renderUpgrade(laterPair, "1k");
            assert.deepEqual(Array.from(rows[0].children.slice(1, 4), cell => cell.children[1]),
                ["TBD", "TBD", "TBD"]);
            renderUpgrade(upgrades[0], "1k");
            assert.equal(rows[0].children[3].children[2].textContent, "35/70 · practice");
            for (const [tier, label] of Object.entries({
                "1k": "Small · 200 practice files", "10k": "Medium · 2,000 practice files",
                "100k": "Large · 20,000 practice files", full: "Full · 2,419,909 files",
            })) {
                renderUpgrade(upgrades[0], tier);
                assert.equal(lookup("#tier-label").textContent, label);
                assert.equal(lookup("#tier-manifest").hidden, tier === "full");
            }
        """], cwd=SITE, check=True)

    def test_upgrade_dropdown_and_data_shape(self):
        page = SiteLinks()
        page.feed((SITE / "index.html").read_text(encoding="utf-8"))
        self.assertEqual(page.selects, {"upgrade-select": "Lean upgrade"})
        self.assertIn("contest-rules", page.ids)
        data = json.loads((SITE / "leaderboard.json").read_text(encoding="utf-8"))
        upgrades = data["upgrades"]
        versions = ("v4.33.1", "v4.34.0", "v4.34.1", "v4.35.0")
        pairs = list(combinations(versions, 2))
        self.assertEqual([(upgrade["from"], upgrade["to"]) for upgrade in upgrades], pairs)
        ids = [upgrade["id"] for upgrade in upgrades]
        self.assertEqual(len(set(ids)), len(pairs))
        for index, upgrade in enumerate(upgrades):
            with self.subTest(upgrade=upgrade["id"]):
                source, target = pairs[index]
                self.assertEqual(upgrade["id"], f"{source}-{target}")
                pin = f"Use Lean and Mathlib {source} on the source and {target} on the target."
                self.assertIn(pin, upgrade["rules"])
                self.assertEqual(list(upgrade["tiers"]["entries"]), [tier for tier, *_ in page.tier_options])
                if index:
                    self.assertEqual(upgrade["rules"], [pin])
                if source != versions[0]:
                    self.assertIsNone(upgrade["tiers"]["summary"])
                    self.assertEqual(upgrade["tiers"]["entries"], {
                        tier: {"files": None, "manifest": None} for tier, *_ in page.tier_options
                    })
        upgrade = upgrades[0]
        self.assertTrue((SITE.parent / "rules" / upgrade["id"]).is_dir())
        summary = json.loads(TIER_SUMMARY.read_text(encoding="utf-8"))
        self.assertTrue(upgrade["tiers"]["summary"].endswith("/benchmarks/tiers/summary.json"))
        for name, tier in summary["tiers"].items():
            with self.subTest(tier=name):
                entry = upgrade["tiers"]["entries"][name]
                self.assertEqual(entry["files"], tier["total"])
                if "file" in tier["dev"]:
                    self.assertTrue(entry["manifest"].endswith(f"/benchmarks/tiers/{tier['dev']['file']}"))
                    manifest = (TIER_SUMMARY.parent / tier["dev"]["file"]).read_text().splitlines()
                    kinds = {"statements": "Theorems", "definitions": "Definitions", "proofs": "Solutions"}
                    self.assertEqual(entry["sample"], {
                        kind: sum(path.startswith(prefix + "/") for path in manifest)
                        for kind, prefix in kinds.items()
                    })
                    self.assertEqual(sum(entry["sample"].values()), tier["dev"]["count"])
                    self.assertGreater(entry["statementModules"], entry["sample"]["statements"])
                else:
                    self.assertIsNone(entry["manifest"])
                    self.assertEqual(set(entry["corpusCounts"]), {"definitions", "statements", "proofs"})
                    self.assertEqual(sum(entry["corpusCounts"].values()), tier["total"])

    def test_upgrades_from_original_export_share_practice_manifests(self):
        upgrades = json.loads((SITE / "leaderboard.json").read_text(encoding="utf-8"))["upgrades"]
        original = upgrades[0]["tiers"]
        for upgrade in upgrades[1:]:
            if upgrade["from"] == "v4.33.1":
                with self.subTest(upgrade=upgrade["id"]):
                    self.assertEqual(upgrade["tiers"]["summary"], original["summary"])
                    for tier in ("1k", "10k", "100k"):
                        self.assertEqual(upgrade["tiers"]["entries"][tier], original["entries"][tier])
                    self.assertEqual(upgrade["tiers"]["entries"]["full"], {"files": None, "manifest": None})

    def test_unpublished_tier_scores_and_costs_are_not_populated(self):
        data = json.loads((SITE / "leaderboard.json").read_text(encoding="utf-8"))
        for index, upgrade in enumerate(data["upgrades"]):
            with self.subTest(upgrade=upgrade["id"]):
                self.assert_unpublished_results(upgrade, has_pack=(index == 0))

    def assert_unpublished_results(self, upgrade, has_pack):
        self.assertEqual(upgrade["model"], {
            "name": "Goedel-Prover-V3",
            "url": "https://huggingface.co/PrincetonPLI/Goedel-Prover-V3",
            "status": "Round-1 training is queued.",
        })
        rulesets = upgrade["rulesets"]
        self.assertEqual([row["name"] for row in rulesets], [
            "Do nothing", "Renames + compiler fixers",
            "Goedel-Prover-V3 · one pass", "Goedel-Prover-V3 · fixed budget",
        ])
        self.assertEqual([row["budget"] for row in rulesets], [None, None, "one-pass", "fixed-budget"])
        self.assertIsNone(rulesets[0]["version"])
        if has_pack:
            self.assertRegex(rulesets[1]["version"], r"^[a-f0-9]{40}$")
        else:
            self.assertIsNone(rulesets[1]["version"])
        for row in rulesets:
            with self.subTest(ruleset=row["name"]):
                self.assertTrue(row["description"])
                self.assertEqual(row["uses_model"], row["budget"] is not None)
                if row["uses_model"]:
                    self.assertEqual(row["version"], rulesets[1]["version"])
                self.assertEqual(row["results"]["scores"], {
                    tier: {"definitions": None, "statements": None, "proofs": None}
                    for tier in ("1k", "10k", "100k", "full")
                })
                self.assertIsNone(row["results"]["compute"])
                self.assertIsNone(row["results"]["report"])
                self.assertIsNone(row["results"]["llmCost"])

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
        upgrade = data["upgrades"][0]
        self.assertNotIn("referenceRuns", upgrade)
        self.assertEqual(upgrade["notes"]["corpusRuns"], [
            {"shard": 2, "percent": 98.2},
            {"shard": 3, "percent": 98.8},
        ])
        for upgrade in data["upgrades"][1:]:
            self.assertEqual(upgrade["notes"]["corpusRuns"], [])

    def test_site_files_do_not_use_private_devin_links(self):
        for path in SITE.rglob("*"):
            if path.is_file():
                with self.subTest(path=path.relative_to(SITE)):
                    self.assertNotIn(b"devin.ai", path.read_bytes().lower())
