"""Merge pairs/todo across migration runs: newest record per module wins; drop todos for modules later fixed."""
import argparse, glob, json, os

ap = argparse.ArgumentParser()
ap.add_argument("--runs", default=os.path.expanduser("~/lean-migrate/build/v4.34.0"))
ap.add_argument("--out", default=os.path.expanduser("~/lean-migrate/out/migration"))
a = ap.parse_args()
pairs, todo = {}, {}
for d in sorted(glob.glob(os.path.join(a.runs, "*")), key=lambda p: int(os.path.basename(p)) if os.path.basename(p).isdigit() else 0):
    for name, store, key in (("pairs.jsonl", pairs, "file"), ("todo.jsonl", todo, "module")):
        p = os.path.join(d, name)
        if not os.path.exists(p): continue
        for l in open(p):
            try: r = json.loads(l)
            except json.JSONDecodeError: continue
            store[r[key]] = r
            (todo if store is pairs else pairs).pop(r[key], None)
os.makedirs(a.out, exist_ok=True)
for name, store in (("pairs.jsonl", pairs), ("todo.jsonl", todo)):
    with open(os.path.join(a.out, name + ".tmp"), "w") as f:
        for r in store.values(): f.write(json.dumps(r) + "\n")
    os.replace(os.path.join(a.out, name + ".tmp"), os.path.join(a.out, name))
src = {}
for r in pairs.values(): src[r.get("source", "?")] = src.get(r.get("source", "?"), 0) + 1
print(json.dumps({"pairs": len(pairs), "todo": len(todo), "pair_sources": src}))
