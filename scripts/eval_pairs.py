#!/usr/bin/env python3
"""Compare unchanged and deterministic-rule migration on a fixed module manifest."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from apply_rules import Rules, apply, rule_versions
import decl_imports
from import_closure import restore


VERSIONS = ("v4.33.1", "v4.34.0", "v4.34.1", "v4.35.0")
REPO = Path(__file__).resolve().parent.parent
MODULE = re.compile(r"(?:[\w'!?-]+\.)*[\w'!?-]+")


def read_manifest(path):
    modules = [json.loads(line)["module"] for line in path.read_text().splitlines() if line.strip()]
    if (not modules or not all(isinstance(m, str) and MODULE.fullmatch(m) for m in modules)
            or len(set(modules)) != len(modules)):
        raise ValueError("expected a nonempty JSONL manifest with unique Lean module names")
    return modules


def module_path(module):
    return Path(*module.split(".")).with_suffix(".lean")


def upgrade_pairs(versions):
    adjacent = list(zip(versions, versions[1:]))
    return adjacent + [(old, new) for i, old in enumerate(versions) for new in versions[i + 2:]]


def version_key(version):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError(f"invalid version tag: {version}")
    return tuple(map(int, version[1:].split(".")))


def error_kind(message):
    message = re.sub(r"^\d+:\d+: ", "", message).lower()
    for prefix, kind in (
        ("object file", "missing object"),
        ("unknown module prefix", "missing object"),
        ("unknown", "unknown name or syntax"),
        ("type mismatch", "type mismatch"),
        ("application type mismatch", "type mismatch"),
        ("failed to synthesize", "instance synthesis"),
        ("tactic", "tactic failure"),
        ("unsolved goals", "unsolved goals"),
        ("invalid field", "invalid field"),
        ("unexpected", "syntax error"),
    ):
        if message.startswith(prefix):
            return kind
    return "other Lean error"


@dataclass(frozen=True)
class Result:
    status: str
    errors: tuple = ()


class LeanCompiler:
    def __init__(self, workspace, version, timeout):
        self.workspace = workspace.resolve()
        self.timeout = timeout
        lake = str(Path(os.environ.get("ELAN_HOME", Path.home() / ".elan")) / "bin" / "lake")
        if not Path(lake).is_file():
            lake = "lake"
        self.lean, lean_path, actual_version = subprocess.check_output(
            [lake, "env", "sh", "-ec", 'command -v lean; printf "%s\\n" "$LEAN_PATH"; lean --version'],
            cwd=self.workspace, text=True,
        ).splitlines()
        self.env = {**os.environ, "LEAN_PATH": lean_path,
                    "PATH": str(Path(self.lean).parent) + os.pathsep + os.environ["PATH"]}
        if f"version {version.removeprefix('v')}," not in actual_version:
            raise ValueError(f"{workspace} is not using Lean {version}")
        packages = json.loads((self.workspace / "lake-manifest.json").read_text())["packages"]
        if not any(p["name"] == "mathlib" and p.get("inputRev") == version for p in packages):
            raise ValueError(f"{workspace} does not pin Mathlib {version}")

    def __call__(self, module, text):
        with tempfile.TemporaryDirectory(prefix="eval-lean-") as tmp:
            path = Path(tmp) / module_path(module)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            try:
                proc = subprocess.run(
                    [self.lean, f"--root={tmp}", "--json", str(path)],
                    cwd=self.workspace, env=self.env, capture_output=True, text=True,
                    timeout=self.timeout,
                )
            except subprocess.TimeoutExpired:
                return Result("timeout")
        errors = []
        for line in proc.stdout.splitlines():
            try:
                diag = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(diag, dict) and diag.get("severity") == "error":
                pos = diag.get("pos") or {}
                errors.append(f"{pos.get('line', 0)}:{pos.get('column', 0)}: {diag['data']}")
        if proc.returncode < 0 or (proc.returncode and not errors):
            return Result("infrastructure", (proc.stderr.strip() or proc.stdout.strip()
                                              or f"Lean exited {proc.returncode}",))
        return Result("error", tuple(errors)) if errors else Result("ok")

    def grade(self, module, text, reference, declaration):
        with tempfile.TemporaryDirectory(prefix="eval-grade-") as tmp:
            candidate = Path(tmp) / "Candidate" / module_path(module)
            candidate.parent.mkdir(parents=True)
            candidate.write_text(text, encoding="utf-8")
            trusted = Path(tmp) / "Trusted" / module_path(module)
            if reference is not None:
                trusted.parent.mkdir(parents=True)
                trusted.write_bytes(reference.read_bytes())
            try:
                proc = subprocess.run(
                    [self.lean, "--run", str(REPO / "lean/GradeProof.lean"), tmp,
                     str(trusted) if reference is not None else "", str(candidate), declaration],
                    cwd=self.workspace, env=self.env, capture_output=True, text=True,
                    timeout=self.timeout,
                )
            except subprocess.TimeoutExpired:
                return {"grading_status": "timeout"}
        if proc.returncode == 0:
            for line in reversed(proc.stdout.splitlines()):
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if (isinstance(entry, dict) and isinstance(entry.get("axioms_ok"), bool)
                        and ("statement_preserved" in entry)
                        and (entry["statement_preserved"] is None or isinstance(entry["statement_preserved"], bool))):
                    return {key: entry[key] for key in ("statement_preserved", "axioms_ok")}
        return {"grading_status": "infrastructure"}


class PairRules:
    def __init__(self, path, pair):
        if rule_versions(path) != pair:
            raise ValueError(f"{path} does not describe {' → '.join(pair)}")
        self.rules = Rules(path, {"removed_alias", "new_deprecation", "type_match"})
        self.graphs = tuple(json.loads((path / f"imports-{v}.json").read_text()) for v in pair)
        self.decls = decl_imports.load(path)
        self.fixers = decl_imports.fixers_for_pair(pair, self.decls)

    def candidates(self, before, initial):
        text, _, _ = apply(before, self.rules)
        errors = initial
        if text != before:
            errors = yield text
        restored, _ = restore(text, *self.graphs)
        if restored != text:
            text = restored
            errors = yield text
        tried = {before, text}
        for _ in range(6):
            updated, added = decl_imports.add(text, errors, self.decls)
            if not added or updated in tried:
                for _, fixer in self.fixers:
                    updated, edits = fixer(text, errors, self.decls)
                    if edits and updated not in tried:
                        break
                else:
                    return
            tried.add(updated)
            text = updated
            errors = yield text


def choose_source(module, source, previous):
    if source is not None:
        path = source / module_path(module)
        if path.is_file():
            with path.open(encoding="utf-8", newline="") as f:
                return f.read(), "provided"
    if module in previous:
        return previous[module], "verified_previous_pair"
    return None, None


def evaluate(module, source, origin, pre, new, rules):
    row = {"module": module, "source": origin}
    if source is None:
        return dict(row, status="source_missing"), None
    if pre.status != "ok":
        return dict(row, status=f"source_{pre.status}", errors=pre.errors), None
    baseline = new(module, source)
    row.update(baseline=baseline.status, baseline_errors=baseline.errors)
    if baseline.status == "ok":
        return dict(row, status="compiled_unchanged"), source
    result = baseline
    if baseline.status == "error":
        candidates = rules.candidates(source, baseline.errors)
        try:
            text = next(candidates)
            while True:
                result = new(module, text)
                if result.status == "ok":
                    return dict(row, status="fixed_by_rules"), text
                if result.status != "error":
                    break
                text = candidates.send(result.errors)
        except StopIteration:
            pass
    status = "still_failing" if result.status == "error" else f"target_{result.status}"
    return dict(row, status=status, errors=result.errors), None


def summarize(rows):
    counts = Counter(r["status"] for r in rows)
    kinds = Counter(error_kind(e) for r in rows if r["status"] == "still_failing" for e in r["errors"])
    baseline = Counter(error_kind(e) for r in rows for e in r.get("baseline_errors", ())
                       if r["baseline"] == "error")
    return {
        "total": len(rows),
        "source_eligible": sum("baseline" in r for r in rows),
        "counts": dict(counts),
        "baseline_error_kinds": baseline.most_common(5),
        "remaining_error_kinds": kinds.most_common(5),
        "grades": {key: {"checked": sum(isinstance(r.get(key), bool) for r in rows),
                        "passed": sum(r.get(key) is True for r in rows)}
                   for key in ("statement_preserved", "axioms_ok")},
        "grading_failures": dict(Counter(r["grading_status"] for r in rows if "grading_status" in r)),
    }


REPORT_COLUMNS = ("Pair", "Tier", "Total", "Eligible", "Compiles unchanged", "Fixed by rules",
                  "Statement preserved", "No sorry / axioms OK", "Still failing",
                  "Timeout", "Infrastructure")


def report_row(pair, tier, summary):
    counts = Counter(summary["counts"])
    def grade(key):
        counts = summary["grades"][key]
        return f"{counts['passed']}/{counts['checked']}" if counts["checked"] else "Not graded"

    return (" → ".join(pair), tier, summary["total"], summary["source_eligible"],
            counts["compiled_unchanged"], counts["fixed_by_rules"],
            grade("statement_preserved"), grade("axioms_ok"),
            counts["still_failing"], counts["source_timeout"] + counts["target_timeout"],
            counts["source_infrastructure"] + counts["target_infrastructure"])


def write_report_card(out, rows):
    with (out / "report-card.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(REPORT_COLUMNS)
        writer.writerows(rows)
    def line(cells):
        return "| " + " | ".join(map(str, cells)) + " |"
    (out / "report-card.md").write_text(
        "\n".join([line(REPORT_COLUMNS), line(["---"] * len(REPORT_COLUMNS)),
                   *(line(row) for row in rows)]) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--env-root", type=Path, required=True, help="contains a Lake workspace per version")
    ap.add_argument("--manifest", type=Path, required=True, help='JSONL rows {"module": "Solutions.X"}')
    ap.add_argument("--tier", default="sample", help="label for --manifest in the report card")
    ap.add_argument("--tier-manifest", action="append", default=[], metavar="TIER=PATH",
                    help="also grade a nested manifest subset without recompiling")
    ap.add_argument("--grade-proofs", action="store_true", help="audit compiled proofs on the target")
    ap.add_argument("--declaration", default="solution", help="theorem name in proof and trusted reference modules")
    ap.add_argument("--references", type=Path,
                    help="trusted reference tree: VERSION/Module/Path.lean")
    ap.add_argument("--versions", nargs="+", default=VERSIONS,
                    help="ascending Lean release tags (default: all four supported versions)")
    ap.add_argument("--source", action="append", required=True, metavar="VERSION=DIR",
                    help="source tree for a version; missing files use verified output from the previous pair")
    ap.add_argument("--rules-root", type=Path, default=REPO / "rules")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("-j", type=int, default=4)
    ap.add_argument("--timeout", type=float, default=120)
    a = ap.parse_args()
    try:
        keys = [version_key(v) for v in a.versions]
    except ValueError as exc:
        ap.error(str(exc))
    if len(keys) < 2 or keys != sorted(set(keys)) or keys[0] < version_key(VERSIONS[0]):
        ap.error("expected at least two increasing version tags, starting at v4.33.1 or later")
    sources = {}
    for item in a.source:
        version, sep, directory = item.partition("=")
        if not sep or version not in a.versions or version in sources or not Path(directory).is_dir():
            ap.error(f"invalid or duplicate --source: {item!r}")
        sources[version] = Path(directory)
    if a.versions[0] not in sources or a.j < 1 or a.timeout <= 0:
        ap.error(f"provide --source {a.versions[0]}=DIR, positive -j and positive --timeout")
    modules = read_manifest(a.manifest)
    tiers = {a.tier: set(modules)}
    for arg in a.tier_manifest:
        tier, sep, path = arg.partition("=")
        if not sep or not re.fullmatch(r"[\w-]+", tier) or tier in tiers:
            ap.error(f"invalid or duplicate tier: {arg!r}")
        tiers[tier] = set(read_manifest(Path(path)))
    if not re.fullmatch(r"[\w-]+", a.tier):
        ap.error("invalid --tier label")
    tiers = dict(sorted(tiers.items(), key=lambda entry: len(entry[1])))
    if any(not small <= large for small, large in zip(tiers.values(), list(tiers.values())[1:])) or any(
            not cohort <= tiers[a.tier] for cohort in tiers.values()):
        ap.error("tier manifests must be nested subsets of --manifest")
    compilers = {v: LeanCompiler(a.env_root / v, v, a.timeout) for v in a.versions}
    a.out.mkdir(parents=True, exist_ok=True)
    previous, summaries, cohorts, source_results = {}, {}, {}, {}
    adjacent = set(zip(a.versions, a.versions[1:]))
    report = []
    table = ["| Pair | Source eligible | Unchanged | Fixed by rules | Still failing | Target timeout/infra |",
             "|---|---:|---:|---:|---:|---:|"]
    for pair in upgrade_pairs(a.versions):
        old, new = pair
        key = f"{old}-{new}"
        rules = PairRules(a.rules_root / key, pair)
        rows, verified = [], {}

        def check_source(module):
            text, origin = choose_source(module, sources.get(old), previous.get(old, {}))
            pre = compilers[old](module, text) if origin == "provided" else Result("ok")
            return module, text, origin, pre

        def one(job):
            row, text = evaluate(*job, compilers[new], rules)
            if a.grade_proofs and text is not None:
                reference = a.references / new / module_path(row["module"]) if a.references else None
                row.update(compilers[new].grade(row["module"], text,
                                               reference if reference and reference.is_file() else None,
                                               a.declaration))
            return row, text

        with ThreadPoolExecutor(a.j) as pool, (a.out / f"{key}.jsonl").open("w") as out:
            if old not in source_results:
                source_results[old] = list(pool.map(check_source, modules))
            for row, text in pool.map(one, source_results[old]):
                rows.append(row)
                if text is not None:
                    verified[row["module"]] = text
                print(json.dumps(row), file=out, flush=True)
        if pair in adjacent:
            previous[new] = verified
        cohorts[key] = {r["module"]: r["status"] for r in rows if "baseline" in r}
        summary = summaries[key] = summarize(rows)
        report.extend(report_row(pair, tier, summarize([row for row in rows if row["module"] in cohort]))
                      for tier, cohort in tiers.items())
        counts = Counter(summary["counts"])
        table.append(f"| {old} → {new} | {summary['source_eligible']}/{len(modules)} | "
                     f"{counts['compiled_unchanged']} | {counts['fixed_by_rules']} | "
                     f"{counts['still_failing']} | {counts['target_timeout']}/{counts['target_infrastructure']} |")
        print(table[-1], flush=True)
    common = set.intersection(*(set(cohort) for cohort in cohorts.values()))
    for key, cohort in cohorts.items():
        summaries[key]["common_source_cohort"] = {
            "total": len(common), "counts": dict(Counter(status for m, status in cohort.items() if m in common)),
        }
    summary = json.dumps(summaries, indent=2) + "\n"
    (a.out / "summary.json").write_text(summary)
    (a.out / "summary.md").write_text("\n".join(table) + "\n")
    write_report_card(a.out, report)
    matrix = ["| Source → target | " + " | ".join(a.versions) + " |",
              "|---|" + "---:|" * len(a.versions)]
    for old in a.versions:
        cells = []
        for new in a.versions:
            summary = summaries.get(f"{old}-{new}")
            if summary is None:
                cells.append("—")
            else:
                passed = sum(summary["counts"].get(k, 0) for k in ("compiled_unchanged", "fixed_by_rules"))
                cells.append(f"{passed}/{summary['source_eligible']}")
        matrix.append(f"| {old} | " + " | ".join(cells) + " |")
    (a.out / "matrix.md").write_text("\n".join(matrix) + "\n")


if __name__ == "__main__":
    main()
