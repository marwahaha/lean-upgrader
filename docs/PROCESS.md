# How the upgrade works

The goal: take a Lean/Mathlib project written for version **A** and produce one that compiles on
version **B**, with a high fraction of files fixed automatically and **every accepted file proven to
compile** on B. The first version pair is `v4.33.1 -> v4.34.0`.

## Pipeline (per file, in dependency order)

1. **Overrides** (optional). A hand-written B version of a file, if one exists, is tried first.
2. **Mechanical rules** (`rules/<A>-<B>/`, `scripts/apply_rules.py`). Renames of constants, types and
   modules, deprecated aliases, argument and binder changes (implicit to explicit, new arguments), and
   import splits and moves. They are generated from the two Mathlib versions (see
   [ADDING_A_VERSION.md](ADDING_A_VERSION.md)), plus a few hand-written rules.
3. **Compile on B** (`scripts/dag_build.py`). Files are built in import-DAG order against B's Mathlib,
   so a file is only checked once everything it imports has been built.
4. **Compiler-error fixers** (`scripts/decl_imports.py`, `import_closure.py`, `removal_hints.py`). These
   are safe edits driven by the exact error text:
   - add the import that now declares a missing name
   - restore the source file's import closure
   - drop local copies of declarations B's Mathlib now provides
   - drop tactic lines that now fail with "No goals"
   - add missing instances
   Each fix is accepted only if the error count drops.
5. **Model fallback** (`--model-cmd`). Files that still fail are sent in one batch as rows
   `{module, after, errors}`, with the exact rules-applied text and its exact B errors. The model
   returns `k` full-file candidates per file.
6. **Verify every candidate** (`scripts/upgrade.py`, `scripts/reward.py`). A candidate is accepted
   only if B compiles it with 0 errors **and** it does not add any `sorry`, `admit`, `axiom`,
   `native_decide`, `implemented_by`, `extern`, `unsafe`, `debug.skipKernelTC`, `Lean.ofReduceBool`,
   `Lean.trustCompiler` or `decide := true` beyond what the source already had.
7. **Rebuild dependents.** Accepted fixes unblock the files that import them, so the DAG is rebuilt
   and the loop repeats for `--rounds` rounds.

Output: the migrated tree, `report.json` (counts per status and the success rate), `failing.jsonl`
(each remaining failure with its errors), and `model_verified.<round>.jsonl` (every candidate's result).

## Statuses in the report

| Status | Meaning |
|---|---|
| `unchanged_ok` / `cached` | compiles on B with no edits |
| `fixed_by_rules` | compiles after mechanical rules |
| `fixed_by_*errfix` | compiles after compiler-error fixers |
| `fixed_by_override` | a hand fix was used |
| `fixed_by_model` | a verified model candidate was accepted |
| `needs_model` | fails on its own after rules and fixers |
| `blocked` | an import failed, so it was not checked |
| `error` | build or tool error |

**Clean rate** = files that compile on B with no new forbidden constructs / all files.

## Model

The model is an open-weight prover (`Goedel-LM/Goedel-Prover-V2-8B`) with a LoRA adapter trained on
verified migration pairs. See [TRAINING.md](TRAINING.md). The sampler gets `--from`/`--to`, so one
model can serve many version pairs once it is trained with version-tagged data.

Training data come from the pipeline itself:
- every file that rules and fixers move from failing to compiling is a verified `(before, after)` pair
- hand fixes of high-impact "blocker roots" (files that many others import) are added as pairs
- verified model wins feed the next round (expert iteration)

Files whose *statement* had to change (for example adding a measurability hypothesis because a lemma
became false in B) are kept in a separate set marked `statement_change: true`. Evaluation modules are
never used for training.

## Where it runs

- **CPU box** (32+ cores): Lean compilation, the DAG build and candidate verification.
- **GPU cluster** (Slurm): model training and sampling. `scripts/alpha_model.sh` is the hook. It copies
  the failing rows to the cluster, runs `sbatch --wait` on the sampler and copies the candidates back.

## Results so far (v4.33.1 -> v4.34.0)

**Rules-only, 179 held-out evaluation files, no overrides**

| Split | Compiles |
|---|---|
| heldout | 54/54 |
| hard41 | 16/41 |
| hard84 | 46/84 |
| total | 116/179 |

**End-to-end with the model** on 190 files of one corpus shard:
- rules and fixers: 160/190
- R6 model: 10 of the 25 files left (8 tries each)
- total: **170/190 (89%)**
- of the 200 model candidates, 52 compiled, and none added a forbidden construct

The whole-corpus run (about 1.13M files, 4 shards) is in progress, and this section will be updated
with its result.
