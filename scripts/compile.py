#!/usr/bin/env python3
"""Compile Lean files against one version's workspace and record the outcome as JSON lines.

  scripts/compile.py --env ENV_DIR [-j N] [--timeout S] FILE... > results.jsonl
  scripts/compile.py --env ENV_DIR --list files.txt

Each line: {"file", "ok", "errors": [{"line","col","msg"}], "n_warnings",
"deprecations": [...], "seconds", "max_rss_kb", "timeout"}.
`ok` means lean exited 0 with no error messages (warnings allowed); `sorry` is
reported as a warning by Lean, so callers decide whether it counts.
"""
import argparse, concurrent.futures as cf, json, os, resource, subprocess, sys, time

def lean_cmd(env):
    lake = os.path.join(os.environ.get("ELAN_HOME", os.path.expanduser("~/.elan")), "bin", "lake")
    return [lake, "env", "lean", "--json"]

def compile_one(env, path, timeout):
    t0 = time.time()
    try:
        p = subprocess.run(lean_cmd(env) + [os.path.abspath(path)], cwd=env,
                           capture_output=True, text=True, timeout=timeout)
        out, err, code, to = p.stdout, p.stderr, p.returncode, False
    except subprocess.TimeoutExpired as e:
        out, code, to = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), -1, True
        err = ""
    errors, warns, deps = [], 0, []
    for line in out.splitlines():
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            if line.strip():
                errors.append({"line": 0, "col": 0, "msg": line.strip()})
            continue
        sev, msg = m.get("severity"), m.get("data", "")
        pos = m.get("pos") or {}
        if sev == "error":
            errors.append({"line": pos.get("line", 0), "col": pos.get("column", 0), "msg": msg})
        elif sev == "warning":
            warns += 1
            if "deprecated" in msg:
                deps.append({"line": pos.get("line", 0), "col": pos.get("column", 0), "msg": msg})
    if code not in (0, -1) and not errors:
        errors.append({"line": 0, "col": 0, "msg": f"lean exited {code}: " + (err.strip()[-2000:] or "no output")})
    rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return {"file": path, "ok": code == 0 and not errors and not to, "errors": errors,
            "n_warnings": warns, "deprecations": deps, "seconds": round(time.time() - t0, 2),
            "max_rss_kb": rss, "timeout": to}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", required=True, help="workspace dir, e.g. env/v4.34.0")
    ap.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    ap.add_argument("--timeout", type=float, default=600)
    ap.add_argument("--list", help="file with one path per line")
    ap.add_argument("files", nargs="*")
    a = ap.parse_args()
    files = list(a.files)
    if a.list:
        files += [l.strip() for l in open(a.list) if l.strip()]
    env = os.path.abspath(a.env)
    with cf.ThreadPoolExecutor(a.j) as ex:
        for r in ex.map(lambda f: compile_one(env, f, a.timeout), files):
            print(json.dumps(r), flush=True)

if __name__ == "__main__":
    main()
