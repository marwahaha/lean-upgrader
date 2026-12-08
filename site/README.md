# universal-lean-adapter contest site

From the repository root, serve the site without a build step:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory site
```

Open <http://127.0.0.1:8000/>. Use HTTP, not a `file://` URL, so the browser can load the leaderboard data.

Deploy by serving this directory as a static web root.

The optional top-level `progress` snapshot shows the active benchmark tier,
version and stage in the footer. Its `done` and `total` are processed module
counts including dependencies, not contest scores. `updated_at` is the UTC
snapshot time. `progressSource` may point to a public leaderboard JSON feed
whose `progress` entry updates independently of the site deployment.

Small, Medium, Large, and Full use `?tier=1k`, `?tier=10k`, `?tier=100k`, and
`?tier=full`, respectively.
For a public dev manifest, `sample` counts theorem statements, definitions and
proofs, and `statementModules` counts the original theorem import closure.
Full uses `corpusCounts` from the pinned corpus tree, not its private practice
list. These are workloads, not scores.

Record pair-specific Do nothing practice results in `results.practice`, keyed
by practice tier ID (e.g. `1k-dev`) and file kind, with `passed` and `total`.
The site uses these before falling back to the live feed's `compile_counts`
for that tier and target version. The fallback applies only to upgrades from
`v4.33.1`, the source of those files. Neither practice source replaces a
published official score.

The published Small baseline for `v4.33.1 → v4.34.0` matches the
[public feed snapshot](https://github.com/marwahaha/universal-lean-adapter/blob/a99485eb4e1053a30adbac7d085464a0dd7f0a50/site/leaderboard.json).
Pair baselines compile the same Formalpedia export (`5bc3e9d`) on the target
and count only files that compiled on the source. They do not use separate
migrated source trees. The later adjacent pairs are pending; the snapshot's
target totals alone do not establish which files compiled on the source.

In `leaderboard.json`, list forward upgrades between contest versions, default pair first. Give each an `id` of `<from>-<to>` (used by `?upgrade=<id>`), both version tags, the pair's contest rules, and its `model` (name, public URL, and status, or `null`). Run [make_tiers.py](../scripts/make_tiers.py) for the pair's pinned source corpus and environment as described in [benchmark manifests](../docs/BENCHMARK.md); set `tiers.summary` and each tier's file count and public dev manifest link. Use `null` for unpublished or private values. Put any unranked shard results in `notes.corpusRuns` (use an empty list if none).

Each entry's `rulesets` lists the rows to compare. Give each row a distinct name and description, pin its [migration pack and fixers](../docs/ADDING_A_VERSION.md) by commit in `version` (use `null` for do nothing or an unpinned pack), and set `uses_model` and `budget` (`one-pass`, `fixed-budget`, or `null`). Add a new row to compare a new revision without replacing the old one. In `results.scores`, record separate `definitions`, `statements`, and `proofs` percentages for each tier. Record scores, compute (GPU-hours), a public HTTPS report link, and LLM cost (`tokens` and `usd`) only for official pinned runs. Use `null` for unpublished values.
