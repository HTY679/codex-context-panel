#!/bin/bash
# Publish the two tested packages and their signed manifest together.
set -euo pipefail
cd "$(dirname "$0")/.."
notes=${1:?Pass the release notes file}
test -s "$notes"
tag="v$(cat VERSION)"
target=$(git rev-parse HEAD)
mac=dist/Codex-Context-Panel-macOS-arm64.zip
win=dist/Codex-Context-Panel-Windows-x64.exe
/usr/bin/python3 -I -B scripts/sign_updates.py
gh release create "$tag" "$mac" "$mac.sha256" "$win" "$win.sha256" dist/updates-v1.txt \
  --repo HTY679/codex-context-panel --target "$target" --latest \
  --title "Codex Context Panel $tag${2:+ · $2}" --notes-file "$notes"
