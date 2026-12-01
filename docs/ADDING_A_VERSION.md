# Adding a new version pair (e.g. v4.34.0 -> v4.34.1)

1. **Workspaces.** `env/setup_env.sh ROOT CORPUS_SRC vA vB` builds one Lake workspace per version with
   prebuilt Mathlib. On Slurm, use `cluster/setup_env.sbatch`.
2. **Dump names and deprecations** in each workspace:
   `DEPRECATIONS_OUT=dep.json lake env lean lean/Deprecations.lean` and
   `NAMES_OUT=names.txt lake env lean lean/Names.lean`.
3. **Build the rule set:**
   `scripts/build_rules.py --old vA --new vB --notes DIR --out rules/vA-vB`
   This writes the rename tables, removed names, `imports-vA.json` / `imports-vB.json` and
   `decl2mod-vB.tsv.gz`. Optionally add `versions.json` `{"from": "vA", "to": "vB"}`; otherwise the
   directory name is used. Also run `scripts/binder_changes.py` and `scripts/removal_hints.py`.
4. **Read the release notes** (Lean and Mathlib) and add hand rules to `arg_rules.jsonl` for API changes
   the generators can't see, such as new explicit arguments or reordered parameters.
5. **Baseline:** `scripts/eval_baseline.py --rules rules/vA-vB ...` on a held-out file list. Then run
   `scripts/upgrade.py --from vA --to vB ...` on a sample, read `failing.jsonl`, and turn repeated
   error patterns into rules or fixers. Add a rule only when it makes nothing worse on every corpus
   file that uses the changed name.
6. **Model:** pass `--model-cmd '<sampler> --from {from} --to {to} --in {in} --out {out}'`. The same
   adapter can be used across pairs. Fine-tune on the new pair's verified pairs when there are enough.
