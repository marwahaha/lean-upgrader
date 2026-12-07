# Prove2Me migration contest proposal

**Task.** Given an accepted Formalpedia proof that independently compiles on
Lean/Mathlib A, return a proof of the same theorem on B. Start with all six
forward pairs in [Cross-version evaluation](EVAL_PAIRS.md); each pair uses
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

**Split and score.** Publish a development set; keep test task selection and
reference migrations hidden until scoring. Group alternate proofs and related
problems in the same split to reduce leakage, and disclose that the original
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
