#!/usr/bin/env python3
"""Successors for removed or re-stated constants, by type: an old name whose exact type is now
carried by exactly one other new name (that is itself new or changed) is a rename.
  scripts/type_successors.py types-OLD.tsv types-NEW.tsv renames.jsonl > type_renames.jsonl
Inputs from lean/Types.lean; names already in renames.jsonl are skipped. Finds e.g.
Finsupp.mapDomain_apply -> Finsupp.mapDomain_apply_of_injective (old name reused for a new lemma)."""
import collections, json, sys
def load(p):
    d = {}
    for l in open(p):
        n, k, h = l.rstrip("\n").split("\t"); d[n] = (k, h)
    return d
old, new = load(sys.argv[1]), load(sys.argv[2])
known = {json.loads(l)["old"] for l in open(sys.argv[3])}
by_hash = collections.defaultdict(list)
for n, (k, h) in new.items():
    if old.get(n) != (k, h): by_hash[(k, h)].append(n)
for n, kh in old.items():
    if n in known or new.get(n) == kh or kh[0] == "o": continue
    c = [m for m in by_hash.get(kh, []) if m != n]
    if len(c) == 1:
        print(json.dumps({"old": n, "new": c[0], "kind": "type_match", "old_exists": n in new}))
