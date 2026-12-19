#!/bin/bash
# Install the exact release paired with this script, using only macOS tools.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin

main() {
    if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ] || [ "$(id -u)" = 0 ]; then
        echo '请在 Apple Silicon Mac 的原生终端中使用当前用户安装，不要加 sudo。' >&2
        return 1
    fi
    local tag=v1.0.0
    local asset=Codex-Context-Panel-macOS-arm64.zip
    local expected=170d98011564abd0d4a3862b4accba2dd217baee25d1325cd66c7d118f56a132
    local url="https://github.com/HTY679/codex-context-panel/releases/download/$tag/$asset"
    work=$(mktemp -d -t context-panel-install)
    trap '/bin/rm -rf -- "$work"' EXIT
    printf '正在下载 Codex Context Panel %s…\n' "$tag"
    /usr/bin/curl -q -fSLsS --proto '=https' --proto-redir '=https' --retry 2 \
        --connect-timeout 15 --max-time 180 -o "$work/$asset" "$url"
    if ! (cd "$work" && printf '%s  %s\n' "$expected" "$asset" | /usr/bin/shasum -a 256 -c -); then
        echo '安装包校验失败，已停止。' >&2
        return 1
    fi
    /usr/bin/ditto -x -k "$work/$asset" "$work"
    /bin/bash "$work/Codex-Context-Panel/Install.command" "$@"
}

main "$@"
