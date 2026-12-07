# universal-lean-adapter contest site

From the repository root, serve the site without a build step:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory site
```

Open <http://127.0.0.1:8000/>. Use HTTP, not a `file://` URL, so the browser can load the leaderboard data.

Deploy by serving this directory as a static web root.

In `leaderboard.json`, add an entry to `upgrades` for each supported [version pair](../docs/ADDING_A_VERSION.md). Give it an `id` of `<from>-<to>` (used by `?upgrade=<id>`), both version tags, the pair's contest rules, and its `model` (name, public URL, and status, or `null`). Run [make_tiers.py](../scripts/make_tiers.py) for the pair's pinned source corpus and environment as described in [benchmark manifests](../docs/BENCHMARK.md); set `tiers.summary` and each tier's file count and public dev manifest link (or `null` if private). Put any unranked shard results in `notes.corpusRuns` (use an empty list if none).

Each entry's `rulesets` lists the rows to compare. Give each row a distinct name and description, pin its migration pack and fixers by commit in `version` (use `null` for do nothing), and set `uses_model` and `budget` (`one-pass`, `fixed-budget`, or `null`). Add a new row to compare a new revision without replacing the old one. In `results`, record tier percentages, compute (GPU-hours), a public HTTPS report link, and LLM cost (`tokens` and `usd`) only for official pinned runs. Use `null` for unpublished values.
