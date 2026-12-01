#!/usr/bin/env python3
"""Upgrade a Lean project from one Lean/Mathlib version to the next (--from/--to, default v4.33.1 -> v4.34.0):
rules first, then an optional model fallback, with every output accepted only if the target Lean compiles it
with no new forbidden constructs. Rules live in rules/<from>-<to>/.

  scripts/upgrade.py --from v4.33.1 --to v4.34.0 --ws WS_TARGET --src PROJECT_SOURCE --out OUT
                     [--targets A B] [-j 30] [--model-cmd 'CMD'] [--rounds 2] [--overrides DIR]

OUT/src      migrated tree (files that still fail keep their original text)
OUT/build    .oleans of the migrated tree
OUT/model    accepted model fixes (used as overrides on later rounds)
OUT/report.json  per-status counts and the success rate; OUT/failing.jsonl rows {module, after, errors}

--model-cmd is a shell command with {in}, {out}, {from} and {to} placeholders: {in} holds the failing rows {module, after, errors},
and it must write candidates {module, candidate_idx, text} to {out}. Each candidate is compiled against OUT/build;
the first clean one with no new forbidden constructs wins, then blocked dependents are rebuilt."""
import argparse, json, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from reward import forbidden_counts

OK = ("ok", "cached", "unchanged_ok", "ok_cleaned", "unchanged_ok_rules_broke")

def dag(a, rnd, overrides):
    log = os.path.join(a.out, f"build.{rnd}.jsonl")
    for f in ("pairs", "todo"):
        p = os.path.join(a.out, f"{f}.{rnd}.jsonl")
        if os.path.exists(p): os.remove(p)
    cmd = [sys.executable, os.path.join(HERE, "dag_build.py"), "--ws", a.ws, "--src", a.src,
           "--out", os.path.join(a.out, "build"), "--targets", *a.targets, "--log", log, "-j", str(a.j),
           "--fd-budget", str(a.fd_budget), "--migrate", a.rules, "--mig-src", os.path.join(a.out, "src"),
           "--pairs", os.path.join(a.out, f"pairs.{rnd}.jsonl"), "--todo", os.path.join(a.out, f"todo.{rnd}.jsonl")]
    if overrides: cmd += ["--overrides", overrides]
    if a.only: cmd += ["--only", a.only]
    subprocess.run(cmd, check=True)
    st = {}
    for l in open(log):
        try: r = json.loads(l)
        except ValueError: continue
        st[r["module"]] = r
    return st

def lean_check(a, module, text):
    lake = os.path.join(os.environ.get("ELAN_HOME", os.path.expanduser("~/.elan")), "bin", "lake")
    lp = subprocess.run([lake, "env", "printenv", "LEAN_PATH"], cwd=a.ws, capture_output=True, text=True).stdout.strip()
    root = tempfile.mkdtemp(prefix="up-")
    try:
        dst = os.path.join(root, *module.split(".")) + ".lean"
        os.makedirs(os.path.dirname(dst)); open(dst, "w").write(text)
        try:
            p = subprocess.run([lake, "env", "lean", f"--root={root}", "--json", "-o", os.path.join(root, "o.olean"), dst],
                               cwd=a.ws, capture_output=True, text=True, timeout=a.timeout,
                               env={**os.environ, "LEAN_PATH": lp + ":" + os.path.abspath(os.path.join(a.out, "build"))})
        except subprocess.TimeoutExpired:
            return False, ["timeout"]
        errs = []
        for l in p.stdout.splitlines():
            try: j = json.loads(l)
            except ValueError: continue
            if j.get("severity") == "error":
                pos = j.get("pos") or {}
                errs.append(f'{pos.get("line", 0)}:{pos.get("column", 0)}: ' + j.get("data", "")[:500])
        return p.returncode == 0 and not errs, errs
    finally:
        shutil.rmtree(root, ignore_errors=True)

