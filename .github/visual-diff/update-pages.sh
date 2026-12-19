#!/usr/bin/env bash
# Run a publish.py command against a fresh gh-pages checkout, retrying pushes.
# Usage: update-pages.sh <publish.py path> [args...]
# Env: ALLOW_ORPHAN=0 to skip creation when the branch is missing,
#      PAGES_COMMIT_MESSAGE to set the commit message.
set -euo pipefail

script="$1"
shift

pages_dir="$RUNNER_TEMP/pages"
if [ -n "${PAGES_REMOTE_URL:-}" ]; then
  remote_url="$PAGES_REMOTE_URL"
else
  remote_url="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
fi
allow_orphan="${ALLOW_ORPHAN:-1}"

for attempt in 1 2 3 4 5; do
  rm -rf "$pages_dir"
  mkdir -p "$pages_dir"
  git -C "$pages_dir" init -q
  git -C "$pages_dir" remote add origin "$remote_url"
  if git -C "$pages_dir" fetch -q --depth 1 origin gh-pages 2>/dev/null; then
    git -C "$pages_dir" checkout -q -B gh-pages FETCH_HEAD
  elif [ "$allow_orphan" = "1" ]; then
    git -C "$pages_dir" checkout -q --orphan gh-pages
  else
    echo "gh-pages branch does not exist yet"
    exit 0
  fi

  python "$script" "$@" --pages "$pages_dir"
  git -C "$pages_dir" add -A
  if git -C "$pages_dir" diff --cached --quiet; then
    echo "No gh-pages changes"
    exit 0
  fi
  git -C "$pages_dir" commit -q -m "${PAGES_COMMIT_MESSAGE:-visual diff: update dashboard}"
  if git -C "$pages_dir" push -q origin gh-pages; then
    echo "Pushed gh-pages update"
    exit 0
  fi
  echo "Push attempt ${attempt} failed; retrying"
  sleep $((attempt * 2))
done

echo "Failed to update gh-pages" >&2
exit 1
