# lean-upgrade

A version-aware system for upgrading Lean 4 / Mathlib projects from one release to the next. It applies
rules first, then compiler-error fixers, then a fine-tuned open-weight model as a fallback. **No output
is accepted unless the target Lean compiles it** with no new `sorry`, `axiom`, `native_decide` or other
forbidden construct.

Supported pairs: `v4.33.1 -> v4.34.0` (`rules/v4.33.1-v4.34.0`). Next: `v4.34.0 -> v4.34.1`.

- [docs/PROCESS.md](docs/PROCESS.md): how the pipeline works, report statuses, results so far
- [docs/FUTURE_WORK.md](docs/FUTURE_WORK.md): next version pairs, model and rule ideas
- [docs/ADDING_A_VERSION.md](docs/ADDING_A_VERSION.md): how to build the rules for a new version pair
- [docs/TRAINING.md](docs/TRAINING.md): the model, its training data and how to sample it
- [PLAN.md](PLAN.md): the original plan and progress checklist

## Quick start

```sh
# 1. Lake workspaces for both versions with prebuilt Mathlib (the project is mounted as Lean libs)
env/setup_env.sh ~/work/env /path/to/project v4.33.1 v4.34.0

# 2. Upgrade: rules + fixers only
scripts/upgrade.py --from v4.33.1 --to v4.34.0 \
  --ws ~/work/env/v4.34.0 --src /path/to/project --out out --targets MyLib -j 30

# 3. With the model fallback (any command that turns {in} rows into {out} candidates)
ALPHA_HOST=user@gpu-login scripts/upgrade.py --from v4.33.1 --to v4.34.0 \
  --ws ~/work/env/v4.34.0 --src /path/to/project --out out --targets MyLib \
  --model-cmd 'scripts/alpha_model.sh {in} {out} {from} {to}' --rounds 2
```

Results are written to `out/report.json`, `out/failing.jsonl` and `out/src/` (the migrated tree).

## Layout

| Path | What |
|---|---|
| `rules/<from>-<to>/` | rule set for one version pair: renames, removed names, argument and binder changes, import maps |
| `scripts/upgrade.py` | the end-to-end command: rules, compile, fixers, model, verify, rebuild, report |
| `scripts/dag_build.py` | build a project in import-DAG order on the target version, applying rules and fixers |
| `scripts/apply_rules.py` | apply a rule set to Lean files |
| `scripts/decl_imports.py`, `import_closure.py`, `removal_hints.py` | compiler-error-driven fixers |
| `scripts/reward.py`, `verify_fix.py` | verifier and reward (compile result + forbidden-construct check) |
| `scripts/eval_baseline.py` | rules-only score on a held-out list |
| `scripts/eval_pairs.py`, `check_statements.py` | [cross-version migration and tiered statement checks](docs/EVAL_PAIRS.md) |
| `scripts/build_rules.py`, `binder_changes.py`, `type_successors.py` | generate rule sets from two Mathlib versions |
| `lean/` | Lean scripts that dump names and deprecations from a workspace |
| `env/`, `cluster/` | workspace setup (local and Slurm) |
| `scripts/alpha_model.sh` | `--model-cmd` hook that runs the sampler on a Slurm GPU cluster |
| `overrides/` | example hand fixes, tried before rules |
