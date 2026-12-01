#!/usr/bin/env python3
"""Reward for a proposed v4.34.0 migration of one file, from verifier (compile.py) results.

  score(before, after, res_before, res_after, rules=None) -> (reward, info)

  before/after      original v4.33.1 source / proposed v4.34.0 source
  res_before        compile.py result of `before` on v4.34.0 (the breakage being fixed)
  res_after         compile.py result of `after` on v4.34.0

Hard gates (reward 0):
  * a forbidden construct appears more often than in `before` (sorry, admit, native_decide,
    axiom, implemented_by, extern, unsafe, debug.skipKernelTC, ...): no cheating the checker;
  * the statement of `solution` / theorem headers changed beyond the mechanical rename rules;
  * compile timed out.
Otherwise:
  compiles cleanly                 1.0 - diff penalty (<= 0.1, by fraction of lines changed)
  still failing                    0.3 * fraction of the original errors removed, minus 0.1
                                   per error not present before (floored at 0)

CLI: scripts/reward.py --env ENV_v4.34.0 [--rules DIR] BEFORE AFTER  -> JSON {reward, ...}
"""
import argparse, difflib, json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from apply_rules import Rules, apply, code_spans

FORBIDDEN = ["sorry", "admit", "native_decide", "axiom", "implemented_by", "extern", "unsafe",
             "debug.skipKernelTC", "Lean.ofReduceBool", "Lean.trustCompiler", "decide := true"]
HEADER = re.compile(r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*"
                    r"(theorem|lemma)\s+(\S+)(.*?):=", re.M | re.S)

def strip_comments(src):
    return " ".join(src[s:e] for s, e in code_spans(src))

def forbidden_counts(src):
    code = strip_comments(src)
    return {w: len(re.findall(rf"(?<![\w.]){re.escape(w)}(?![\w'])", code)) for w in FORBIDDEN}

def headers(src):
    norm = lambda s: re.sub(r"\s+", " ", s).strip()
    return {name: norm(body) for _, name, body in HEADER.findall(strip_comments(src))}

def error_keys(res):
    return [re.sub(r"\s+", " ", (str(e.get("msg", "")) if isinstance(e, dict) else str(e)).split("\n")[0])[:200]
            for e in res.get("errors", [])]

def score(before, after, res_before, res_after, rules=None):
    info = {}
    fb, fa = forbidden_counts(before), forbidden_counts(after)
    added = {w: fa[w] - fb[w] for w in FORBIDDEN if fa[w] > fb[w]}
    if added:
        return 0.0, {"gate": "forbidden", "added": added}
    expected = apply(before, rules)[0] if rules else before
    hb, ha, he = headers(before), headers(after), headers(expected)
    changed = [n for n in hb if ha.get(n) not in (hb[n], he.get(n))]
    if changed:
        return 0.0, {"gate": "statement_changed", "theorems": changed[:5]}
    if res_after.get("timeout"):
        return 0.0, {"gate": "timeout"}
    a, b = before.splitlines(), after.splitlines()
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    changed_lines = sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal")
    info["changed_lines"] = changed_lines
    if res_after.get("ok"):
        return round(1.0 - min(0.1, 0.1 * changed_lines / max(1, len(a))), 4), {**info, "ok": True}
    eb, ea = error_keys(res_before), error_keys(res_after)
    fixed = sum(1 for e in eb if e not in ea)
    new = sum(1 for e in ea if e not in eb)
    r = 0.3 * fixed / max(1, len(eb)) - 0.1 * new
    return round(max(0.0, r), 4), {**info, "ok": False, "fixed": fixed, "new_errors": new}

def main():
    from compile import compile_one
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", required=True); ap.add_argument("--rules")
    ap.add_argument("--timeout", type=float, default=600)
    ap.add_argument("before"); ap.add_argument("after")
    a = ap.parse_args()
    env = os.path.abspath(a.env)
    rb, ra = compile_one(env, a.before, a.timeout), compile_one(env, a.after, a.timeout)
    rules = Rules(a.rules, {"removed_alias", "new_deprecation"}) if a.rules else None
    r, info = score(open(a.before).read(), open(a.after).read(), rb, ra, rules)
    print(json.dumps({"reward": r, **info, "errors_after": ra["errors"][:20]}))

if __name__ == "__main__":
    main()
