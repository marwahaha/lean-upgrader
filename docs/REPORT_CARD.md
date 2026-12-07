# Cross-version report card

## Proof migration smoke test

These six proof files are a smoke test, not a scored Formalpedia tier. Later source versions used verified outputs from the preceding adjacent pair where available. Proof compile counts are not statement-preservation or axiom grades.

| Pair | Tier | Total | Eligible | Compiles unchanged | Fixed by rules | Statement preserved | No sorry / axioms OK | Still failing | Timeout | Infrastructure |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v4.33.1 → v4.34.0 | six-file smoke | 6 | 6 | 3 | 1 | Not graded | Not graded | 2 | 0 | 0 |
| v4.34.0 → v4.34.1 | six-file smoke | 6 | 4 | 4 | 0 | Not graded | Not graded | 0 | 0 | 0 |
| v4.34.1 → v4.35.0 | six-file smoke | 6 | 4 | 4 | 0 | Not graded | Not graded | 0 | 0 | 0 |
| v4.33.1 → v4.34.1 | six-file smoke | 6 | 6 | 3 | 0 | Not graded | Not graded | 3 | 0 | 0 |
| v4.33.1 → v4.35.0 | six-file smoke | 6 | 6 | 3 | 0 | Not graded | Not graded | 3 | 0 | 0 |
| v4.34.0 → v4.35.0 | six-file smoke | 6 | 4 | 4 | 0 | Not graded | Not graded | 0 | 0 | 0 |

## Formalpedia statement checks

These are theorem stubs from the [pinned public development tiers](https://github.com/marwahaha/universal-lean-adapter/pull/5). Tier sizes count files, not statements; the public lists contain 99, 944, and 9,155 theorem stubs. No hidden test or full-database checks were run.

No public tier has a completed pass count on any of the four releases.
The 1k-dev run is building the dependency closure of its 99 theorem stubs:
14,963 modules, including the stubs themselves. The first v4.33.1
checkpoint completed 67 dependency modules in 597 seconds (0.112 modules/s
at one worker). This is build throughput, not theorem pass throughput.
The 10k-dev check is queued behind 1k-dev.

At that early rate, four serial builds of the 1k-dev dependency closure
would take roughly 148 hours. As a scale estimate, even ignoring additional
dependencies and assuming that rate held for the requested stubs alone,
100k-dev would take about 91 hours and all 1,090,955 theorem stubs about
10,800 hours. These are not measured tier runtimes; module complexity and
dependency sharing can change them substantially. The 100k-dev run has not
started; it requires an estimate of eight hours or less from 10k-dev.
