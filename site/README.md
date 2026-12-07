# universal-lean-adapter contest site

From the repository root, serve the site without a build step:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory site
```

Open <http://127.0.0.1:8000/>. Use HTTP, not a `file://` URL, so the browser can load the leaderboard data.

Deploy by serving this directory as a static web root. To update the leaderboard, edit `leaderboard.json`. Use `null` for unavailable scores. Record each reference run’s scope and use a public HTTPS link or plain text for its source. Prefix the scope with `passed / total` counts when available. Set `hiddenTestPercent` only for official contest results, not reference runs.
