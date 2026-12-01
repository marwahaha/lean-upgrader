#!/usr/bin/env python3
"""Summarize migrate.py output dirs (or a parent of shard-* dirs): status counts, top errors."""
import collections, glob, json, os, re, sys
dirs = [d for a in sys.argv[1:] for d in (sorted(glob.glob(os.path.join(a, "shard-*"))) or [a])]
rs = [json.loads(l) for d in dirs for l in open(os.path.join(d, "results.jsonl"))]
print("files", len(rs))
for k, v in collections.Counter(r["status"] for r in rs).most_common():
    print(f"  {k:28s} {v}")
errs = collections.Counter()
for r in rs:
    for e in r.get("errors_after_rules") or r.get("errors_unchanged") or []:
        errs[re.sub(r"`[^`]*`", "`_`", e["msg"].splitlines()[0])[:100]] += 1
print("top errors after rules:")
for k, v in errs.most_common(15):
    print(f"  {v:5d} {k}")
print("pairs", sum(1 for d in dirs for _ in open(os.path.join(d, "pairs.jsonl"))))
