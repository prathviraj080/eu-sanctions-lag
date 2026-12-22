#!/bin/bash
# Rebuild the page and the dataset without anyone present, and push them if every check passes.
# For a scheduler, in a clone kept for this alone: it throws away uncommitted changes. Allow it there with
#   git config sanctions-lag.rebuild true
# It saves the Commission's list on every run, and rebuilds once a day or when the list is new.

main() {
  set -euo pipefail
  cd "$(dirname "$0")/.."
  if [ "$(git config sanctions-lag.rebuild || true)" != true ]; then
    echo "refused: this clone isn't set up for unattended rebuilds"; exit 2
  fi
  trap 'tell $?' EXIT
  echo "--- $(date -u +%FT%TZ)"
  git restore --staged --worktree .
  git clean -fdq
  git pull -q --rebase || { echo "GitHub can't be reached; next time"; exit 0; }
  uv sync --frozen -q

  local list today; today=$(date -u +%F)
  list=$(uv run python -m sanctions_lag.rebuild archive) || { keep_manifest; exit 1; }
  keep_manifest
  if [ "$(cat .git/last-rebuild 2>/dev/null)" = "$today $list" ]; then echo "up to date"; exit 0; fi

  make -s acts annexes db arrivals quality page dataset state
  uv run python -m sanctions_lag.rebuild check
  git add -A data site CITATION.cff
  git commit -q -m "Rebuild the page and the dataset: $today"
  if ! git push -q; then
    git reset -q --hard HEAD~1
    echo "the daily job pushed meanwhile; next time"; exit 0
  fi
  echo "$today $list" > .git/last-rebuild
  echo "published"
}

# The archive's own record is committed at once, so that a failed rebuild doesn't forget a saved list.
keep_manifest() {
  git add data/manifest.jsonl
  git diff --cached --quiet || git commit -q -m "Archive: $(date -u +%F)"
}

# One message a day on a Mac when a run fails.
tell() {
  [ "$1" = 0 ] && { rm -f .git/rebuild-failed; return; }
  echo "failed ($1)"
  if [ "$(cat .git/rebuild-failed 2>/dev/null)" != "$(date +%F)" ] && command -v osascript >/dev/null; then
    osascript -e 'display notification "The rebuild stopped and published nothing. See the log." with title "EU sanctions lag"' || true
  fi
  date +%F > .git/rebuild-failed
}

main "$@"; exit
