#!/bin/bash
# Finder and Terminal share this entry point. Run as the signed-in desktop user.
set -eu
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
unset CODEX_HOME PYTHONHOME PYTHONPATH
cd "$(dirname "$0")"
if [ -f Resources/setup_panel.py ]; then cd Resources; fi

printf '\n  Codex Context Panel  ·  macOS\n\n'
if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ]; then
    echo '此版本适用于 Apple Silicon Mac。请在原生 arm64 终端中运行。' >&2
    exit 1
fi
if [ "$(id -u)" = 0 ]; then
    echo '请使用当前 Mac 登录用户运行，不要加 sudo。' >&2
    exit 1
fi
if ! /usr/bin/xcode-select -p >/dev/null 2>&1 || ! /usr/bin/xcrun --find swiftc >/dev/null 2>&1; then
    echo '缺少 Xcode Command Line Tools。请先运行 xcode-select --install，安装完成后再双击 Install.command。' >&2
    if [ "$#" -eq 0 ]; then /usr/bin/xcode-select --install || true; fi
    exit 1
fi
if [ ! -f setup_panel.py ]; then
    echo '请先完整解压安装包，保留 Install.command 旁的 Resources 文件夹。' >&2
    exit 1
fi
exec /usr/bin/python3 -I -B setup_panel.py "$@"
