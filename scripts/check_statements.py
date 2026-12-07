#!/usr/bin/env python3
"""Compile exported Formalpedia theorem stubs in each Lean/Mathlib workspace."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from eval_pairs import MODULE, REPO, VERSIONS, LeanCompiler, error_kind, module_path, read_manifest
from apply_rules import code_spans


IMPORT = re.compile(r"^\s*(?:(?:public|private)\s+)?(?:meta\s+)?import\s+(?:all\s+)?([\w.']+)", re.M)
LOCAL_IMPORTS = {"Definitions", "Theorems", "Solutions"}


def statement_manifest(path):
    if path.suffix == ".jsonl":
        return read_manifest(path)
    modules = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("Theorems/"):
            continue
        module = line.removesuffix(".lean").replace("/", ".")
        if not line.endswith(".lean") or not MODULE.fullmatch(module):
            raise ValueError(f"invalid theorem path in {path}: {line!r}")
        modules.append(module)
    if not modules or len(set(modules)) != len(modules):
        raise ValueError(f"expected unique theorem paths in {path}")
    return modules


def batch_plan(src, modules, size):
    groups = defaultdict(list)
    for module in modules:
        path = src / module_path(module)
        text = path.read_text(encoding="utf-8")
        imports = [m for start, end in code_spans(text) for m in IMPORT.finditer(text, start, end)]
        if any(m[1].split(".")[0] in LOCAL_IMPORTS for m in imports):
            raise ValueError(f"{module} has a corpus import; use the dependency-aware mode without --batch-size")
        groups[tuple(m[0].strip() for m in imports)].append((module, path))
    return [group[i:i + size] for group in groups.values() for i in range(0, len(group), size)]


def batch_rows(src, compiler, batches, workers):
    def run(batch):
        if len(batch) == 1:
            module, path = batch[0]
            result = compiler(module, path.read_text(encoding="utf-8"))
            return [{"module": module, "status": result.status, "errors": result.errors}]
        with tempfile.TemporaryDirectory(prefix="statement-batch-") as tmp:
            manifest = Path(tmp) / "files.txt"
            manifest.write_text("".join(f"{path}\n" for _, path in batch))
            try:
                proc = subprocess.run(
                    [compiler.lean, "--run", str(REPO / "lean/BatchStatements.lean"),
                     str(src), str(manifest)],
                    cwd=compiler.workspace, env=compiler.env, capture_output=True, text=True, check=False,
                    timeout=max(compiler.timeout, 1800),
                )
            except subprocess.TimeoutExpired as exc:
                stdout = (exc.stdout or b"").decode(errors="replace")
            else:
                stdout = proc.stdout
        rows = []
        for line in stdout.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or "module" not in row:
                continue
            if row["module"] != batch[len(rows)][0] or row.get("status") not in {"ok", "error"}:
                break
            rows.append(row)
            if len(rows) == len(batch):
                break
        if len(rows) == len(batch):
            return rows
        print(f"recovering {len(batch) - len(rows)} unfinished batch rows", file=sys.stderr, flush=True)
        remaining = batch[len(rows):]
        middle = max(1, len(remaining) // 2)
        return rows + run(remaining[:middle]) + (run(remaining[middle:]) if middle < len(remaining) else [])

    results = {}
    total = sum(len(batch) for batch in batches)
    with ThreadPoolExecutor(workers) as pool:
        for rows in pool.map(run, batches):
            old_count = len(results)
            results.update({r["module"]: r for r in rows})
            if len(results) // 10_000 > old_count // 10_000:
                print(f"checked {len(results)}/{total} statements", file=sys.stderr, flush=True)
    return results


def statement_rows(modules, log):
    results = {}
    for line in log:
        row = json.loads(line)
        if row["module"].startswith("Theorems."):
            results[row["module"]] = row
    for module in modules:
        yield results.get(module, {"module": module, "status": "not_reported"})


def summarize(rows):
    counts = Counter()
    examples = defaultdict(list)
    for row in rows:
        status, module = row["status"], row["module"]
        if status == "ok":
            continue
        reasons = {error_kind(e) for e in row.get("errors", [])} if status == "error" else {status}
        for kind in sorted(reasons or {"other Lean error"}):
            counts[kind] += 1
            if len(examples[kind]) < 3:
                examples[kind].append(module)
    compiled = sum(row["status"] == "ok" for row in rows)
    return {"total": len(rows), "compiled": compiled, "not_compiled": len(rows) - compiled,
            "statuses": dict(Counter(row["status"] for row in rows)),
            "top_reasons": [{"kind": k, "statements": n, "examples": examples[k]}
                            for k, n in counts.most_common(5)]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", type=Path, required=True,
                    help="one Formalpedia envs/<revision> tree (Theorems and Definitions)")
    ap.add_argument("--env-root", type=Path, required=True)
    ap.add_argument("--versions", nargs="+", choices=VERSIONS, default=VERSIONS)
    ap.add_argument("--manifest", type=Path,
                    help="JSONL list of Theorems.* modules, or Formalpedia tier path list")
    ap.add_argument("--out", type=Path, required=True, help="new output directory")
    ap.add_argument("-j", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--fd-budget", type=int, default=100000)
    ap.add_argument("--batch-size", type=int,
                    help="reuse identical imports in batches of standalone theorem modules")
    a = ap.parse_args()
    if a.j < 1 or a.timeout <= 0 or a.fd_budget < 1:
        ap.error("expected positive -j, --timeout and --fd-budget")
    if a.batch_size is not None and (a.batch_size < 2 or not a.manifest):
        ap.error("--batch-size requires --manifest and a size of at least 2")
    src = a.src.resolve()
    if not all((src / kind).is_dir() for kind in ("Definitions", "Theorems")):
        ap.error("--src must contain Definitions/ and Theorems/")
    modules = (statement_manifest(a.manifest) if a.manifest else
               [".".join(p.relative_to(src).with_suffix("").parts)
                for p in sorted((src / "Theorems").rglob("*.lean"))])
    if not modules or any(not m.startswith("Theorems.") or not (src / module_path(m)).is_file()
                          for m in modules):
        ap.error("expected at least one existing Theorems module")
    batches = batch_plan(src, modules, a.batch_size) if a.batch_size else None
    out = a.out.resolve()
    out.mkdir(parents=True)
    only = out / "statements.txt"
    only.write_text("".join(f"{module_path(m)}\n" for m in modules))
    env = dict(os.environ)
    shim_dir = Path(env.get("ELAN_HOME", Path.home() / ".elan")) / "bin"
    env["PATH"] = str(shim_dir) + os.pathsep + env["PATH"]
    summaries = {}
    table = ["| Lean/Mathlib | Statements | Compiled | Not compiled |",
             "|---|---:|---:|---:|"]
    for version in a.versions:
        started = time.monotonic()
        workspace = (a.env_root / version).resolve()
        compiler = LeanCompiler(workspace, version, a.timeout)
        if batches:
            print(f"{version}: {len(modules)} statements in {len(batches)} batches", file=sys.stderr, flush=True)
            results = batch_rows(src, compiler, batches, a.j)
            rows = [results[m] for m in modules]
        else:
            build, log = out / version, out / f"{version}.build.jsonl"
            subprocess.run(
                [sys.executable, str(REPO / "scripts/dag_build.py"), "--src", str(src), "--ws", str(workspace),
                 "--out", str(build), "--log", str(log), "--only", str(only), "-j", str(a.j),
                 "--timeout", str(a.timeout), "--fd-budget", str(a.fd_budget),
                 "--targets", "Definitions", "Theorems", *(["Solutions"] if (src / "Solutions").is_dir() else [])],
                env=env, check=True,
            )
            with log.open() as f:
                rows = list(statement_rows(modules, f))
        with (out / f"{version}.jsonl").open("w") as f:
            for row in rows:
                print(json.dumps(row), file=f)
        summary = summaries[version] = summarize(rows)
        summary["seconds"] = round(time.monotonic() - started, 2)
        table.append(f"| {version} | {summary['total']} | {summary['compiled']} | {summary['not_compiled']} |")
        print(table[-1], flush=True)
    (out / "summary.json").write_text(json.dumps(summaries, indent=2) + "\n")
    (out / "summary.md").write_text("\n".join(table) + "\n")


if __name__ == "__main__":
    main()
