# universal-lean-adapter contest site

From the repository root, serve the site without a build step:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory site
```

Open <http://127.0.0.1:8000/>. Use HTTP, not a `file://` URL, so the browser can load the leaderboard data.

Deploy by serving this directory as a static web root.

The optional top-level `progress` snapshot shows the active benchmark tier,
version and stage under the table. Its `done` and `total` are processed module
counts including dependencies, not contest scores. `updated_at` is the UTC
snapshot time. `progressSource` may point to a public leaderboard JSON feed
whose `progress` entry updates independently of the site deployment.

Small, Medium, and Large keep the 1k, 10k, and 100k manifest IDs.
For a public dev manifest, `sample` counts theorem statements, definitions and
proofs, and `statementModules` counts the original theorem import closure.
These are workloads, not scores. The progress feed may carry `compile_counts`
keyed by tier ID, Lean version, and file kind, with `passed` and `total` for
completed checks. The site shows these separately from hidden-test scores.

In `leaderboard.json`, list forward upgrades between contest versions, default pair first. Give each an `id` of `<from>-<to>` (used by `?upgrade=<id>`), both version tags, the pair's contest rules, and its `model` (name, public URL, and status, or `null`). Run [make_tiers.py](../scripts/make_tiers.py) for the pair's pinned source corpus and environment as described in [benchmark manifests](../docs/BENCHMARK.md); set `tiers.summary` and each tier's file count and public dev manifest link. Use `null` for unpublished or private values. Put any unranked shard results in `notes.corpusRuns` (use an empty list if none).

Each entry's `rulesets` lists the rows to compare. Give each row a distinct name and description, pin its [migration pack and fixers](../docs/ADDING_A_VERSION.md) by commit in `version` (use `null` for do nothing or an unpinned pack), and set `uses_model` and `budget` (`one-pass`, `fixed-budget`, or `null`). Add a new row to compare a new revision without replacing the old one. In `results`, record tier percentages, compute (GPU-hours), a public HTTPS report link, and LLM cost (`tokens` and `usd`) only for official pinned runs. Use `null` for unpublished values.
