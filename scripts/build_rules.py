#!/usr/bin/env python3
"""Build the mechanical rename tables for a version pair from environment dumps.

Inputs (produced by lean/Deprecations.lean and lean/Names.lean in each workspace):
  deprecations-<old>.jsonl, deprecations-<new>.jsonl, names-<old>.txt, names-<new>.txt
  module-renames.txt (optional; "old/path.lean new/path.lean" per line, from git diff -M)

Outputs into --out:
  renames.jsonl   {"old","new","kind","since"} for constants
     kind=removed_alias  deprecated in <old>, gone in <new>: code using it breaks (hard fix)
     kind=new_deprecation deprecated only in <new>: still compiles, warns (soft fix)
  removed.txt     names in <old> but not <new> with no known replacement (needs model/human)
  modules.jsonl   {"old","new"} for Mathlib module renames (import lines)
"""
import argparse, json, os

def load_dep(p):
    return {j["old"]: j for j in map(json.loads, open(p))}

def load_names(p):
    return set(l.strip() for l in open(p) if l.strip())

def resolve(n, deps, names_new, limit=10):
    """Follow deprecation chains until a name that exists (non-deprecated) in the new env."""
    seen = set()
    while n in deps and deps[n].get("new") and n not in seen and limit:
        seen.add(n); n = deps[n]["new"]; limit -= 1
    return n if n in names_new else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notes", required=True)
    ap.add_argument("--old", default="v4.33.1")
    ap.add_argument("--new", default="v4.34.0")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    f = lambda s: os.path.join(a.notes, s)
    dold, dnew = load_dep(f(f"deprecations-{a.old}.jsonl")), load_dep(f(f"deprecations-{a.new}.jsonl"))
    nold, nnew = load_names(f(f"names-{a.old}.txt")), load_names(f(f"names-{a.new}.txt"))
    alld = {**dold, **dnew}
    os.makedirs(a.out, exist_ok=True)
    rows, unresolved = [], []
    for old in sorted(nold - nnew):
        tgt = resolve(old, alld, nnew)
        if tgt:
            rows.append({"old": old, "new": tgt, "kind": "removed_alias",
                         "since": (alld.get(old) or {}).get("since")})
        else:
            unresolved.append(old)
    for old in sorted(set(dnew) - set(dold)):
        tgt = resolve(old, dnew, nnew)
        if tgt and tgt != old:
            rows.append({"old": old, "new": tgt, "kind": "new_deprecation", "since": dnew[old].get("since")})
    with open(os.path.join(a.out, "renames.jsonl"), "w") as o:
        for r in rows:
            o.write(json.dumps(r) + "\n")
    with open(os.path.join(a.out, "removed.txt"), "w") as o:
        o.write("\n".join(unresolved) + "\n")
    mods = []
    mr = f("module-renames.txt")
    if os.path.exists(mr):
        for line in open(mr):
            o_, n_ = line.split()
            m = lambda p: p[:-5].replace("/", ".")
            mods.append({"old": m(o_), "new": m(n_)})
    with open(os.path.join(a.out, "modules.jsonl"), "w") as o:
        for r in mods:
            o.write(json.dumps(r) + "\n")
    from collections import Counter
    print(json.dumps({"renames": Counter(r["kind"] for r in rows), "removed_unresolved": len(unresolved),
                      "module_renames": len(mods)}))

if __name__ == "__main__":
    main()
