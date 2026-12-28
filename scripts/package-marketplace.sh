#!/bin/bash
# Package a committed snapshot. The GitHub checkout keeps its own referral source.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/aniwaffle"
git archive HEAD | tar -x -C "$tmp/aniwaffle"
(
  cd "$tmp/aniwaffle"
  sed -i 's/utm_source=github&utm_medium=referral&utm_campaign=integration-dify-/utm_source=dify\&utm_medium=referral\&utm_campaign=integration-dify-/g' README.md readme/README_ja_JP.md
)
version=$(awk '/^version: / {print $2}' "$tmp/aniwaffle/manifest.yaml")
dify plugin package "$tmp/aniwaffle" -o "${1:-aniwaffle-$version.difypkg}"
