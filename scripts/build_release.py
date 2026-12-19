"""Build the standalone arm64 installer from tracked, staged sources on macOS."""
import hashlib
from pathlib import Path, PurePosixPath
import plistlib
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build'
DIST = ROOT / 'dist'
VERSION = '1.1.0'
LABEL = 'local.codex.context-panel.autostart'
APP = 'Codex Context Panel.app'
HELPER = 'Codex 上下文助手.app'
BINARY = 'ContextPanelLauncher'
RELEASE = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-aarch64-apple-darwin-'
DEPS = {
    'python.tar.gz': (RELEASE + 'install_only_stripped.tar.gz',
        'd48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8'),
    'notices.tar.zst': (RELEASE + 'pgo%2Blto-full.tar.zst',
        '6ad47cac88184b0b23167ac7554c3a11f73f455c0df8420f4c32ec18a992759a'),
    'tiktoken.whl': ('https://files.pythonhosted.org/packages/1f/05/dcf94486d5c5c8d34496abe271ac76c5b785507c8eae71b3708f1ad9b45a/tiktoken-0.12.0-cp313-cp313-macosx_11_0_arm64.whl',
        'a01b12f69052fbe4b080a2cfb867c4de12c704b56178edf1d1d7b273561db160'),
}
MODULES = ('summary.py', 'session_data.py', 'autostart.py', 'composition.py',
           'detail_counts.py', 'attribution.py', 'git_branches.py')
NATIVE = ('Anchor.swift', 'SummaryView.swift', 'Checks.swift', 'main.swift')
INPUTS = [*MODULES, 'context-panel/SKILL.md', 'context-panel/agents/openai.yaml',
          'scripts/packaged_install.py', 'scripts/panelctl', 'scripts/icon.swift',
          'vendor/o200k_base.json', 'vendor/o200k_base.tiktoken',
          *('native/'+n for n in (*NATIVE, 'AutoStart.swift', 'Installer.swift'))]


