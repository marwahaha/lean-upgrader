#!/usr/bin/env python3
"""For constants removed without a deprecated alias, find the Mathlib commit that removed them.

  scripts/removal_hints.py MATHLIB_GIT OLD_TAG NEW_TAG removed.txt > removal_hints.jsonl

One `git log -p` pass: a declaration line deleted (`-theorem foo`) in a commit is attributed
to that commit. The commit message often has migration instructions (e.g. #41427); these
hints are fed to the model alongside the compiler errors.
"""
import json, re, subprocess, sys
repo, old, new, removed = sys.argv[1:5]
want = {}
for n in open(removed):
    n = n.strip()
    if n:
        want.setdefault(n.split(".")[-1], []).append(n)
DECL = re.compile(r"^-\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable|nonrec)\s+)*"
                  r"(?:theorem|lemma|def|abbrev|instance|structure|class|inductive)\s+([^\s:({\[]+)")
log = subprocess.run(["git", "-C", repo, "log", "-p", "--no-color", "--format=@@COMMIT %h%n%B@@END",
                      f"{old}..{new}", "--", "Mathlib"], capture_output=True, text=True).stdout
found = {}
for chunk in log.split("@@COMMIT ")[1:]:
    head, _, diff = chunk.partition("@@END")
    sha, _, msg = head.partition("\n")
    for line in diff.splitlines():
        m = DECL.match(line)
        if m:
            last = m.group(1).split(".")[-1]
            for full in want.get(last, ()):
                found.setdefault(full, {"name": full, "commit": sha, "message": msg.strip()[:1500]})
for n in sorted(found.values(), key=lambda r: r["name"]):
    print(json.dumps(n))
print(f"{len(found)}/{sum(map(len, want.values()))} attributed", file=sys.stderr)
