"""Install the prebuilt Finder payload. Never compile or download on the target."""
import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile

RESOURCES = Path(__file__).resolve().parent
PAYLOAD = RESOURCES / 'payload'
SCRIPTS = PAYLOAD / 'scripts'
PYTHON = SCRIPTS / 'runtime/bin/python3.13'
os.environ.pop('CODEX_HOME', None)
sys.path.insert(0, str(SCRIPTS))
import autostart as agent
from autostart import install_text
import summary
from composition import local_counter

HELPER = RESOURCES.parent / 'Helpers' / agent.APP.name
SKILL = agent.HOME / '.codex/skills/context-panel'
MARKER = '.installed-context-panel'


def version_number(value):
    fields = value.split('.')
    if len(fields) != 3 or any(not re.fullmatch(r'0|[1-9][0-9]{0,4}', part) for part in fields):
        raise ValueError('Invalid release version.')
    return tuple(map(int, fields))


def read_version(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64:
        raise ValueError('Missing or invalid version file.')
    value = path.read_text(encoding='ascii').removesuffix('\n')
    version_number(value)
    return value


def check_destination():
    if SKILL.is_symlink() or (SKILL.exists() and not (SKILL / MARKER).is_file()):
        raise ValueError(install_text('检测到其他同名技能，原目录已保留。请先检查 ~/.codex/skills/context-panel。',
            'Another skill uses this name. Check ~/.codex/skills/context-panel before trying again.'))
    if any(f.is_symlink() for f in (SKILL/'scripts', SKILL/'agents', SKILL/MARKER, agent.CACHE)):
        raise ValueError(install_text('安装位置包含符号链接，已保留原目录。',
            'The install location contains a symbolic link. The original folder was left untouched.'))
    agent.check_existing()


def preflight():
    if os.geteuid() == 0 or sys.platform != 'darwin' or os.uname().machine != 'arm64':
        raise ValueError(install_text('请用当前登录用户在 Apple Silicon Mac 上打开安装应用。',
            'Open this installer from the signed-in account on an Apple Silicon Mac.'))
    if Path(sys.executable).resolve() != PYTHON.resolve() or sys.version_info[:2] != (3, 13):
        raise ValueError(install_text('请使用安装应用随附的运行环境。',
            'Use the runtime bundled with this installer.'))
    check_destination()
    if not all(path.is_file() for path in (
        PAYLOAD/'SKILL.md', PAYLOAD/'agents/openai.yaml', SCRIPTS/'panelctl',
        SCRIPTS/'ContextSummary', SCRIPTS/'PanelUpdate', SCRIPTS/'VERSION',
        HELPER/'Contents/MacOS'/agent.BIN.name,
    )):
        raise ValueError(install_text('安装文件不完整。请重新下载并完整解压。',
            'Some files are missing. Download the ZIP again and extract all files.'))
    bundle = plistlib.loads((RESOURCES.parent/'Info.plist').read_bytes())
    if bundle.get('CFBundleShortVersionString') != read_version(SCRIPTS/'VERSION'):
        raise ValueError(install_text('安装包版本不一致。', 'Installer version mismatch.'))
    info = plistlib.loads((HELPER/'Contents/Info.plist').read_bytes())
    if info.get('CFBundleIdentifier') != agent.LABEL:
        raise ValueError(install_text('启动助手信息不匹配。请重新下载安装包。',
            'The startup helper has the wrong identifier. Download the ZIP again.'))
    count = local_counter()
    if not count or count('hello world') != 2 or count('上下文组成') != 3:
        raise ValueError(install_text('离线分词器自检失败。请重新下载完整安装包。',
            'The offline tokenizer failed its self-test. Download the ZIP again.'))
    for executable in (SCRIPTS/'ContextSummary', SCRIPTS/'PanelUpdate', HELPER/'Contents/MacOS'/agent.BIN.name):
        subprocess.run([executable, '--test'], check=True, timeout=20, stdout=subprocess.DEVNULL)


def swap(source, target, backup, undo):
    """Put a staged item into place, retaining its predecessor until launch succeeds."""
    previous = backup if target.exists() or target.is_symlink() else None
    if previous:
        target.rename(previous)
    undo.append((target, previous))
    source.rename(target)


def stage_payload(tmp):
    staged = tmp/'skill'
    shutil.copytree(PAYLOAD, staged)
    (staged/MARKER).touch()
    # Probe the relocated interpreter before changing any running installation.
    reply = subprocess.check_output([staged/'scripts/runtime/bin/python3.13', '-I', '-B',
                                     staged/'scripts/summary.py', 'feed'], input=b'hide\n', timeout=15)
    if reply.strip() != b'{}':
        raise ValueError(install_text('会话读取器自检失败。', 'Session reader self-test failed.'))
    return staged


def replace_payload(staged, undo):
    if not SKILL.exists():
        swap(staged, SKILL, staged.parent/'old-skill', undo)
        return
    # Preserve unrelated notes, custom files and the ownership marker on upgrade.
    for folder in ('agents', 'scripts'):
        (SKILL/folder).mkdir(exist_ok=True)
    files = [staged/'SKILL.md', staged/'agents/openai.yaml', *(staged/'scripts').iterdir()]
    for i, item in enumerate(files):
        swap(item, SKILL/item.relative_to(staged), staged.parent/str(i), undo)


def restore(undo):
    for target, backup in reversed(undo):
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.exists():
            shutil.rmtree(target)
        if backup:
            backup.rename(target)


def require_updates_enabled():
    if os.path.lexists(agent.CACHE/'updates-disabled'):
        raise ValueError('Automatic updates have been disabled.')


def check_update(previous, incoming):
    require_updates_enabled()
    check_destination()
    if not (SKILL/MARKER).is_file() or any(path.stat().st_uid != os.geteuid() for path in
            (SKILL, SKILL/MARKER, SKILL/'scripts', agent.CACHE)):
        raise ValueError('No owned installation to update.')
    if (version_number(incoming) <= version_number(previous)
            or read_version(SKILL/'scripts/VERSION') != previous
            or read_version(SCRIPTS/'VERSION') != incoming):
        raise ValueError('Update version mismatch or superseded update.')


def start_panel():
    scripts = SKILL/'scripts'
    # A rollback can restore a source installation that used the system interpreter.
    runtime = scripts/'runtime/bin/python3.13' if (scripts/'runtime').exists() else '/usr/bin/python3'
    subprocess.run([runtime, '-I', '-B', scripts/'summary.py', 'auto'], timeout=15,
                   check=True, stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    if not summary.status().get('trusted'):
        raise ValueError('Could not confirm panel startup.')


def update(previous, incoming):
    """Apply a verified release without re-registering the helper or changing permissions."""
    with (agent.CACHE/'install.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_update(previous, incoming)
        with tempfile.TemporaryDirectory(dir=SKILL.parent, prefix='.panel-') as tmp, \
                (agent.CACHE/'summary-controller.lock').open('a') as controller:
            staged = stage_payload(Path(tmp))
            fcntl.flock(controller, fcntl.LOCK_EX | fcntl.LOCK_NB)
            check_update(previous, incoming)
            running = bool(summary.status())
            summary.stop()
            if summary.status():
                raise ValueError('The previous panel is still closing.')
            undo = []
            try:
                require_updates_enabled()
                replace_payload(staged, undo)
                require_updates_enabled()
                # summary.py auto takes the controller lock itself.
                fcntl.flock(controller, fcntl.LOCK_UN)
                if running:
                    start_panel()
            except BaseException:
                fcntl.flock(controller, fcntl.LOCK_EX)
                if undo:
                    summary.stop()
                    restore(undo)
                fcntl.flock(controller, fcntl.LOCK_UN)
                if running:
                    start_panel()
                raise


def install():
    agent.CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    SKILL.parent.mkdir(parents=True, exist_ok=True)
    agent.APP.parent.mkdir(parents=True, exist_ok=True)
    with (agent.CACHE/'install.lock').open('a') as lock, \
            tempfile.TemporaryDirectory(dir=SKILL.parent, prefix='.panel-') as tmp, \
            tempfile.TemporaryDirectory(dir=agent.APP.parent, prefix='.panel-') as apps:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        agent.check_existing()
        old_job = agent.JOB.read_bytes() if agent.JOB.exists() else None
        was_loaded = agent.registered()
        if was_loaded and not old_job:
            raise ValueError(install_text('存在其他同名启动项，原启动项已保留。',
                'Another login item uses this name. It was left untouched.'))
        staged = stage_payload(Path(tmp))
        application = Path(apps)/agent.APP.name
        shutil.copytree(HELPER, application)
        undo = []
        agent.unload()
        try:
            summary.stop()
            if summary.status():
                raise ValueError(install_text('旧面板仍在退出。请稍后重新运行安装器。',
                    'The previous panel is still closing. Wait a moment and run the installer again.'))
            replace_payload(staged, undo)
            # v1.0's observer hard-coded Apple's Python. Always migrate that binary.
            if not agent.BIN.is_file() or agent.BIN.read_bytes() != (application/'Contents/MacOS'/agent.BIN.name).read_bytes():
                swap(application, agent.APP, Path(apps)/'previous.app', undo)
            with contextlib.redirect_stdout(io.StringIO()):
                agent.main('authorize')
            state = agent.state()
            if not state.get('loaded') or state.get('state') == 'launch-failed':
                raise ValueError(install_text('启动助手未能加载。请在当前登录账户的桌面中重新运行安装器。',
                    'Could not load the startup helper. Reopen the installer from your Mac account.'))
            return {key: state.get(key) for key in ('loaded', 'trusted', 'client')}
        except BaseException:
            # An unavailable launchd must not prevent the old files being restored.
            with contextlib.suppress(subprocess.SubprocessError, OSError):
                agent.unload()
            restore(undo)
            if old_job:
                agent.JOB.write_bytes(old_job)
                if was_loaded and not agent.registered():
                    agent.run(agent.CTL, 'bootstrap', agent.DOMAIN, agent.JOB)
            else:
                agent.JOB.unlink(missing_ok=True)
            raise


if __name__ == '__main__':
    os.umask(0o077)
    try:
        preflight()
        if sys.argv[1:] == ['--check']:
            print(install_text('内置 Python、离线分词、面板和启动助手自检通过。未更改安装或启动项。',
                'Bundled Python, tokenizer, panel and helper checks passed. No installation or login items changed.'))
        elif len(sys.argv) == 4 and sys.argv[1] == '--update':
            update(sys.argv[2], sys.argv[3])
        elif not sys.argv[1:]:
            print(json.dumps(install()))
        else:
            sys.exit(install_text('仅支持 --check 参数。',
                'The only supported option is --check.'))
    except BlockingIOError:
        sys.exit(install_text('另一个安装程序正在运行，请等待安装结束。',
            'Another installation is in progress. Wait for it to finish.'))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(install_text('未能完成安装。', 'Installation failed. ') + str(exc))
