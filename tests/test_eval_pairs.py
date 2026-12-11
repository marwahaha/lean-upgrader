import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import check_statements
import dag_build
import decl_imports
import disk_budget
import eval_pairs
import publish_eval_progress
import run_report_card


class EvalPairsTests(unittest.TestCase):
    def test_prepare_pauses_on_the_download_volume_not_the_report_volume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, out = root / "src", root / "out"
            mounted = src / "Theorems"
            mounted.mkdir(parents=True)
            out.mkdir()
            gib = disk_budget.GIB
            budget = disk_budget.DiskBudget(out, 100, root, 56)
            remaining = iter([99, 120])

            def disk_usage(path):
                return SimpleNamespace(free=(next(remaining) if path == mounted else 120) * gib)

            with patch.object(disk_budget.shutil, "disk_usage", side_effect=disk_usage), \
                    patch.object(disk_budget.time, "sleep") as pause, \
                    patch.object(run_report_card, "urlopen", return_value=io.BytesIO(b"def example := 1\n")):
                run_report_card.prepare(src, ["Theorems.Nested.Example"], "https://example.com", 100, budget)
            pause.assert_called_once_with(60)
            self.assertTrue((mounted / "Nested" / "Example.lean").is_file())

    def test_scratch_usage_counts_files_on_a_nested_mount(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mounted = root / "src"
            mounted.mkdir()
            source = mounted / "Example.lean"
            source.write_text("def example := 1\n")
            lstat = os.lstat
            infos = {p: lstat(p) for p in (root, mounted, source)}

            def different_device(path):
                info = infos[Path(path)]
                return SimpleNamespace(st_dev=info.st_dev + (Path(path) != root), st_ino=info.st_ino,
                                       st_mode=info.st_mode, st_nlink=info.st_nlink, st_blocks=info.st_blocks)

            with patch.object(disk_budget.os, "lstat", side_effect=different_device):
                self.assertEqual(disk_budget.scratch_usage(root), sum(i.st_blocks * 512 for i in infos.values()))

    def test_prepare_retries_transient_http_errors_but_not_missing_sources(self):
        raw = "https://example.com/snapshot"
        module = "Theorems.Example"
        url = f"{raw}/Theorems/Example.lean"
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            with patch.object(run_report_card, "urlopen", side_effect=[
                HTTPError(url, 503, "backend read error", {}, None),
                io.BytesIO(b"theorem example : True := trivial\n"),
            ]) as fetch, patch.object(run_report_card.time, "sleep") as delay:
                self.assertEqual(run_report_card.prepare(src, [module], raw, 0), 1)
            self.assertEqual(fetch.call_count, 2)
            delay.assert_called_once_with(1)
            self.assertTrue((src / "Theorems/Example.lean").is_file())

            with patch.object(run_report_card, "urlopen", side_effect=HTTPError(
                f"{raw}/Theorems/Missing.lean", 404, "not found", {}, None,
            )) as fetch, patch.object(run_report_card.time, "sleep") as delay:
                with self.assertRaises(HTTPError):
                    run_report_card.prepare(src, ["Theorems.Missing"], raw, 0)
            fetch.assert_called_once()
            delay.assert_not_called()

    def run_rules_dag(self, root, compile_lean):
        out = root / "build"
        out.mkdir(exist_ok=True)
        sources = root / "src" / "Solutions"
        sources.mkdir(parents=True, exist_ok=True)
        rules = root / "v4.33.1-v4.34.0"
        rules.mkdir(exist_ok=True)
        (rules / "renames.jsonl").write_text('{"old":"Legacy","new":"Replacement","kind":"removed_alias"}\n')
        for module in ("Unchanged", "Fixed"):
            (sources / f"{module}.lean").write_text("def example := Legacy\n")
        log = root / "dag.jsonl"
        log.unlink(missing_ok=True)
        cmd = ["dag_build.py", "--ws", str(root), "--src", str(sources.parent), "--out", str(out),
               "--migrate", str(rules), "--mig-src", str(root / "migrated"), "--log", str(log),
               "--keep-unchanged", "--log-cached", "--omit-ilean", "-j", "1"]

        def run(command, **kwargs):
            if command[0] == "lake":
                return SimpleNamespace(stdout="" if "printenv" in command else "lean")
            return compile_lean(command)

        with patch.object(sys, "argv", cmd), patch.object(subprocess, "run", side_effect=run), \
                patch.object(dag_build, "files_used", return_value=0):
            dag_build.main()
        return run_report_card.read_build(log, ["Solutions.Unchanged", "Solutions.Fixed"], migration=True)

    def test_rules_report_distinguishes_resumed_fixes_from_unchanged_proofs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def compile_lean(command):
                src = Path(command[-1])
                if src.stem == "Fixed" and "Legacy" in src.read_text():
                    return SimpleNamespace(returncode=1, stdout="", stderr="unknown identifier")
                Path(command[command.index("-o") + 1]).touch()
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            first = self.run_rules_dag(root, compile_lean)
            resumed = self.run_rules_dag(root, lambda command: self.fail("should reuse a classified olean"))
            for rows in (first, resumed):
                self.assertEqual([row["status"] for row in rows.values()], ["unchanged_ok", "fixed_by_rules"])
                self.assertEqual(run_report_card.migration_counts(rows.values()), (1, 1, 0, 0))

    def test_rules_report_keeps_final_timeout_and_infrastructure_status(self):
        for timeout in (True, False):
            with self.subTest(timeout=timeout), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)

                def compile_lean(command):
                    src = Path(command[-1])
                    if src.stem == "Unchanged":
                        Path(command[command.index("-o") + 1]).touch()
                        return SimpleNamespace(returncode=0, stdout="", stderr="")
                    if "Legacy" in src.read_text():
                        return SimpleNamespace(returncode=1, stdout="", stderr="unknown identifier")
                    if timeout:
                        raise subprocess.TimeoutExpired(command, 1)
                    return SimpleNamespace(returncode=-9, stdout="", stderr="")

                if timeout:
                    rows = self.run_rules_dag(root, compile_lean)
                    self.assertEqual(rows["Solutions.Fixed"]["status"], "timeout")
                    self.assertEqual(run_report_card.migration_counts(rows.values()), (1, 0, 0, 1))
                else:
                    with self.assertRaisesRegex(RuntimeError, "Lean exited -9"):
                        self.run_rules_dag(root, compile_lean)

    def test_progress_relay_uses_current_stage_and_counts_terminal_modules(self):
        log = (
            "1k-dev-statements-v4.33.1: 99 roots, 14963 modules including dependencies\n"
            "[61s] 50/14963 {'ok': 48, 'error': 2, 'blocked': 9} files=7000\n"
            "1k-dev-rules-v4.33.1-v4.34.0: 2 roots, 170 modules including dependencies\n"
            "[61s] 6/170 {'cached': 3, 'ok': 3, 'blocked': 9} files=7000\n"
        )
        self.assertEqual(publish_eval_progress.from_log(log), {
            "tier": "1k-dev", "version": "v4.34.0", "stage": "Rules v4.33.1 → v4.34.0",
            "done": 15, "total": 170,
        })

    def test_driver_updates_progress_without_changing_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "leaderboard.json"
            path.write_text('{"upgrades": [{"id":"example"}]}')
            run_report_card.write_progress(path, "1k-dev", "v4.33.1", "Statements", 12, 50)
            data = json.loads(path.read_text())
            self.assertEqual(data["upgrades"], [{"id": "example"}])
            self.assertEqual(data["progress"] | {"updated_at": ""}, {
                "tier": "1k-dev", "version": "v4.33.1", "stage": "Statements",
                "done": 12, "total": 50, "updated_at": "",
            })
            self.assertTrue(data["progress"]["updated_at"].endswith("+00:00"))

    def test_progress_relay_publishes_cached_counts_without_a_stage_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            board = root / "site" / "leaderboard.json"
            board.parent.mkdir()
            board.write_text('{\n  "progress": {"tier": "old", "updated_at": "old"},\n  "upgrades": []\n}\n')
            feed = root / "feed.json"
            run_report_card.publish_compile_counts(feed, "1k-dev", "v4.33.1",
                                                   definitions={"passed": 31, "total": 31})
            progress = json.loads(feed.read_text())["progress"]
            with patch.object(publish_eval_progress.subprocess, "check_output",
                              side_effect=["devin/data", "", "", "", ""]) as git:
                publish_eval_progress.publish(root, "devin/data", progress)
            self.assertEqual(json.loads(board.read_text()), {"upgrades": [], "progress": progress})
            self.assertEqual(git.call_args.args[0][-3:], ["push", "origin", "HEAD:refs/heads/devin/data"])

    def test_progress_relay_preserves_published_results_on_log_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            board = root / "site" / "leaderboard.json"
            board.parent.mkdir()
            log = "1k-dev-statements-v4.33.1: 99 roots, 14963 modules including dependencies\n"
            fallback = publish_eval_progress.from_log(log)
            results = {"corpus_commit": "pinned", "compile_counts": {
                "1k-dev": {"v4.33.1": {"definitions": {"passed": 31, "total": 31}}},
            }}
            previous = fallback | results | {"updated_at": "2026-12-07T00:00:00+00:00"}
            original = '{\n  "progress": ' + json.dumps(previous) + ',\n  "upgrades": []\n}\n'
            board.write_text(original)
            with patch.object(publish_eval_progress.subprocess, "check_output",
                              side_effect=["devin/data", ""]) as git:
                publish_eval_progress.publish(root, "devin/data", fallback)
            self.assertEqual(git.call_count, 2)
            self.assertEqual(board.read_text(), original)

            advanced = publish_eval_progress.from_log(log + "[61s] 1/14963 {'ok': 1} files=7000\n")
            with patch.object(publish_eval_progress.subprocess, "check_output",
                              side_effect=["devin/data", "", "", "", ""]):
                publish_eval_progress.publish(root, "devin/data", advanced)
            updated = json.loads(board.read_text())["progress"]
            del updated["updated_at"]
            self.assertEqual(updated, advanced | results)

    def test_driver_projects_proof_paths_and_counts_resumed_oleans(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "1k-dev.txt"
            manifest.write_text("Theorems/hex_a/T.lean\nSolutions/hex_a/S.lean\nSolutions/hex_a/Q.lean\n")
            modules = run_report_card.manifest_modules(manifest, "Solutions")
            self.assertEqual(modules, ["Solutions.hex_a.S", "Solutions.hex_a.Q"])
            log = root / "build.jsonl"
            log.write_text('{"module":"Definitions.D","status":"ok"}\n'
                           '{"module":"Solutions.hex_a.S","status":"cached"}\n')
            rows = run_report_card.read_build(log, modules)
            self.assertEqual([r["status"] for r in rows.values()], ["ok", "not_reported"])

    def test_report_card_distinguishes_ungraded_and_failed_checks(self):
        rows = [{"module": "Solutions.A", "baseline": "ok", "status": "compiled_unchanged",
                 "statement_preserved": None, "axioms_ok": False},
                {"module": "Solutions.B", "status": "source_timeout"}]
        row = eval_pairs.report_row(eval_pairs.VERSIONS[:2], "1k", eval_pairs.summarize(rows))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            eval_pairs.write_report_card(out, [row])
            self.assertIn("| Small (1k) | 2 | 1 | 1 | 0 | Not graded | 0/1 | 0 | 1 | 0 |",
                          (out / "report-card.md").read_text())
            self.assertIn(",Small (1k),2,1,1,0,Not graded,0/1,0,1,0", (out / "report-card.csv").read_text())

    def test_report_cards_distinguish_named_tier_cohorts(self):
        summary = eval_pairs.summarize([])
        rows = [eval_pairs.report_row(eval_pairs.VERSIONS[:2], tier, summary) for tier in ("1k", "1k-dev")]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            eval_pairs.write_report_card(out, rows)
            for label in ("Small (1k)", "Small (1k-dev)"):
                self.assertIn(f"| {label} |", (out / "report-card.md").read_text())
                self.assertIn(f",{label},", (out / "report-card.csv").read_text())

    def test_driver_displays_each_sampled_file_kind_not_manifest_size(self):
        self.assertEqual(run_report_card.workload_label("10k-dev", 944, 234, 822),
                         "Medium (10k-dev) (944 stmts · 234 defs · 822 proofs)")

    def test_driver_scores_types_and_links_adjacent_regressions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "dev.txt"
            manifest.write_text("Theorems/T.lean\nDefinitions/D.lean\nSolutions/P.lean\n")
            out, feed = root / "out", root / "progress.json"
            src, dst = eval_pairs.VERSIONS[:2]

            def build(args, tier, stage, key, version, modules, output, rules=None):
                directory = out / key
                directory.mkdir()
                entries = []
                if version == dst and stage == "Definitions":
                    entries = [{"module": "Definitions.Dependency", "status": "error",
                                "errors": ["12:1: unknown identifier\nFollow-up"]}]
                rows = {name: {"module": name, "status": "blocked", "by": "Definitions.Dependency"}
                        if entries else {"module": name, "status": "ok"} for name in modules}
                (directory / "build.jsonl").write_text(
                    "".join(json.dumps(row) + "\n" for row in [*entries, *rows.values()]))
                if not rules:
                    self.assertEqual(output, out / "unchanged" / version)
                return {"modules": modules, "rows": rows, "seconds": 1}

            argv = ["driver", "--src", tmp, "--env-root", tmp, "--out", str(out),
                    "--tier", "1k-dev", str(manifest), "--leaderboard-data", str(feed)]
            with patch.object(sys, "argv", argv), patch.object(run_report_card, "build", side_effect=build):
                run_report_card.main()
            card = (out / "report-card.csv").read_text().splitlines()
            rows = list(csv.DictReader(card))
            self.assertEqual([(r["Definitions"], r["Definition compiles"]) for r in rows[:2]],
                             [("1", "1"), ("1", "0")])
            self.assertTrue(all(None not in row and None not in row.values() for row in rows))
            rel = f"type-breakage/1k-dev/{src}-{dst}.jsonl"
            self.assertIn(f"]({rel})", (out / "report-card.md").read_text())
            diagnostic = json.loads((out / rel).read_text())
            self.assertEqual(diagnostic, {"module": "Definitions.D", "kind": "definition", "status": "blocked",
                                          "diagnostic_module": "Definitions.Dependency", "diagnostic_status": "error",
                                          "first_diagnostic": "12:1: unknown identifier"})
            self.assertEqual(json.loads((out / f"type-breakage/1k-dev/{dst}.jsonl").read_text()), diagnostic)
            counts = json.loads(feed.read_text())["progress"]["compile_counts"]["1k-dev"]
            self.assertEqual(counts[dst]["definitions"], {"passed": 0, "total": 1})
            self.assertEqual(counts[dst]["proofs"], {"passed": 1, "total": 1})

    def test_driver_creates_rules_output_before_starting_dag_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "rules-build" / "pair"
            args = SimpleNamespace(out=root, src=root, env_root=root, raw_root=None, min_free_gib=0,
                                   jobs=1, timeout=1, fd_budget=1, read_only_workspaces=False,
                                   leaderboard_data=None, budget=None, stream_builds=False,
                                   hydrate_workspaces=False)

            def compile_stage(cmd, **kwargs):
                self.assertTrue(output.is_dir())
                Path(cmd[cmd.index("--log") + 1]).write_text('{"module":"Solutions.X","status":"error"}\n')

            (root / "Solutions").mkdir()
            (root / "Solutions" / "X.lean").touch()
            with patch.object(run_report_card.subprocess, "run", side_effect=compile_stage):
                run_report_card.build(args, "1k", "Rules", "stage", "v4.34.0", ["Solutions.X"],
                                      output, root / "rules")

    def test_disk_budget_pauses_until_free_space_recovers(self):
        gib = disk_budget.GIB
        budget = disk_budget.DiskBudget(Path("out"), 100, Path("scratch"), 56)
        with patch.object(disk_budget, "scratch_usage", side_effect=[12 * gib, 12 * gib, 10 * gib]), \
                patch.object(disk_budget.shutil, "disk_usage", side_effect=[
                    SimpleNamespace(free=99 * gib), SimpleNamespace(free=99 * gib),
                    SimpleNamespace(free=120 * gib),
                ]), patch.object(disk_budget.time, "monotonic", side_effect=[1, 1, 61, 61, 121, 121]), \
                patch.object(disk_budget.time, "sleep") as wait:
            budget.wait()
        self.assertEqual(wait.call_count, 2)

    def test_disk_budget_fails_instead_of_waiting_on_its_own_scratch(self):
        gib = disk_budget.GIB
        budget = disk_budget.DiskBudget(Path("out"), 100, Path("scratch"), 56)
        with patch.object(disk_budget, "scratch_usage", return_value=55 * gib), \
                patch.object(disk_budget.shutil, "disk_usage", return_value=SimpleNamespace(free=120 * gib)), \
                patch.object(disk_budget.time, "sleep", side_effect=AssertionError("scratch cannot reclaim itself")):
            with self.assertRaisesRegex(RuntimeError, "Scratch budget exhausted.*56 GiB cap"):
                budget.wait(reserve=gib)

    def test_disk_budget_rechecks_cached_usage_before_rejecting_workspace_reserve(self):
        gib = disk_budget.GIB
        budget = disk_budget.DiskBudget(Path("out"), 100, Path("scratch"), 56)
        with patch.object(disk_budget, "scratch_usage", side_effect=[40 * gib, 3 * gib]) as scan, \
                patch.object(disk_budget.time, "monotonic", return_value=1), \
                patch.object(disk_budget.shutil, "disk_usage", return_value=SimpleNamespace(free=160 * gib)):
            budget.wait(reserve=gib)
            budget.wait(reserve=18 * gib)
        self.assertEqual(scan.call_count, 2)

    def test_streaming_keeps_reports_but_reclaims_each_version_before_the_next(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "dev.txt"
            manifest.write_text("Theorems/T.lean\nDefinitions/D.lean\nSolutions/P.lean\n")
            out = root / "out"
            stages = []
            baseline = out / "unchanged" / "1k-dev"
            legacy = [baseline.parent / version for version in eval_pairs.VERSIONS]
            for path in legacy:
                path.mkdir(parents=True)
                (path / "T.olean").touch()
            cached_stage = out / f"1k-dev-statements-{eval_pairs.VERSIONS[0]}"
            cached_stage.mkdir()
            cached_rows = {"Theorems.T": {"module": "Theorems.T", "status": "ok"}}
            cached_result = json.dumps({"modules": list(cached_rows), "rows": cached_rows, "seconds": 5})
            (cached_stage / "result.json").write_text(cached_result)
            (cached_stage / "build.jsonl").write_text(json.dumps(cached_rows["Theorems.T"]) + "\n")
            real_build = run_report_card.build
            argv = ["driver", "--src", tmp, "--env-root", tmp, "--out", str(out),
                    "--tier", "1k-dev", str(manifest), "--stream-builds"]

            def build(args, tier, stage, key, version, modules, output, rules=None):
                self.assertFalse(any(path.exists() for path in legacy))
                if key == cached_stage.name:
                    stages.append((version, stage))
                    return real_build(args, tier, stage, key, version, modules, output, rules)
                if not rules:
                    self.assertEqual(output, baseline / version)
                    if baseline.is_dir():
                        self.assertTrue(all(p == output for p in baseline.iterdir()))
                    output.mkdir(parents=True, exist_ok=True)
                else:
                    self.assertEqual(list(baseline.iterdir()), [])
                    output.mkdir(parents=True)
                log = out / key / "build.jsonl"
                log.parent.mkdir()
                rows = {m: {"module": m, "status": "ok"} for m in modules}
                log.write_text("".join(json.dumps(row) + "\n" for row in rows.values()))
                stages.append((version, stage))
                return {"modules": modules, "rows": rows, "seconds": 1}

            with patch.object(sys, "argv", argv), patch.object(run_report_card, "build", side_effect=build):
                run_report_card.main()
            self.assertEqual((cached_stage / "result.json").read_text(), cached_result)
            self.assertEqual(stages[:12], [(v, s) for v in eval_pairs.VERSIONS
                                          for s in ("Statements", "Definitions", "Proofs unchanged")])
            self.assertEqual(list(baseline.iterdir()), [])
            self.assertTrue(all(not p.is_dir() for p in (out / "rules-build" / "1k-dev").iterdir()))
            self.assertEqual(len(list(csv.DictReader((out / "report-card.csv").read_text().splitlines()))), 11)
            self.assertEqual(len(list((out / "type-breakage" / "1k-dev").glob("*.jsonl"))), 7)

    def test_runs_only_adjacent_pairs_in_order(self):
        self.assertEqual(eval_pairs.upgrade_pairs(eval_pairs.VERSIONS), [
            ("v4.33.1", "v4.34.0"), ("v4.34.0", "v4.34.1"), ("v4.34.1", "v4.35.0"),
        ])
        versions = (*eval_pairs.VERSIONS, "v4.100.0")
        self.assertEqual(eval_pairs.upgrade_pairs(versions)[-1], ("v4.35.0", "v4.100.0"))
        self.assertTrue(eval_pairs.is_consecutive_version_range(list(eval_pairs.VERSIONS[1:])))
        self.assertFalse(eval_pairs.is_consecutive_version_range(["v4.33.1", "v4.34.1"]))

    def test_legacy_diagnostic_fixers_are_scoped_to_the_original_pair(self):
        index = {"a": "Mathlib.A"}
        self.assertEqual(decl_imports.fixers_for_pair(eval_pairs.VERSIONS[:2], index), decl_imports.FIXERS)
        self.assertFalse(decl_imports.fixers_for_pair(eval_pairs.VERSIONS[1:3], index))
        self.assertEqual(decl_imports.add("def x := a", ["Unknown identifier `a`"], None), ("def x := a", []))

    def test_migrates_only_source_verified_target_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            pair = ("v4.34.0", "v4.34.1")
            rules = Path(tmp) / "-".join(pair)
            rules.mkdir()
            (rules / "renames.jsonl").write_text("")
            (rules / "modules.jsonl").write_text('{"old":"Mathlib.Old","new":"Mathlib.New"}\n')
            for version in pair:
                (rules / f"imports-{version}.json").write_text("{}")
            rules = eval_pairs.PairRules(rules, pair)
            self.assertFalse(rules.fixers)
            source = "import Mathlib.Old\n"
            ok = eval_pairs.Result("ok")
            broken = eval_pairs.Result("error", ("1:0: object file does not exist",))
            calls = []

            def target(module, text):
                calls.append(text)
                return ok if text == "import Mathlib.New\n" else broken

            row, migrated = eval_pairs.evaluate("Solutions.X", source, "provided", ok, target, rules)
            self.assertEqual(calls, [source, migrated])
            self.assertEqual((row["baseline"], row["status"]), ("error", "fixed_by_rules"))
            self.assertEqual(eval_pairs.summarize([row])["baseline_error_kinds"], [("missing object", 1)])
            row, text = eval_pairs.evaluate("Solutions.X", source, "provided", broken, target, rules)
            self.assertEqual((row["status"], text), ("source_error", None))
            self.assertEqual(len(calls), 2)

    def test_missing_source_can_use_verified_previous_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            previous = {"Solutions.X": "migrated"}
            self.assertEqual(eval_pairs.choose_source("Solutions.X", Path(tmp), previous),
                             ("migrated", "verified_previous_pair"))
            self.assertEqual(eval_pairs.choose_source("Solutions.Y", Path(tmp), previous), (None, None))


class CheckStatementsTests(unittest.TestCase):
    def test_batch_keeps_verified_prefix_and_checks_remaining_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / "A.lean", root / "B.lean"]
            for path in paths:
                path.write_text("import Mathlib\n")
            batch = list(zip(("A", "B"), paths))
            with patch.object(check_statements.subprocess, "run",
                              return_value=SimpleNamespace(stdout='{"module":"A","status":"ok"}\n')), \
                 patch.object(eval_pairs.LeanCompiler, "__call__", return_value=eval_pairs.Result("timeout")) as fallback:
                compiler = object.__new__(eval_pairs.LeanCompiler)
                compiler.lean, compiler.workspace, compiler.env, compiler.timeout = "lean", root, {}, 1
                rows = check_statements.batch_rows(root, compiler, [batch], 1)
            fallback.assert_called_once_with("B", "import Mathlib\n")
            self.assertEqual({m: row["status"] for m, row in rows.items()}, {"A": "ok", "B": "timeout"})

    def test_pinned_tier_projects_only_statement_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "10k-dev.txt"
            manifest.write_text("Definitions/hex_a/Def_A.lean\n"
                                "Solutions/hex_b/Sol_B.lean\n"
                                "Theorems/hex_c/hex_d/Thm_C.lean\n")
            self.assertEqual(check_statements.statement_manifest(manifest), ["Theorems.hex_c.hex_d.Thm_C"])

    def test_batch_plan_groups_identical_imports_and_rejects_corpus_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Theorems").mkdir()
            modules = ["Theorems.A", "Theorems.B", "Theorems.C"]
            for module, text in zip(modules, (
                "import Mathlib\n",
                "import Mathlib.Data.Nat.Basic\n",
                "/-\nimport Definitions.Comment\n-/\nimport Mathlib\n",
            )):
                (root / eval_pairs.module_path(module)).write_text(text)
            batches = check_statements.batch_plan(root, modules, 20)
            self.assertEqual([[m for m, _ in batch] for batch in batches],
                             [["Theorems.A", "Theorems.C"], ["Theorems.B"]])
            (root / eval_pairs.module_path(modules[-1])).write_text("import Definitions.Real\n")
            with self.assertRaisesRegex(ValueError, "corpus import"):
                check_statements.batch_plan(root, modules, 20)

    def test_counts_only_selected_statements_and_distinguishes_dependency_failure(self):
        entries = [
            {"module": "Definitions.X", "status": "error"},
            {"module": "Theorems.A", "status": "ok"},
            {"module": "Theorems.B", "status": "blocked", "by": "Definitions.X"},
        ]
        modules = ["Theorems.A", "Theorems.B", "Theorems.C"]
        log = io.StringIO("\n".join(map(json.dumps, entries)))
        summary = check_statements.summarize(list(check_statements.statement_rows(modules, log)))
        self.assertEqual((summary["total"], summary["compiled"], summary["not_compiled"]), (3, 1, 2))
        self.assertEqual(summary["top_reasons"], [
            {"kind": "blocked", "statements": 1, "examples": ["Theorems.B"]},
            {"kind": "not_reported", "statements": 1, "examples": ["Theorems.C"]},
        ])
