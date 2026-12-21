#!/bin/sh
# Supply a local copy of Google Chrome for Testing. Only new test processes
# with disposable profiles are used. The terminal needs Accessibility access.
set -eu
browser=${1:?Pass the absolute path to Google Chrome for Testing.app}
cd "$(dirname "$0")/../.."
build=$(mktemp -d "${TMPDIR:-/tmp}/panel-startup.XXXXXX")
trap 'rm -f "$build/test"; rmdir "$build"' EXIT
/usr/bin/swiftc native/Anchor.swift tests/cold_start/main.swift -o "$build/test"
"$build/test" "$browser" "$PWD/tests/cold_start/summary.html"
