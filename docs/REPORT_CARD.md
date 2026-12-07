# Cross-version report card

## Proof migration smoke test

These six proof files are a smoke test, not a scored Formalpedia tier. Later source versions used verified outputs from the preceding adjacent pair where available. Proof compile counts are not statement-preservation or axiom grades.

| Pair | Tier | Total | Eligible | Compiles unchanged | Fixed by rules | Statement preserved | No sorry / axioms OK | Still failing | Timeout | Infrastructure |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| v4.33.1 → v4.34.0 | six-file smoke | 6 | 6 | 3 | 1 | Not graded | Not graded | 2 | 0 | 0 |
| v4.34.0 → v4.34.1 | six-file smoke | 6 | 4 | 4 | 0 | Not graded | Not graded | 0 | 0 | 0 |
| v4.34.1 → v4.35.0 | six-file smoke | 6 | 4 | 4 | 0 | Not graded | Not graded | 0 | 0 | 0 |

## Formalpedia statement checks

These are theorem stubs from the [pinned public development tiers](https://github.com/marwahaha/universal-lean-adapter/pull/5). The original manifest sizes count files, not statements; the Small (`1k-dev`), Medium (`10k-dev`), and Large (`100k-dev`) public lists contain 99, 944, and 9,155 theorem stubs before source exclusions. No hidden test or full-database checks were run.

| Tier | Statements before → after exclusions | Import closure modules before → after exclusions | Max import depth after exclusions (leaf = 0) |
| --- | ---: | ---: | ---: |
| Small | 99 → 98 | 14,963 → 14,039 | 161 |
| Medium | 944 → 943 | 45,569 → 44,663 | 180 |
| Large | 9,155 → 9,141 | 107,687 → 105,927 | 207 |

These are workload counts from the pinned v4.33.1 export after filtering out theorem stubs that depend on either of the two temporarily excluded stale `open private` roots. The closure includes the retained theorem stubs and all their transitive corpus imports; these counts are not compile passes.

No public tier has a completed pass count on any of the four releases.
In the original Small run, the dependency closure of the 99 theorem stubs was
14,963 modules, including the stubs themselves. The first v4.33.1
checkpoint completed 67 dependency modules in 597 seconds (0.112 modules/s
at one worker). This is build throughput, not theorem pass throughput.
The Medium check was queued behind Small.

At that early rate, four serial builds of the Small dependency closure
would take roughly 148 hours. As a scale estimate, even ignoring additional
dependencies and assuming that rate held for the requested stubs alone,
Large would take about 91 hours and all 1,090,955 theorem stubs about
10,800 hours. These are not measured tier runtimes; module complexity and
dependency sharing can change them substantially. The Large run has not
started; it requires an estimate of eight hours or less from Medium.
