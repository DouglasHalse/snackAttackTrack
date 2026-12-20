# Visual diff dashboard

Static site published to GitHub Pages. Built with plain HTML/CSS/JS, no build step.

```
site/
  index.html        page shell
  style.css         light/dark styles
  app.js            hash-routed dashboard (index, PR view, screen comparison)
compare.py          diffs two capture directories and builds pr/<number>/
publish.py          edits a gh-pages checkout (publish-pr, remove-pr, prune, publish-site)
update-pages.sh     fetch/commit/push helper with push retries
```

## Workflow

`.github/workflows/visual-diff.yml` runs on `pull_request` (opened, synchronize,
reopened, closed), on pushes to `main`, and daily.

- **capture**: checks out the PR base and head commits, renders every view with
  `GuiApp/tests/test_visual_diff_capture.py` (set `VISUAL_DIFF_OUT` to a directory;
  the test is skipped in regular suite runs), then runs `compare.py`.
  A view is either one of the 21 screens or one of 31 popups (named `Popup: …`,
  `group: "popup"` in `capture.json`) shown over a plain backdrop so popup
  changes stay separate from screen changes. Popups with live data or animation
  (date/time, Wi-Fi scan, system info, credits counter, progress spinner) are
  excluded. The Wi-Fi password popup is also captured at 480×800 portrait
  because its title only wraps at narrower widths.
- **publish**: pushes the result to the `gh-pages` branch under `pr/<number>/`,
  updates `prs.json`, and writes a sticky comment on the pull request linking to
  `https://<owner>.github.io/<repo>/#/pr/<number>`. When no visual changes are
  detected no comment is posted, and a sticky comment from an earlier push is
  deleted; the dashboard entry is still published.
- **cleanup**: on PR close, merged entries move to `archive/<number>/` and are marked
  `state: "merged"` with `mergedAt`; PRs closed without merging are removed.
- **site**: on pushes to `main`, copies `site/` to the root of `gh-pages`.
- **prune**: daily (and manual dispatch) removal of open entries with no open PR;
  archived entries are never pruned.

GitHub Pages must serve branch `gh-pages` from `/`. Pull requests from forks get a
read-only `GITHUB_TOKEN` and cannot publish; the capture job still runs and uploads
the visual-diff artifact, while the publish job is skipped.

## Local runs

```
VISUAL_DIFF_OUT=C:/tmp/shots python -m pytest GuiApp/tests/test_visual_diff_capture.py --schema-version=v3 -q
python .github/visual-diff/compare.py --base base-shots --head head-shots --out pr-output \
  --number 412 --title "..." --branch "..." --base-sha abc --head-sha def \
  --pr-url https://github.com/DouglasHalse/snackAttackTrack/pull/412 \
  --summary-out summary.json
bash .github/visual-diff/update-pages.sh .github/visual-diff/publish.py publish-pr \
  --site .github/visual-diff/site --pr-dir pr-output --summary summary.json --pr-number 412
```

## Data contract

All paths are relative to the site root. `site/` files are copied to the root of the
`gh-pages` branch together with the generated data.

`prs.json` — index of open pull requests:

```json
{
  "generated": "2026-12-19T12:00:00Z",
  "prs": [
    {
      "number": 412,
      "title": "fix(copy): Align UI labels, page titles and validation messages",
      "branch": "fix/ui-copy-consistency",
      "baseSha": "0a50520…",
      "headSha": "9e91054…",
      "updated": "2026-12-19T12:00:00Z",
      "state": "open",
      "changed": 16,
      "added": 0,
      "removed": 0,
      "total": 20
    }
  ]
}
```

- `state` is `open` or `merged`; merged entries also carry `mergedAt`.
- Open entries live under `pr/<number>/`, merged entries under `archive/<number>/`.
- Entries are only removed for PRs closed without merging; merged entries are kept.

`pr/<number>/data.json` — screen manifest:

```json
{
  "number": 412,
  "title": "…",
  "branch": "…",
  "baseSha": "…",
  "headSha": "…",
  "generated": "…",
  "prUrl": "https://github.com/DouglasHalse/snackAttackTrack/pull/412",
  "screens": [
    {
      "id": "main-user-page",
      "name": "Main user screen",
      "status": "changed",
      "width": 800,
      "height": 480,
      "changedPixels": 2561,
      "changedPct": 0.667,
      "bbox": [45, 18, 278, 378],
      "before": "main-user-page/before.png",
      "after": "main-user-page/after.png",
      "diff": "main-user-page/diff.png"
    }
  ]
}
```

- `status` is `changed`, `unchanged`, `added` or `removed`.
- `before` is null for added and unchanged screens; `after` is null for removed screens;
  `diff` exists only for changed screens.
- Image paths are relative to `pr/<number>/`.
- `bbox` is `[x, y, width, height]` in image pixels, null when there is no change.

## Routes

- `#/` — open pull requests
- `#/pr/<number>` — pull request (first screen)
- `#/pr/<number>/<screen id>` — one screen