def fetch(name):
    url, digest = DEPS[name]
    path = BUILD / 'deps' / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            tmp = Path(temp) / 'download'
            subprocess.run(['/usr/bin/curl', '-q', '-fsSL', '--proto', '=https', '--proto-redir',
                            '=https', '--max-time', '300', '--retry', '2', '-o', tmp, url], check=True)
            tmp.rename(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise SystemExit('Unexpected SHA-256 for ' + name)
    return path


def write(path, content, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    path.chmod(0o755 if executable else 0o644)


def runtime(scripts):
    # Static CPython executable, selected stdlib and extension modules. No pip, Tk, SDK or headers.
    base = scripts/'runtime'
    omit = {'site-packages', 'idlelib', 'tkinter', 'turtledemo', 'ensurepip', 'venv',
            'test', 'tests', '__pycache__', '_pyrepl', 'lib2to3'}
    with tarfile.open(fetch('python.tar.gz'), 'r:gz') as archive:
        for entry in archive:
            p = PurePosixPath(entry.name)
            if not entry.isfile() or p.is_absolute() or '..' in p.parts or omit.intersection(p.parts):
                continue
            binary = p.as_posix() == 'python/bin/python3.13'
            if not binary:
                if p.parts[:3] != ('python','lib','python3.13') or p.name.startswith('_tkinter'):
                    continue
                if p.suffix not in ('.py', '.so') and p.name != 'LICENSE.txt':
                    continue
            write(base.joinpath(*p.parts[1:]), archive.extractfile(entry).read(), binary or p.suffix == '.so')
    # The matching full distribution supplies notices that install_only omits.
    subprocess.run(['/usr/bin/tar', '-xf', fetch('notices.tar.zst'), '-C', base,
                    '--strip-components', '1', 'python/licenses'], check=True)
    (base/'licenses/DISTRIBUTION.txt').write_text(
        'CPython 3.13.18, python-build-standalone 20261215, arm64 macOS.\n'
        'Redistributed as a subset with the interpreter, library modules and license files.\n'
        + DEPS['python.tar.gz'][0] + '\n' + DEPS['tiktoken.whl'][0] + '\n')
    with zipfile.ZipFile(fetch('tiktoken.whl')) as wheel:
        for item in wheel.namelist():
            p = PurePosixPath(item)
            if p.is_absolute() or '..' in p.parts or item.endswith('/') or p.name == 'RECORD':
                continue
            write(scripts/'vendor'/p, wheel.read(item), p.suffix == '.so')


def sign(target, label):
    subprocess.run(['/usr/bin/codesign', '-f', '-s', '-', '--timestamp=none', '--identifier', label, target],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', target], check=True)


def bundle(app, exe, identifier, **extra):
    info = dict(CFBundleExecutable=exe, CFBundleName=app.stem,
                CFBundleIdentifier=identifier, CFBundlePackageType='APPL', CFBundleVersion='110',
                CFBundleShortVersionString=VERSION, LSMinimumSystemVersion='13.0', **extra)
    write(app/'Contents/Info.plist', plistlib.dumps(info))
    binary = app/'Contents/MacOS'/exe
    binary.parent.mkdir(parents=True)
    return binary


def assemble(src, app):
    res = app/'Contents/Resources'
    payload = res/'payload'
    scripts = payload/'scripts'
    shutil.copytree(src/'context-panel', payload)
    shutil.copytree(src/'vendor', scripts/'vendor')
    for name in MODULES:
        shutil.copyfile(src/name, scripts/name)
    shutil.copy(src/'scripts/panelctl', scripts/'panelctl')
    shutil.copyfile(src/'scripts/packaged_install.py', res/'packaged_install.py')
    runtime(scripts)
    helper = app/'Contents/Helpers'/HELPER
    observer = bundle(helper, BINARY, LABEL, LSUIElement=True,
                      NSAccessibilityUsageDescription='在 Codex 的摘要区域定位并显示本地上下文用量。')
    ui = bundle(app, 'InstallPanel', 'local.codex.context-panel.installer',
                CFBundleDisplayName='安装 Codex 上下文面板', CFBundleIconFile='Panel.icns')
    swift = ['/usr/bin/swiftc', '-O', '-target', 'arm64-apple-macosx13.0']
    for target, files in [(observer, ['-D', 'PACKAGED', 'native/AutoStart.swift']),
                          (scripts/'ContextSummary', ['native/'+n for n in NATIVE]),
                          (ui, ['native/Installer.swift'])]:
        subprocess.run([*swift, *files, '-o', target], cwd=src, check=True)
    icon = src/'Panel.iconset'
    subprocess.run(['/usr/bin/swift', 'scripts/icon.swift', icon], check=True, cwd=src)
    subprocess.run(['/usr/bin/iconutil', '-c', 'icns', icon, '-o', res/'Panel.icns'], check=True)
    sign(helper, LABEL)
    sign(scripts/'ContextSummary', 'local.codex.context-panel.summary')
    for binary in [scripts/'runtime/bin/python3.13', *scripts.rglob('*.so')]:
        subprocess.run(['/usr/bin/codesign', '--verify', '--strict', binary], check=True)
    sign(app, 'local.codex.context-panel.installer')
    subprocess.run([ui, '--check'], check=True, env={'HOME':str(src), 'PATH':'/usr/bin:/bin'})


def build():
    BUILD.mkdir(exist_ok=True)
    DIST.mkdir(exist_ok=True)
    path = DIST/'Codex-Context-Panel-macOS-arm64.zip'
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        root = Path(temp)
        src = root/'src'
        subprocess.run(['git', 'checkout-index', '--prefix='+str(src)+'/', '--', *INPUTS],
                       check=True, cwd=ROOT)
        app = root/APP
        assemble(src, app)
        with zipfile.ZipFile(path, 'w') as archive:
            for f in sorted(app.rglob('*')):
                if f.is_symlink():
                    raise ValueError('Unexpected link: ' + f.name)
                if not f.is_file():
                    continue
                item = zipfile.ZipInfo(f.relative_to(root).as_posix())
                item.create_system = 3
                mode = 0o755 if f.stat().st_mode & 0o111 else 0o644
                item.external_attr = (stat.S_IFREG | mode) << 16
                archive.writestr(item, f.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    checksum = hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + path.name + '\n'
    path.with_suffix('.zip.sha256').write_text(checksum)
    print(checksum, end='')


if __name__ == '__main__':
    build()
