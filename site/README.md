# universal-lean-adapter contest site

From the repository root, serve the site without a build step:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory site
```

Open <http://127.0.0.1:8000/>. Use HTTP, not a `file://` URL, so the browser can load the leaderboard data.

Deploy by serving this directory as a static web root. In `leaderboard.json`, add tier percentages, compute (GPU-hours), a public HTTPS report link, and LLM cost (`tokens` and `usd`) only for official pinned runs. Use `null` for unpublished values. `corpusRuns` contains unranked shard results. See [benchmark manifests](../docs/BENCHMARK.md) for the pinned corpus and splits.