def model_round(a, rnd, todo_rows, mdir):
    """one batch call: --model-cmd gets {in} (rows) and {out} (candidates {module, candidate_idx, text})"""
    inp, outp = os.path.join(a.out, f"model_in.{rnd}.jsonl"), os.path.join(a.out, f"model_out.{rnd}.jsonl")
    with open(inp, "w") as g:
        for r in todo_rows: g.write(json.dumps(r) + "\n")
    if os.path.exists(outp): os.remove(outp)
    subprocess.run(a.model_cmd.format(**{"in": inp, "out": outp, "from": a.from_v, "to": a.to_v}), shell=True, check=True, timeout=a.model_timeout)
    cands = {}
    for l in open(outp):
        try: c = json.loads(l)
        except ValueError: continue
        cands.setdefault(c["module"], []).append(c)
    jobs = []
    for row in todo_rows:
        m = row["module"]
        fb = forbidden_counts(open(os.path.join(a.src, *m.split(".")) + ".lean").read())
        for c in sorted(cands.get(m, []), key=lambda c: c.get("candidate_idx", 0)):
            fa = forbidden_counts(c["text"])
            jobs.append((m, c, any(fa[w] > fb[w] for w in fa)))
    def check(job):
        return (False, None) if job[2] else lean_check(a, job[0], job[1]["text"])
    with ThreadPoolExecutor(max(1, a.model_j)) as ex:
        res = list(ex.map(check, jobs))
    won, log, accepted = 0, open(os.path.join(a.out, f"model_verified.{rnd}.jsonl"), "w"), set()
    for (m, c, bad), (ok, errs) in zip(jobs, res):
        rec = {"module": m, "candidate_idx": c.get("candidate_idx"), "ok": ok}
        rec.update({"reason": "forbidden"} if bad else {"errors": errs})
        log.write(json.dumps(rec) + "\n")
        if ok and m not in accepted:
            dst = os.path.join(mdir, *m.split(".")) + ".lean"
            os.makedirs(os.path.dirname(dst), exist_ok=True); open(dst, "w").write(c["text"])
            won += 1; accepted.add(m)
    log.close()
    print(f"round {rnd}: model fixed {won}/{len(todo_rows)}", file=sys.stderr)
    return won

def overlay(*dirs):
    """merge override dirs (later wins) into one tree for dag_build --overrides"""
    dirs = [d for d in dirs if d and os.path.isdir(d)]
    if len(dirs) <= 1: return dirs[0] if dirs else None
    out = os.path.join(os.path.dirname(dirs[-1]), "overrides.merged")
    shutil.rmtree(out, ignore_errors=True)
    for d in dirs: shutil.copytree(d, out, dirs_exist_ok=True)
    return out

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ws", required=True); ap.add_argument("--src", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--from", dest="from_v", default="v4.33.1", help="source Lean/Mathlib version")
    ap.add_argument("--to", dest="to_v", default="v4.34.0", help="target Lean/Mathlib version")
    ap.add_argument("--rules", help="rule set (default rules/<from>-<to>)")
    ap.add_argument("--targets", nargs="+", default=["Definitions", "Theorems", "Solutions"])
    ap.add_argument("--only"); ap.add_argument("-j", type=int, default=30); ap.add_argument("--fd-budget", type=int, default=4000000)
    ap.add_argument("--overrides", help="hand fixes, tried before rules")
    ap.add_argument("--model-cmd"); ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--model-j", type=int, default=8, help="parallel Lean compiles when verifying model candidates")
    ap.add_argument("--all-candidates", action="store_true", help="no-op: every candidate is compiled (in parallel, --model-j) and logged")
    ap.add_argument("--timeout", type=int, default=900); ap.add_argument("--model-timeout", type=int, default=3600)
    a = ap.parse_args()
    a.rules = a.rules or os.path.join(HERE, "..", "rules", f"{a.from_v}-{a.to_v}")
    if not os.path.isdir(a.rules):
        sys.exit(f"no rule set for {a.from_v} -> {a.to_v}: {a.rules}")
    a.ws, a.src, a.out, a.rules = map(os.path.abspath, (a.ws, a.src, a.out, a.rules))
    os.makedirs(a.out, exist_ok=True)
    mdir = os.path.join(a.out, "model"); os.makedirs(mdir, exist_ok=True)
    st = dag(a, 0, a.overrides)
    for rnd in range(1, a.rounds + 1 if a.model_cmd else 1):
        todo = [json.loads(l) for l in open(os.path.join(a.out, f"todo.{rnd-1}.jsonl"))]
        rows = [{"module": r["module"], "after": r["after"], "errors": r["errors"]} for r in todo]
        if not rows or not model_round(a, rnd, rows, mdir): break
        new = dag(a, rnd, overlay(a.overrides, mdir))
        st.update(new)
    for root, _, fs in os.walk(mdir):
        for f in fs:
            m = os.path.relpath(os.path.join(root, f), mdir)[:-len(".lean")].replace(os.sep, ".")
            if st.get(m, {}).get("status") == "fixed_by_override": st[m]["status"] = "fixed_by_model"
    counts = {}
    for r in st.values(): counts[r["status"]] = counts.get(r["status"], 0) + 1
    total_logged = len(st)
    bad = {k: v for k, v in counts.items() if not (k in OK or k.startswith("fixed_by_"))}
    rep = {"from": a.from_v, "to": a.to_v, "modules_logged": total_logged, "counts": counts, "failing": sum(bad.values())}
    fail = [m for m, r in st.items() if r["status"] not in OK and not r["status"].startswith("fixed_by_")]
    with open(os.path.join(a.out, "failing.jsonl"), "w") as g:
        for m in sorted(fail): g.write(json.dumps({"module": m, "status": st[m]["status"], "errors": st[m].get("errors"), "by": st[m].get("by")}) + "\n")
    json.dump(rep, open(os.path.join(a.out, "report.json"), "w"), indent=1)
    print(json.dumps(rep))

if __name__ == "__main__":
    main()
