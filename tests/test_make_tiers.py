import hashlib
import json
import unittest
from pathlib import Path

from scripts.make_tiers import tier_splits


PUBLISHED = Path(__file__).resolve().parents[1] / "benchmarks" / "tiers"


class TierManifestTests(unittest.TestCase):
    def test_splits_are_nested_disjoint_and_deterministic(self):
        paths = [f"Theorems/Proof{i}.lean".encode() for i in range(100_003)]
        seed = bytes(range(32))
        splits = list(tier_splits(paths, seed))
        self.assertEqual(splits, list(tier_splits(reversed(paths), seed)))
        self.assertEqual([name for name, _, _ in splits], ["1k", "10k", "100k", "full"])
        self.assertEqual([len(dev) + len(test) for _, dev, test in splits], [1_000, 10_000, 100_000, 100_003])
        for _, dev, test in splits:
            self.assertTrue(set(dev).isdisjoint(test))
            self.assertEqual(len(dev), (len(dev) + len(test)) // 5)
        for (_, dev, test), (_, next_dev, next_test) in zip(splits, splits[1:]):
            self.assertLessEqual(set(dev), set(next_dev))
            self.assertLess(set(test), set(next_test))

    def test_published_artifacts_match_commitments_and_keep_test_lists_private(self):
        summary = json.loads((PUBLISHED / "summary.json").read_text(encoding="utf-8"))
        expected_files = {"summary.json"}
        previous = set()
        for name, tier in summary["tiers"].items():
            with self.subTest(tier=name):
                dev, test = tier["dev"], tier["test"]
                self.assertEqual(dev["count"] + test["count"], tier["total"])
                self.assertEqual(dev["count"], tier["total"] // 5)
                self.assertEqual(set(test), {"count", "sha256"})
                self.assertRegex(test["sha256"], r"^[0-9a-f]{64}$")
                if name == "full":
                    self.assertEqual(set(dev), {"count", "sha256"})
                else:
                    expected_files.add(dev["file"])
                    content = (PUBLISHED / dev["file"]).read_bytes()
                    paths = content.splitlines()
                    self.assertEqual(paths, sorted(set(paths)))
                    self.assertEqual(len(paths), dev["count"])
                    self.assertEqual(hashlib.sha256(content).hexdigest(), dev["sha256"])
                    self.assertLess(previous, set(paths))
                    previous = set(paths)
        self.assertEqual({path.name for path in PUBLISHED.iterdir()}, expected_files)
