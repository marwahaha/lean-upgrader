#!/usr/bin/env python3
"""Run pinned Formalpedia statement, proof, and rules baselines unattended."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.parse import quote
from urllib.request import urlopen

from check_statements import statement_manifest, summarize as statement_summary
from dag_build import imports
from eval_pairs import MODULE, REPO, VERSIONS, module_path, tier_label, upgrade_pairs


PASS = {"ok", "cached", "unchanged_ok"}
COLUMNS = ("Version or pair", "Tier", "Statements", "Statement compiles", "Proofs",
           "Proof compiles", "Eligible proofs", "Proofs unchanged with migrated dependencies",
           "Proofs fixed by rules", "Proofs still failing",
           "Timeout", "Seconds")


def proof_manifest(path):
    modules = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("Solutions/"):
            module = line.removesuffix(".lean").replace("/", ".")
            if not line.endswith(".lean") or module_path(module).as_posix() != line or not MODULE.fullmatch(module):
                raise ValueError(f"invalid proof path: {line!r}")
            modules.append(module)
    if len(set(modules)) != len(modules):
        raise ValueError(f"duplicate proof paths: {path}")
    return modules


def prepare(src, modules, raw_root, min_free_gib):
    pending = set(modules)
    seen = set()

    def fetch(module):
        rel = module_path(module)
        path = src / rel
        if not path.is_file():
            if not raw_root:
                raise FileNotFoundError(path)
            if shutil.disk_usage(src).free < min_free_gib * 1024**3:
                raise RuntimeError(f"stopping corpus fetch below {min_free_gib} GiB free")
            with urlopen(f"{raw_root.rstrip('/')}/{quote(rel.as_posix())}", timeout=45) as response:
                data = response.read()
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".partial")
            partial.write_bytes(data)
            partial.replace(path)
        return imports(path)

    with ThreadPoolExecutor(max_workers=4) as pool:
        while pending:
            seen.update(pending)
            for deps in pool.map(fetch, sorted(pending)):
                pending.update(deps)
            pending.difference_update(seen)
    return len(seen)


def read_build(log, modules, *, migration=False):
    wanted = set(modules)
    rows = {}
    with log.open() as stream:
        for line in stream:
            row = json.loads(line)
            if row["status"] == "infrastructure":
                raise RuntimeError(f"build interrupted in {log}: {row['errors']}")
            if row["module"] in wanted:
                if not migration and row["status"] in PASS:
                    row["status"] = "ok"
                rows[row["module"]] = row
    return {m: rows.get(m, {"module": m, "status": "not_reported"}) for m in modules}


def migration_counts(rows):
    statuses = [row["status"] for row in rows]
    fixed = sum(s.startswith("fixed_by_") for s in statuses)
    unchanged = statuses.count("unchanged_ok")
    timeouts = statuses.count("timeout")
    return unchanged, fixed, len(statuses) - unchanged - fixed - timeouts, timeouts


def write_progress(path, tier, version, stage, done, total):
    data = json.loads(path.read_text()) if path.is_file() else {}
    data["progress"] = {"tier": tier, "version": version, "stage": stage, "done": done,
                        "total": total, "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    partial = path.with_suffix(".json.partial")
    partial.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def build(args, tier, stage, key, version, modules, output, rules=None):
    dest = args.out / key
    dest.mkdir(parents=True, exist_ok=True)
    result = dest / "result.json"
    if result.is_file():
        saved = json.loads(result.read_text())
        if saved["modules"] != modules:
            raise ValueError(f"refusing to reuse changed manifest: {key}")
        if not rules or saved.get("rule_provenance"):
            return saved
    count = prepare(args.src, modules, args.raw_root, args.min_free_gib)
    print(f"{key}: {len(modules)} roots, {count} modules including dependencies", flush=True)
    roots = dest / "modules.txt"
    roots.write_text("".join(f"{module_path(m)}\n" for m in modules))
    log = dest / "build.jsonl"
    log.unlink(missing_ok=True)
    env = os.environ.copy()
    env["PATH"] = str(Path(env.get("ELAN_HOME", Path.home() / ".elan")) / "bin") + os.pathsep + env["PATH"]
    env.setdefault("LEAN_NUM_THREADS", "1")
    cmd = [sys.executable, str(REPO / "scripts/dag_build.py"), "--src", str(args.src),
           "--ws", str(args.env_root / version), "--out", str(output), "--only", str(roots),
           "--log", str(log), "--log-cached", "--omit-ilean", "-j", str(args.jobs), "--timeout", str(args.timeout),
           "--fd-budget", str(args.fd_budget), "--min-free-gib", str(args.min_free_gib)]
    if args.read_only_workspaces:
        cmd += ["--read-only-workspace"]
    if rules:
        cmd += ["--migrate", str(rules), "--mig-src", str(dest / "migrated"), "--keep-unchanged"]
    started = time.monotonic()
    if modules:
        if shutil.disk_usage(args.out).free < args.min_free_gib * 1024**3:
            raise RuntimeError(f"less than {args.min_free_gib} GiB free before build")
        if rules:
            output.mkdir(parents=True, exist_ok=True)
        if args.leaderboard_data:
            write_progress(args.leaderboard_data, tier, version, stage, 0, count)
            with subprocess.Popen(cmd, env=env) as proc:
                while True:
                    try:
                        code = proc.wait(timeout=60)
                        if code:
                            raise subprocess.CalledProcessError(code, cmd)
                        break
                    except subprocess.TimeoutExpired:
                        if log.is_file():
                            with log.open() as stream:
                                done = sum(line.endswith("\n") for line in stream)
                            write_progress(args.leaderboard_data, tier, version, stage, min(done, count), count)
            write_progress(args.leaderboard_data, tier, version, stage, count, count)
        else:
            subprocess.run(cmd, env=env, check=True)
        rows = read_build(log, modules, migration=bool(rules))
    else:
        rows = {}
    saved = {"modules": modules, "rows": rows, "seconds": round(time.monotonic() - started, 2),
             "dependency_modules": count}
    if rules:
        saved["rule_provenance"] = True
    temporary = result.with_suffix(".partial")
    temporary.write_text(json.dumps(saved) + "\n")
    temporary.replace(result)
    return saved


def report(out, rows, notes):
    with (out / "report-card.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        writer.writerows(rows)

    def table_line(cells):
        return "| " + " | ".join(map(str, cells)) + " |"

    (out / "report-card.md").write_text(
        "\n".join(["# Formalpedia report card", "", *notes, "", table_line(COLUMNS),
                   table_line(["---"] * len(COLUMNS)), *(table_line(row) for row in rows)]) + "\n",
        encoding="utf-8",
    )


def statement_workload_label(tier, result):
    name = tier_label(tier)
    count = len(result["modules"])
    modules = result.get("dependency_modules")
    statements = "statement" if count == 1 else "statements"
    return name if modules is None else f"{name} ({count:,} {statements} · {modules:,} modules)"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, required=True)
    parser.add_argument("--env-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--leaderboard-data", type=Path,
                        help="leaderboard JSON to update with aggregate dependency build progress")
    parser.add_argument("--tier", action="append", nargs=2, required=True, metavar=("NAME", "FILE"))
    parser.add_argument("--raw-root", help="optional pinned HTTPS URL for corpus files missing locally")
    parser.add_argument("--reuse-unchanged", type=Path, help="prior unchanged-build output parent, indexed by version")
    parser.add_argument("--jobs", "-j", type=int, default=4)
    parser.add_argument("--min-free-gib", type=int, default=5)
    parser.add_argument("--fd-budget", type=int, default=100000)
    parser.add_argument("--read-only-workspaces", action="store_true",
                        help="use installed toolchains and cached package oleans without running Lake")
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--max-last-tier-hours", type=float,
                        help="gate the final tier using the preceding tier's statement timing")
    args = parser.parse_args()
    if (min(args.jobs, args.timeout, args.fd_budget) < 1 or args.min_free_gib < 0
            or (args.raw_root and not args.raw_root.startswith("https://"))):
        parser.error("invalid job, disk, timeout, fd, or HTTPS corpus option")
    tiers = [(name, Path(path)) for name, path in args.tier]
    if any(not MODULE.fullmatch(name) or "." in name for name, _ in tiers) or len(dict(tiers)) != len(tiers):
        parser.error("expected unique tier names without path separators")
    if args.max_last_tier_hours is not None and (len(tiers) < 2 or args.max_last_tier_hours <= 0):
        parser.error("the time gate requires at least two tiers and a positive limit")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "DONE").unlink(missing_ok=True)
    cache = args.reuse_unchanged or args.out / "unchanged"
    rows = []
    notes = ["Statements use the exported theorem stubs; proofs use the original solution files.",
             "Migration grades below are compilation only, not trusted statement/axiom grades."]
    active = []
    tier_labels = {}
    prior = None
    for name, manifest in tiers:
        modules = statement_manifest(manifest)
        if args.max_last_tier_hours is not None and name == tiers[-1][0]:
            count, seconds = prior
            estimate = seconds * len(modules) / count / 3600
            notes.append(f"{tier_label(name)} statements projected at {estimate:.2f} h from the previous tier.")
            if estimate > args.max_last_tier_hours:
                notes.append(f"{tier_label(name)} skipped: projection exceeds the time gate.")
                break
        active.append((name, manifest))
        seconds = 0
        for version in VERSIONS:
            result = build(args, name, "Statements", f"{name}-statements-{version}", version, modules, cache / version)
            if name not in tier_labels or "dependency_modules" in result:
                tier_labels[name] = statement_workload_label(name, result)
            summary = statement_summary(result["rows"].values())
            seconds += result["seconds"]
            rows.append((version, tier_labels[name], len(modules), summary["compiled"], "", "", "", "", "", "",
                         summary["statuses"].get("timeout", 0), result["seconds"]))
            report(args.out, rows, notes)
        prior = len(modules), seconds
        notes.append(f"{tier_labels[name]}: {len(VERSIONS) * len(modules) / seconds:.3f} statement-version checks/s "
                     f"including dependency build time (reused modules are cached).")
        report(args.out, rows, notes)
        (args.out / f"{name}-STATEMENTS-DONE").touch()

    for name, manifest in active:
        modules = proof_manifest(manifest)
        no_op = {}
        for version in VERSIONS:
            result = build(args, name, "Proofs unchanged", f"{name}-proofs-{version}", version, modules, cache / version)
            no_op[version] = result["rows"]
            counts = statement_summary(result["rows"].values())
            rows.append((version, tier_labels[name], "", "", len(modules), counts["compiled"], "", "", "", "",
                         counts["statuses"].get("timeout", 0), result["seconds"]))
            report(args.out, rows, notes)
        for old, new in upgrade_pairs(VERSIONS):
            eligible = [m for m in modules if no_op[old][m]["status"] == "ok"]
            failures = [m for m in eligible if no_op[new][m]["status"] != "ok"]
            pair = f"{old}-{new}"
            result = build(args, name, f"Rules {old} → {new}", f"{name}-rules-{pair}", new, failures,
                           args.out / "rules-build" / pair, REPO / "rules" / pair)
            unchanged, fixed, failed, timeouts = migration_counts(result["rows"].values())
            rows.append((f"{old} → {new}", tier_labels[name], "", "", len(modules), len(eligible) - len(failures),
                         len(eligible), unchanged, fixed, failed, timeouts, result["seconds"]))
            report(args.out, rows, notes)
    report(args.out, rows, notes)
    (args.out / "DONE").touch()


if __name__ == "__main__":
    main()
