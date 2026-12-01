#!/usr/bin/env python3
"""Constants whose explicit argument became implicit between versions (same binder names/order).
  scripts/binder_changes.py types-OLD.tsv types-NEW.tsv > rules/.../binder_changes.jsonl
Inputs from lean/Types.lean (4th column: leading binders). Each line:
  {"old": name, "kind": "explicit_to_named", "changes": [[i, b], ...]}  (i: 0-based among the old explicit args)
apply_rules then writes `f (b := x)` for `f x`, e.g. `MvPowerSeries.pderiv R i` -> `MvPowerSeries.pderiv (R := R) i`,
`DoubleCoset.eq K K g h` -> `DoubleCoset.eq (H := K) (K := K) (a := g) (b := h)`."""
import json, sys
def load(p):
    d = {}
    for l in open(p):
        c = l.rstrip("\n").split("\t")
        if len(c) == 4: d[c[0]] = [b.rsplit(":", 1) for b in c[3].split()]
    return d
old, new = load(sys.argv[1]), load(sys.argv[2])
for n, bo in old.items():
    bn = new.get(n)
    if not bn or len(bn) != len(bo) or [b[0] for b in bo] != [b[0] for b in bn]: continue
    ch = [i for i, (a, b) in enumerate(zip(bo, bn)) if a[1] != b[1]]
    if not ch or any(bo[i][1] != "x" or bn[i][1] not in "is" for i in ch): continue
    if any("✝" in bo[i][0] or bo[i][0] == "_" for i in ch): continue
    changes = [[sum(b[1] == "x" for b in bo[:i]), bo[i][0]] for i in ch]
    print(json.dumps({"old": n, "kind": "explicit_to_named", "changes": changes}))
