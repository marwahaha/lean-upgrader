#!/usr/bin/env python3
"""Pick a reproducible random sample of corpus files.

  scripts/sample.py CORPUS_DIR -n 100 [--kind Solutions] [--mathlib-only] [--seed 0]

--mathlib-only keeps files whose only imports are Mathlib/Std/Lean modules, which
compile without first building the corpus's own Definitions DAG.
"""
import argparse, os, random, re

IMPORT = re.compile(r"^\s*(?:public\s+)?(?:meta\s+)?import\s+(?:all\s+)?(\S+)", re.M)

def mathlib_only(text):
    return all(m.split(".")[0] in ("Mathlib", "Std", "Lean", "Batteries", "Aesop", "Qq", "Plausible")
               for m in IMPORT.findall(text))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("-n", type=int, default=100)
    ap.add_argument("--kind", default="Solutions", choices=["Solutions", "Theorems", "Definitions"])
    ap.add_argument("--mathlib-only", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    d = os.path.join(a.corpus, a.kind)
    names = sorted(os.listdir(d))
    random.Random(a.seed).shuffle(names)
    k = 0
    for n in names:
        p = os.path.join(d, n)
        if a.mathlib_only and not mathlib_only(open(p, errors="ignore").read()):
            continue
        print(p)
        k += 1
        if k >= a.n:
            break

if __name__ == "__main__":
    main()
