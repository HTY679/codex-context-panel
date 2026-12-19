#!/bin/sh
# Build locally and run both dispatch paths without showing the panel.
set -eu
cd "$(dirname "$0")/../.."
build=$(mktemp -d "${TMPDIR:-/tmp}/summary-scroll.XXXXXX")
trap 'if [ -f "$build/check" ]; then rm "$build/check"; fi; rmdir "$build"' EXIT
/usr/bin/swiftc native/Anchor.swift native/SummaryView.swift tests/scroll/main.swift -o "$build/check"
if [ "$#" -eq 0 ]; then set -- document window; fi
for path in "$@"; do "$build/check" "$path"; done
