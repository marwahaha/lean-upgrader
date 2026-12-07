# universal-lean-adapter contest site

From the repository root, serve the site without a build step:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory site
```

Open <http://127.0.0.1:8000/>. Use HTTP, not a `file://` URL, so the browser can load the leaderboard data.

Deploy by serving this directory as a static web root. To update the leaderboard, edit `leaderboard.json`. In `methods`, set tier percentages and a cost summary by tier only for official pinned runs; use `null` for unpublished values. In `referenceRuns`, give each run a scope, any known counts and percentage, and a public HTTPS source when available.
