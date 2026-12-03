#!/bin/bash
# Split true-alpha1 into watch (public candidate) and analyzer (private) repos.
# Non-destructive: works on fresh clones under $OUT, never touches this repo
# and never pushes. Requires git-filter-repo.
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${OUT:-$SRC/../true-alpha1-split}"

mkdir -p "$OUT"

# clone_filtered <name> <filter-repo args...>
clone_filtered() {
  local name="$1"; shift
  rm -rf "${OUT:?}/$name"
  git clone -q --no-local "$SRC" "$OUT/$name"
  (
    cd "$OUT/$name"
    git filter-repo --force "$@"
    git remote remove origin 2>/dev/null || true
  )
}

echo "==> true-alpha1-watch (Monkey C app, docs, DFA research, store assets)"
clone_filtered true-alpha1-watch \
  --path source \
  --path-glob 'resources*' \
  --path manifest.xml \
  --path monkey.jungle --path debug.jungle --path test.jungle \
  --path scripts --path tests --path tests-mc \
  --path research --path store --path docs \
  --path CHANGELOG.md --path README.md --path .gitignore

echo "==> true-alpha1-analyzer (FastAPI + Astro analyzer, private)"
clone_filtered true-alpha1-analyzer --subdirectory-filter analyzer

echo "==> Done: $OUT"
