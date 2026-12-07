# Formalpedia migration benchmark

## Proposed proof-migration contest

**Task.** Given an accepted Formalpedia proof that independently compiles on
Lean/Mathlib A, return a proof of the same theorem on B. Start with the three
adjacent pairs in [Cross-version evaluation](EVAL_PAIRS.md); each pair uses
a direct rules baseline. Freeze the
Formalpedia revision, file hashes, dependency builds, Lean/Mathlib versions, and
verifier before opening the contest. Begin with standalone problems so a broken
imported project doesn't decide whether a submission passes.

**Judge.** Supply a trusted target statement for each task. The judge checks the
submitted declaration against that statement in the target environment, then
checks its transitive axioms against `propext`, `Classical.choice`, and
`Quot.sound`. Reject placeholders and untrusted declarations. Keep the expected
declaration under the judge's control and run untrusted submissions in an isolated,
offline environment. Compare elaborated types on the **same target version**:
raw expression hashes across releases are not an equivalence test. If the
original statement doesn't elaborate on B, use a separately reviewed target
statement or exclude that task from the proof-only track.

**Split and score.** Use the pinned development and hidden test tiers below.
Keep reference migrations hidden until scoring and disclose that the original
Formalpedia problems are public. Rank by pass@1 with identical compile and
wall-time budgets, reporting denominators and timeout counts separately for
each pair and macro-averaging the pair pass rates. Publish a second score on
the frozen subset where the rules baseline fails so unchanged proofs don't
dominate the ranking. Compare unchanged source, deterministic rules, and
rules plus model under the same verifier.

**Pilot.** The linked evaluation runs the unchanged and deterministic rules
baselines on accepted proofs. These are compilation counts, not contest
scores: the pilot does not yet enforce the trusted target-type or axiom checks.
Statement-only compilation detects API breakage but does not establish that an
accepted proof survives migration.
## Pinned benchmark manifests

The [tier summary](../benchmarks/tiers/summary.json) pins the public
Formalpedia export and Lean 4.33.1 source environment. Full DB means all
tracked `.lean` files under that environment’s `Definitions`, `Theorems`,
and `Solutions` directories, not files from other Lean versions.

The generator sorts the paths, then orders them once by a keyed BLAKE2b
digest using a fixed, private organizer seed. The 1k, 10k, and 100k tiers
are prefixes of that order; the full tier uses every file. Every fifth
position goes to dev and the others go to hidden test, so both splits
are nested independently. Paths are relative to the environment root.
Each list is sorted and hashed over its exact bytes (one path and one LF
per line). Tier sizes count dev and hidden test together; ranking uses
only hidden test.

The 1k, 10k, and 100k dev lists are public. Only counts and SHA-256
commitments are published for hidden test. The full dev list is also
kept private: publishing it would reveal the full test set as its
complement in the public corpus. The Lean files themselves are public;
it is the test membership that is hidden.

### Regenerate

Use the original 32-byte organizer seed to reproduce these commitments.
A different seed creates a different benchmark. Keep the seed, hidden
test lists, and full dev list outside the checkout and do not upload them
with a report.

```sh
REV=ef790bb145cacdbbc0cf5099ebbe1f52f0795d9e
git init ../formalpedia
git -C ../formalpedia fetch --depth=1 --filter=blob:none https://github.com/prove2me/formalpedia "$REV"
python3 scripts/make_tiers.py --corpus ../formalpedia --revision "$REV" \
  --seed-file "$HOME/private-benchmark/seed.bin" \
  --public-out "$HOME/regenerated-public-tiers" --private-out "$HOME/private-benchmark/regenerated"
diff -r benchmarks/tiers "$HOME/regenerated-public-tiers"
```

Generation reads Git trees without checking out proof contents. These
are manifests, not grading results: no method has been run against the
pinned tiers.
