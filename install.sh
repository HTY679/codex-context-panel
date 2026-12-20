#!/bin/bash
# Install the exact release paired with this script, using only macOS tools.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin

main() {
    if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ] || [ "$(id -u)" = 0 ]; then
        printf '%s\n' '请在 Apple Silicon Mac 的原生终端中使用当前用户安装，不要加 sudo。' \
            'Run in Terminal on an Apple Silicon Mac without sudo.' >&2
        return 1
    fi
    local tag=v1.5.0
    local asset=Codex-Context-Panel-macOS-arm64.zip
    local expected=575c9424ea9f67cf1c2955ae1f8c38b1402af73754efab4d7c8453498d473ddc
    local url="https://github.com/HTY679/codex-context-panel/releases/download/$tag/$asset"
    work=$(mktemp -d -t context-panel-install)
    trap '/bin/rm -rf -- "$work"' EXIT
    printf '正在下载 / Downloading Codex Context Panel %s…\n' "$tag"
    /usr/bin/curl -q -fSLsS --proto '=https' --proto-redir '=https' --retry 2 \
        --connect-timeout 15 --max-time 180 -o "$work/$asset" "$url"
    if ! (cd "$work" && printf '%s  %s\n' "$expected" "$asset" | /usr/bin/shasum -a 256 -c -); then
        printf '%s\n' '安装包校验失败，已停止。' 'Download verification failed. Installation stopped.' >&2
        return 1
    fi
    /usr/bin/ditto -x -k "$work/$asset" "$work"
    "$work/Codex Context Panel.app/Contents/MacOS/InstallPanel" "$@"
}

main "$@"
