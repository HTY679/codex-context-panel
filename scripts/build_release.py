"""Build a reproducible Finder archive using only staged Git blobs."""
import hashlib
from pathlib import Path
import stat
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BASE = 'Codex-Context-Panel'
FILES = {
    'Install.command', 'setup_panel.py', 'install.py', 'autostart.py', 'summary.py',
    'session_data.py', 'composition.py', 'attribution.py', 'detail_counts.py', 'git_branches.py',
    'context-panel/SKILL.md', 'context-panel/agents/openai.yaml',
    'native/Anchor.swift', 'native/SummaryView.swift', 'native/Checks.swift',
    'native/main.swift', 'native/AutoStart.swift',
}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def build():
    vendor = set(git('ls-files', '-z', '--', 'vendor/').decode().strip('\0').split('\0'))
    if not any(f.endswith('/licenses/LICENSE') for f in vendor) or not any(f.endswith('.so') for f in vendor):
        raise SystemExit('Missing tokenizer binary or license')
    out = ROOT / 'dist'
    out.mkdir(exist_ok=True)
    path = out / (BASE + '-macOS-arm64.zip')
    with zipfile.ZipFile(path, 'w') as archive:
        for name in sorted(FILES | vendor):
            if Path(name).name in {'RECORD','REQUESTED','INSTALLER'} or '..' in Path(name).parts:
                raise SystemExit(f'Unexpected release file {name}')
            is_entry = name == 'Install.command'
            entry = zipfile.ZipInfo(BASE + '/' + (name if is_entry else 'Resources/' + name))
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | (0o755 if is_entry or name.endswith('.so') else 0o644)) << 16
            archive.writestr(entry, git('show', ':' + name), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    checksum = digest + '  ' + path.name + '\n'
    path.with_suffix('.zip.sha256').write_text(checksum)
    print(checksum, end='')


if __name__ == '__main__':
    build()
