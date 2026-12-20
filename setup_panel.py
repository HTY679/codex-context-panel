"""One-step installation for the current macOS desktop account."""
import argparse
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import autostart
from composition import local_counter

PYTHON = '/usr/bin/python3'
SCRIPTS = Path.home() / '.codex/skills/context-panel/scripts'


def preflight():
    if sys.platform != 'darwin' or platform.machine() != 'arm64' or int(platform.mac_ver()[0].split('.')[0]) < 13:
        raise SystemExit('需要 macOS 13 或更高版本的 Apple Silicon Mac。')
    if os.geteuid() == 0:
        raise SystemExit('请用当前登录用户运行此安装器。')
    if sys.version_info[:2] != (3, 9):
        raise SystemExit('此版本的离线分词器需要 /usr/bin/python3 为 3.9。当前环境不兼容，已停止安装。')
    if not all((ROOT / name).is_file() for name in (
            'install.py', 'summary.py', 'autostart.py', 'attribution.py', 'detail_counts.py',
            'session_data.py', 'git_branches.py', 'native/Anchor.swift', 'native/AutoStart.swift',
            'native/Checks.swift', 'native/main.swift', 'native/SummaryView.swift', 'VERSION',
            'native/PanelUpdate.swift', 'native/ReleaseKey.swift', 'native/UpdateState.swift',
            'context-panel/SKILL.md', 'context-panel/agents/openai.yaml')):
        raise SystemExit('安装包不完整。请先完整解压，保留 Install.command 和 Resources 的相对位置。')
    skill = SCRIPTS.parent
    if (skill.is_symlink() or SCRIPTS.is_symlink() or
            (skill.exists() and not (skill / '.installed-context-panel').is_file())):
        raise SystemExit('检测到同名技能或链接，已保留原目录。')
    autostart.check_existing()
    count = local_counter()
    if not count or count('hello world') != 2:
        raise SystemExit('离线分词器自检失败。请重新下载完整的 Apple Silicon 安装包。')


def python(script, *args):
    subprocess.run([PYTHON, '-I', '-B', str(script), *args], cwd=ROOT, check=True)


def activate():
    state = autostart.state()
    if state.get('loaded') and state.get('trusted'):
        if state.get('client'):
            # Keep the authorized app bundle and replace only the running panel.
            python(SCRIPTS / 'summary.py', 'restart', '--via-agent')
    else:
        # Run the copy in the archive: the installed skill does not include Swift source.
        python(ROOT / 'autostart.py', 'authorize')
    state = autostart.state()
    if not state.get('loaded') or state.get('state') == 'launch-failed':
        raise SystemExit('面板已安装，但启动助手未就绪。请在当前登录用户的桌面中重新运行安装器。')
    if not state.get('client'):
        print('打开 Codex 后，助手会自动启动。')
    if not state.get('trusted'):
        print('首次使用请在「系统设置 → 隐私与安全性 → 辅助功能」允许「Codex 上下文助手」。')
        print('助手位于 ~/Applications/Codex 上下文助手.app')
    print('在 Codex 中打开本地对话，固定右侧的「摘要」，点击「上下文」查看明细。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='只检查兼容性，不安装或注册启动项')
    args = parser.parse_args()
    os.umask(0o077)
    os.environ.pop('CODEX_HOME', None)
    print('1/3  检查系统、安装目录和离线分词器…', flush=True)
    preflight()
    if args.check:
        print('检查通过。未安装面板，未更改启动项。')
        return
    print('2/3  为当前用户编译并安装面板…', flush=True)
    python(ROOT / 'install.py')
    print('3/3  配置随 Codex 启动的助手…', flush=True)
    activate()
    print('安装完成。可以关闭终端窗口。')


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as exc:
        if exc.stderr:
            print(exc.stderr, file=sys.stderr)
        sys.exit('安装步骤失败，请检查上方提示。')
    except (OSError, ValueError) as exc:
        sys.exit(f'安装未完成。{exc}')
