# Cross-version Lean migration evaluation

The evaluator compares no edits with deterministic rules for three adjacent
Lean/Mathlib upgrades: v4.33.1 → v4.34.0, v4.34.0 → v4.34.1, and
v4.34.1 → v4.35.0. Use `--versions` to select a consecutive subset.
To extend the sequence, add a supported release, its workspace, and its rules.
Each rule set comes from a direct source/target diff, not chained rules.

See the aggregate [report card](REPORT_CARD.md) ([CSV](REPORT_CARD.csv)).

## Run it

```sh
env/setup_env.sh "$ENVS" "$CORPUS" v4.33.1 v4.34.0 v4.34.1 v4.35.0
python3 scripts/check_statements.py --env-root "$ENVS" --src "$CORPUS" \
  --manifest "$STATEMENT_MANIFEST" --out "$RESULTS/statements" -j 4
python3 scripts/eval_pairs.py --env-root "$ENVS" --source "v4.33.1=$CORPUS" \
  --manifest "$PROOF_MANIFEST" --out "$RESULTS/proofs" -j 4
```

Use an exported Formalpedia `envs/<revision>` directory for `CORPUS`. Its
`Theorems/` entries already use `sorry` for the proof; the statement checker
compiles those files as exported, together with their local dependencies. It
does not count blocked dependencies as successful declarations. Omit
`--manifest` to check every statement in that export tree; use `--versions`
to select workspaces. Run separately for each export tree. This can be a
large build.

For a manifest of standalone statements, add `--batch-size 2000 -j 1`
to reuse the imported Lean environment across files with the same imports.
Each file keeps its own module name, imports, and command state. The fast path
does not union imports across files, which could make missing imports look
compatible. Use the default dependency-aware mode for corpus imports or for
files with process-wide initialization commands.

### Statement tiers

Formalpedia's 2026-12-06 export
(`ef790bb145cacdbbc0cf5099ebbe1f52f0795d9e`) has **1,090,955** statements
and **267,896** definitions in its default v4.33.1 tree, up from
**514,419** statements and **155,265** definitions. Other export trees are
separate populations on older Lean versions.

Use the [pinned adapter manifests](https://github.com/marwahaha/universal-lean-adapter/pull/5)
with the export above. Small, Medium, Large, and Full keep the 1k, 10k, 100k,
and full manifest IDs. These manifest sizes count files across Definitions,
Theorems, and Solutions; the report card shows public-dev counts for each
file kind. Only the first three tiers' development lists are public; use
the organizer's allotted private lists for hidden test or full-split scores.
The statement checker scores `Theorems/` entries. The report-card driver also
scores sampled `Definitions/` as primary type checks, and `Solutions/` as
secondary proof checks. All three stages reuse the same version-specific
dependency build directory. The Markdown report links to the type failure
JSONL for each version and to regressions between adjacent versions; blocked
modules include the diagnostic of the blocking dependency when available.

```sh
for tier in 1k 10k 100k; do
  python3 scripts/check_statements.py --env-root "$ENVS" --src "$CORPUS" \
    --manifest "$ADAPTER/benchmarks/tiers/$tier-dev.txt" --out "$RESULTS/$tier-dev" -j 1
done
```

Do not use standalone batching for a tier with corpus imports. Omitting
`--manifest` checks all statements in that environment without distinguishing
development from test membership.

To run the public tiers unattended, check statements on all four releases
first, then unchanged solutions, then rules on source-eligible failed proofs:

```sh
nohup nice -n 19 python3 scripts/run_report_card.py --src "$CORPUS" \
  --env-root "$ENVS" --out "$RESULTS/public" -j 4 \
  --tier 1k-dev "$ADAPTER/benchmarks/tiers/1k-dev.txt" \
  --tier 10k-dev "$ADAPTER/benchmarks/tiers/10k-dev.txt" \
  --tier 100k-dev "$ADAPTER/benchmarks/tiers/100k-dev.txt" \
  --max-last-tier-hours 8 > "$RESULTS/public.log" 2>&1 &
```

The driver updates its Markdown and CSV after each completed build and writes a
`DONE` marker on completion. It reuses unchanged dependency builds across tiers
and stages. Resume only with the same pinned corpus, toolchains and manifests.
The time gate extrapolates statement-check timing, not proof migration timing.
The driver skips editor artifacts and stops launching compilation below its
free disk floor (5 GiB by default). To reuse cached Mathlib workspaces without
running Lake in them, add `--read-only-workspaces`.

### Proof migration

Each manifest row is JSON, e.g. `{"module":"Solutions.Sol_Example"}`; the
statement manifest uses `Theorems.*`. Use standalone proofs that import only
Mathlib and its dependencies for the proof evaluator. Repeat `--source
VERSION=DIR` to use a version-specific source tree. The evaluator compiles
provided text on its source version; if a later source file isn't provided,
it uses only text that passed the previous adjacent pair's target compile.
Each outgoing pair gets the same source cohort and its own target-specific
rules. The evaluator labels provenance and reports ineligible rows separately.

The rules baseline first checks the unchanged text. It tries renames,
argument edits and import restoration only on failures. The original
v4.33.1 → v4.34.0 pair also uses its existing compiler-error fixers; other
pairs don't run those 4.34.0-specific fixers. Results include per-module
JSONL, a Markdown table and success matrix, and a JSON summary with error counts and an
intersection of the source-eligible cohorts. That intersection can favor
easier cases when using prior-pair outputs.

`report-card.md` and `report-card.csv` give one row per pair and tier. Set
`--tier` to name the proof manifest and repeat `--tier-manifest TIER=PATH`
for nested proof subsets; each proof is compiled once per pair. For trusted
inputs, `--grade-proofs` audits the named declaration (default `solution`) for
transitive axioms, including rejection of `sorryAx`. With
`--references DIR`, it compares against the named theorem in
`DIR/<target-version>/<proof-module-path>.lean` on the target toolchain.
Statement comparisons require trusted reference types that use only imported
constants. The grades show passed/checked; missing or unsupported references
do not receive a statement grade. This audit is not an untrusted contest judge.

## Prove2Me pilot

The pilot uses Formalpedia's 2026-11-25 public snapshot
(`23dde03139629c74068c21e133aab22c3a0be35b`, `envs/0df444a`). From a
sorted list of solution files shuffled with seed 33435, we selected the first
120 accepted proofs with matching statement stubs, standalone imports, and
proof sources at most 100 KB. We excluded the existing migration evaluation
modules. In the newer pairs only verified text from the preceding pair was
available; no external fixes or model runs were used.

### Statement types

| Lean/Mathlib | Statements | Compiled | Not compiled |
|---|---:|---:|---:|
| v4.33.1 | 120 | 120 | 0 |
| v4.34.0 | 120 | 120 | 0 |
| v4.34.1 | 120 | 120 | 0 |
| v4.35.0 | 120 | 120 | 0 |

No errors occurred in this statement sample. It does not establish that all
514,419 statements in this export tree (or the other Formalpedia trees)
compile; those checks were not run. Each version took roughly 3–4 minutes on
four cores for the 120 standalone statements.
