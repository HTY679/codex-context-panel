"""Build the standalone arm64 installer from tracked, staged sources on macOS."""
import hashlib
from pathlib import Path, PurePosixPath
import plistlib
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build'
DIST = ROOT / 'dist'
VERSION = (ROOT / 'VERSION').read_text().strip()
LABEL = 'local.codex.context-panel.autostart'
APP = 'Codex Context Panel.app'
HELPER = 'Codex 上下文助手.app'
BINARY = 'ContextPanelLauncher'
SOURCE = 'Python-3.13.18.tar.xz'
DEPS = {
    SOURCE: ('https://www.python.org/ftp/python/3.13.18/' + SOURCE,
             'abb0102e6d4ae027509bcb82327d9dd85515b44a3ba8ad538cfc5e9847029f68'),
    'tiktoken.whl': ('https://files.pythonhosted.org/packages/1f/05/dcf94486d5c5c8d34496abe271ac76c5b785507c8eae71b3708f1ad9b45a/tiktoken-0.12.0-cp313-cp313-macosx_11_0_arm64.whl',
        'a01b12f69052fbe4b080a2cfb867c4de12c704b56178edf1d1d7b273561db160'),
}
MODULES = ('summary.py', 'session_data.py', 'autostart.py', 'composition.py',
           'detail_counts.py', 'attribution.py', 'git_branches.py')
NATIVE = ('Anchor.swift', 'SummaryView.swift', 'Checks.swift', 'UpdateState.swift', 'main.swift')
INPUTS = [*MODULES, 'VERSION', 'native/PanelUpdate.swift', 'native/ReleaseKey.swift',
          'context-panel/SKILL.md', 'context-panel/agents/openai.yaml',
          'scripts/pack_vocab.py', 'scripts/runtime_files.py', 'scripts/build_cpython.sh',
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


def copy_python(tree, base):
    from runtime_files import keep_module, MAC_EXTENSIONS
    lib = base/'lib/python3.13'
    interpreter = tree/('python.exe' if (tree/'python.exe').exists() else 'python')
    binaries = [(interpreter, base/'bin/python3.13')]
    for name in sorted(MAC_EXTENSIONS):
        extension, = (tree/'Modules').glob(name+'.cpython-313-darwin.so')
        binaries.append((extension,lib/'lib-dynload'/extension.name))
    for src, dest in binaries:
        write(dest,src.read_bytes(),True)
    # Do not distribute an interpreter linked to a Homebrew prefix or the builder's SDK.
    linked = subprocess.check_output(['/usr/bin/otool','-L',*[dest for _,dest in binaries]],text=True)
    for line in linked.splitlines():
        if line.startswith('\t') and not line.strip().startswith(('/usr/lib/', '/System/Library/')):
            raise RuntimeError('Non-system dependency: '+line)
    for module in (tree/'Lib').rglob('*.py'):
        relative = module.relative_to(tree/'Lib')
        if keep_module(relative.as_posix(),windows=False):
            write(lib/relative,module.read_bytes())
    write(base/'licenses/LICENSE.cpython.txt',(tree/'LICENSE').read_bytes())
    write(base/'licenses/LICENSE.expat.txt',(tree/'Modules/expat/COPYING').read_bytes())
    write(base/'licenses/PYTHON-NOTICES.rst',(tree/'Doc/license.rst').read_bytes())
    notice = (tree/'Modules/_hacl/Hacl_Hash_SHA2.c').read_bytes().split(b'*/',1)[0]
    write(base/'licenses/LICENSE.hacl.txt',notice+b'*/\n')
    (base/'licenses/DISTRIBUTION.txt').write_text(
        'CPython 3.13.18, arm64 macOS. Built from the official source with -Os.\n'
        'Redistributed with selected library modules, using system SQLite.\n'
        + DEPS[SOURCE][0] + '\n' + DEPS['tiktoken.whl'][0] + '\n')


def runtime(src, scripts):
    # Only release builders compile Python. Use a throwaway prefix without spaces;
    # no install step, local Python configuration or user site packages.
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='panel-cpython-') as tmp:
        with (BUILD/'python-build.log').open('w') as log:
            subprocess.run(['/bin/sh',src/'scripts/build_cpython.sh',fetch(SOURCE)],
                           cwd=tmp,env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin'},check=True,
                           stdout=log,stderr=subprocess.STDOUT)
        copy_python(Path(tmp),scripts/'runtime')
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
                CFBundleIdentifier=identifier, CFBundlePackageType='APPL', CFBundleVersion=VERSION,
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
    sys.path.insert(0,str(src/'scripts'))
    from pack_vocab import pack
    write(scripts/'vendor/o200k_base.bin', pack((src/'vendor/o200k_base.tiktoken').read_bytes()))
    write(scripts/'vendor/o200k_base.json', (src/'vendor/o200k_base.json').read_bytes())
    for name in MODULES:
        shutil.copyfile(src/name, scripts/name)
    shutil.copy(src/'scripts/panelctl', scripts/'panelctl')
    shutil.copyfile(src/'VERSION', scripts/'VERSION')
    shutil.copyfile(src/'scripts/packaged_install.py', res/'packaged_install.py')
    runtime(src,scripts)
    helper = app/'Contents/Helpers'/HELPER
    observer = bundle(helper, BINARY, LABEL, LSUIElement=True,
                      NSAccessibilityUsageDescription='在 Codex 的摘要区域定位并显示本地上下文用量。')
    ui = bundle(app, 'InstallPanel', 'local.codex.context-panel.installer',
                CFBundleDisplayName='Install Codex Context Panel', CFBundleIconFile='Panel.icns',
                CFBundleDevelopmentRegion='en')
    for locale, title in [('en', 'Install Codex Context Panel'), ('zh-Hans', '安装 Codex 上下文面板'),
                          ('zh-Hant', '安裝 Codex 上下文面板')]:
        write(res/(locale+'.lproj')/'InfoPlist.strings', plistlib.dumps({'CFBundleDisplayName': title}))
    swift = ['/usr/bin/swiftc', '-O', '-target', 'arm64-apple-macosx13.0']
    for target, files in [(observer, ['-D', 'PACKAGED', 'native/AutoStart.swift']),
                          (scripts/'PanelUpdate', ['native/PanelUpdate.swift','native/ReleaseKey.swift','native/UpdateState.swift']),
                          (scripts/'ContextSummary', ['native/'+n for n in NATIVE]),
                          (ui, ['native/Installer.swift'])]:
        subprocess.run([*swift, *files, '-o', target], cwd=src, check=True)
    icon = src/'Panel.iconset'
    subprocess.run(['/usr/bin/swift', 'scripts/icon.swift', icon], check=True, cwd=src)
    subprocess.run(['/usr/bin/iconutil', '-c', 'icns', icon, '-o', res/'Panel.icns'], check=True)
    sign(helper, LABEL)
    sign(scripts/'ContextSummary', 'local.codex.context-panel.summary')
    sign(scripts/'PanelUpdate', 'local.codex.context-panel.update')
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
