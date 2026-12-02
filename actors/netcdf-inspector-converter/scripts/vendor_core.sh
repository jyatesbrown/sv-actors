#!/usr/bin/env bash
# Copy the pinned shared core into _core/ so `apify push` from this folder can build it.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
core="$here/../../core"
want="$(cut -d= -f3 "$here/core.lock")"
got="$(sed -n 's/^version *= *"\(.*\)"/\1/p' "$core/pyproject.toml" | head -1)"
[ "$want" = "$got" ] || { echo "core is $got but core.lock pins $want" >&2; exit 1; }
rm -rf "$here/_core" && mkdir -p "$here/_core"
cp -r "$core/pyproject.toml" "$core/sv_core" "$here/_core/"
find "$here/_core" -name __pycache__ -prune -exec rm -rf {} +
echo "vendored sv-core $got"
