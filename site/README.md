# universal-lean-adapter contest site

From the repository root, serve the site without a build step:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory site
```

Open <http://127.0.0.1:8000/>. Use HTTP, not a `file://` URL, so the browser can load the leaderboard data.

Deploy by serving this directory as a static web root. To update the leaderboard, edit `leaderboard.json`. Use `null` for unavailable scores. Record the scope and source of any reference run; put scores in the hidden-test column only when they come from the official contest evaluation, not from a different sample or a corpus migration run.
