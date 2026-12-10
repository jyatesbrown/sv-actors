#!/usr/bin/env bash
# Vendor the pinned core, push the Actor to Apify (stays private), then remove the vendored copy.
set -euo pipefail
cd "$(dirname "$0")/.."
./scripts/vendor_core.sh
trap 'rm -rf _core' EXIT
apify push "$@"
