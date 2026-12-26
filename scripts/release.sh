#!/bin/sh
# Run from a clean checkout. Use a fresh output directory under dist.
set -eu
out=${1:-dist/v1.0.0}
test -z "$(git status --porcelain)" || { echo "Commit changes before building" >&2; exit 1; }
test ! -e "$out" || { echo "Choose a new output directory" >&2; exit 1; }
mkdir -p "$out"
git rev-parse HEAD > "$out/COMMIT"
uv build --no-sources --out-dir "$out"
uv export --locked --no-dev --no-emit-project --no-header -o "$out/runfettle-runtime.txt" >/dev/null
uv export --locked --no-dev --format cyclonedx1.5 -o "$out/runfettle.cdx.json" >/dev/null
