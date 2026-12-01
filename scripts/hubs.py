#!/usr/bin/env python3
"""Rank failed modules by how many modules they block, from dag_build --log files.
  scripts/hubs.py build.jsonl... > hubs.jsonl     {"module","status","blocked","errors"}, most-blocking first
Fixing these first unblocks the most of the corpus; they are the model's priority queue."""
import json, sys, collections
failed, blocked = {}, collections.Counter()
for p in sys.argv[1:]:
    for l in open(p):
        r = json.loads(l)
        if r["status"] == "blocked": blocked[r["by"]] += 1
        elif r["status"] in ("error", "timeout", "needs_model"): failed[r["module"]] = r
        else: failed.pop(r["module"], None)
for m in sorted(failed, key=lambda m: -blocked[m]):
    r = failed[m]
    print(json.dumps({"module": m, "status": r["status"], "blocked": blocked[m], "errors": r.get("errors", [])}))
