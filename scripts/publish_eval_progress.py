#!/usr/bin/env python3
"""Publish aggregate eval progress from a runner to a dedicated data branch."""

import argparse
import ast
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import time


STAGE = re.compile(r"([\w-]+)-(statements|definitions|proofs|rules)-(v[\d.]+)(?:-(v[\d.]+))?: "
                   r"\d+ roots, (\d+) modules including dependencies")
TICK = re.compile(r"\[\d+s\] \d+/\d+ ({.*}) files=\d+")
FIELDS = ("tier", "version", "stage", "done", "total")
RESULT_FIELDS = ("corpus_commit", "compile_counts")


def from_log(log):
    snapshot = None
    for line in log.splitlines():
        if match := STAGE.fullmatch(line):
            tier, stage, version, target, total = match.groups()
            label = {"statements": "Statements", "definitions": "Definitions", "proofs": "Proofs unchanged",
                     "rules": f"Rules {version} → {target}"}[stage]
            snapshot = dict(tier=tier, version=target or version, stage=label, done=0, total=int(total))
        elif snapshot and (match := TICK.fullmatch(line)):
            counts = ast.literal_eval(match[1])
            snapshot["done"] = min(sum(counts.values()), snapshot["total"])
        elif snapshot and line.startswith('{"modules":'):
            totals = json.loads(line)
            snapshot["done"] = min(totals["modules"], snapshot["total"])
    return snapshot


def snapshot(host, remote):
    log = shlex.quote(str(remote / "public.log"))
    data = shlex.quote(str(remote / "public" / "leaderboard.json"))
    command = f'if test -f {data}; then cat {data}; else tail -n 25000 {log}; fi'
    raw = subprocess.check_output(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                                   host, command], text=True, timeout=30)
    if raw.lstrip().startswith("{\n"):
        return json.loads(raw)["progress"]
    return from_log(raw)


def publish(site, branch, progress):
    has_stage = all(key in progress for key in FIELDS)
    if not has_stage and "compile_counts" not in progress:
        return

    def git(*args):
        return subprocess.check_output(["git", "-C", str(site), *args], text=True).strip()

    if git("branch", "--show-current") != branch or git("status", "--porcelain"):
        raise RuntimeError("progress publisher requires a clean dedicated worktree")
    path = site / "site" / "leaderboard.json"
    source = path.read_text(encoding="utf-8")
    previous = json.loads(source).get("progress", {})
    previous_results = {key: previous[key] for key in RESULT_FIELDS if key in previous}
    if "corpus_commit" in progress and progress["corpus_commit"] != previous.get("corpus_commit"):
        previous_results.pop("compile_counts", None)
    value = previous_results | {key: progress[key] for key in RESULT_FIELDS if key in progress}
    if has_stage:
        value.update({key: progress[key] for key in FIELDS})
    if {key: item for key, item in previous.items() if key != "updated_at"} == value:
        return
    if has_stage:
        value["updated_at"] = progress.get("updated_at") or datetime.now(timezone.utc).isoformat(timespec="seconds")
        summary = f"{value['tier']} · {value['version']} · {value['stage']}: {value['done']}/{value['total']}"
    else:
        summary = "public dev compile counts"
    line = "  \"progress\": " + json.dumps(value, ensure_ascii=False) + ",\n"
    source = re.sub(r'^  "progress": .*\n', "", source, count=1, flags=re.M)
    path.write_text(source.replace("{\n", "{\n" + line, 1), encoding="utf-8")
    git("add", "--", "site/leaderboard.json")
    git("commit", "-m", f"Update evaluation data: {summary}")
    git("push", "origin", f"HEAD:refs/heads/{branch}")
    print(summary, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--remote-dir", type=PurePosixPath, required=True)
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--interval", type=int, default=900)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not args.branch.startswith("devin/") or args.interval < 300 or args.host.startswith("-"):
        parser.error("expected a dedicated devin/ branch, normal SSH host, and interval of at least 300 seconds")
    while True:
        progress = snapshot(args.host, args.remote_dir)
        if progress is not None:
            publish(args.site, args.branch, progress)
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
