#!/usr/bin/env python3
"""Rules-only baseline for eval modules: apply current rules + compiler-error fixers (no overrides), compile on v4.34.
  scripts/eval_baseline.py --ws WS --src SRC --rules RULES --extra-lib DIR --list modules.jsonl --out OUT.jsonl
modules.jsonl rows: {"module","split"}. Writes {module, split, rules_ok, errors_after_rules, after, status}."""
import argparse, json, os, subprocess, sys, tempfile, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apply_rules import Rules, apply, rule_versions
from import_closure import restore
import decl_imports

ap = argparse.ArgumentParser()
for k in ("--ws", "--src", "--rules", "--list", "--out"): ap.add_argument(k, required=True)
ap.add_argument("--extra-lib", action="append", default=[]); ap.add_argument("-j", type=int, default=8)
ap.add_argument("--timeout", type=int, default=1500)
a = ap.parse_args()
lp = subprocess.run(["lake", "env", "printenv", "LEAN_PATH"], cwd=a.ws, capture_output=True, text=True, check=True).stdout.strip()
lean = subprocess.run(["lake", "env", "sh", "-c", "command -v lean"], cwd=a.ws, capture_output=True, text=True, check=True).stdout.strip()
env = dict(os.environ, LEAN_PATH=":".join(a.extra_lib + [lp]))
rules = Rules(a.rules, {"removed_alias", "new_deprecation", "type_match"})
versions = rule_versions(a.rules)
imp = tuple(json.load(open(os.path.join(a.rules, f"imports-{v}.json"))) for v in versions)
didx = decl_imports.load(a.rules)
fixers = decl_imports.fixers_for_pair(versions, didx)

def run(m, text):
    root = tempfile.mkdtemp(prefix="eb-")
    f = os.path.join(root, *m.split(".")) + ".lean"
    os.makedirs(os.path.dirname(f)); open(f, "w").write(text)
    try:
        p = subprocess.run([lean, f"--root={root}", "--json", f], env=env, capture_output=True, text=True, timeout=a.timeout)
        outp, code = p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired:
        return False, ["0:0: timeout"]
    finally:
        subprocess.run(["rm", "-rf", root])
    errs = []
    for line in outp.splitlines():
        try:
            j = json.loads(line)
            if j.get("severity") == "error":
                pos = j.get("pos") or {}
                errs.append(f'{pos.get("line", 0)}:{pos.get("column", 0)}: ' + j.get("data", "")[:500])
        except json.JSONDecodeError:
            if line.strip(): errs.append(line.strip()[:500])
    return code == 0 and not errs, errs

def one(row):
    m = row["module"]
    before = open(os.path.join(a.src, *m.split(".")) + ".lean", newline="").read()
    ok0, errs0 = run(m, before)
    if any("object file" in e and "does not exist" in e for e in errs0):
        return dict(row, rules_ok=None, status="missing_dep", errors_after_rules=errs0[:5], after=before)
    if ok0:
        return dict(row, rules_ok=True, status="unchanged_ok", errors_after_rules=[], after=before)
    fixed, edits, _ = apply(before, rules)
    cands = [fixed] if edits else []
    restored, added = restore(fixed if edits else before, *imp)
    if added: cands.append(restored)
    errs = errs0
    for text in cands:
        ok, errs = run(m, text)
        if ok: return dict(row, rules_ok=True, status="fixed_by_rules", errors_after_rules=[], after=text)
    text = cands[-1] if cands else before
    tried = set()
    for _ in range(6):
        text2, added = decl_imports.add(text, errs, didx)
        if not added:
            for kind, fx in fixers:
                new, dropped = fx(text, errs, didx)
                if dropped and new != text and (kind, hash(new)) not in tried:
                    tried.add((kind, hash(new))); text2 = new; break
            else:
                break
        text = text2
        ok, errs = run(m, text)
        if ok: return dict(row, rules_ok=True, status="fixed_by_rules_errfix", errors_after_rules=[], after=text)
    if not cands and text == before:
        return dict(row, rules_ok=False, status="no_rule_edits", errors_after_rules=errs, after=before)
    return dict(row, rules_ok=False, status="needs_model", errors_after_rules=errs, after=text)

rows = [json.loads(l) for l in open(a.list) if l.strip()]
with open(a.out, "w") as out, cf.ThreadPoolExecutor(a.j) as ex:
    for i, r in enumerate(f.result() for f in cf.as_completed([ex.submit(one, r) for r in rows])):
        out.write(json.dumps(r) + "\n"); out.flush()
        print(i + 1, r["module"], r["status"], file=sys.stderr, flush=True)
