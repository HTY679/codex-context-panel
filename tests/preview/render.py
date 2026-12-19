"""Build README examples from a fixed demo. Personal previews stay in ignored output/."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument('--current-thread', action='store_true',
                    help='Render personal usage and file names only to local output/summary.')
options = parser.parse_args()

if options.current_thread:
    sys.path.insert(0, str(root))
    from session_data import SessionReader
    data = SessionReader(Path.home()/'.codex').snapshot(os.environ['CODEX_THREAD_ID'], breakdown=True)
    data['serial'] = 1
    for key, entries in data.pop('timeline', {}).items():
        data[key] = entries
    for key in ('goals', 'todo', 'decisions', 'files', 'done'):
        data[key] = [''] * len(data[key])
    dest = root/'output/summary'
else:
    data = json.loads(Path(__file__).with_name('demo.json').read_text())
    dest = root/'docs/screenshots'

with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp)/'preview'
    images = Path(tmp)/'output/summary'
    images.mkdir(parents=True)
    subprocess.run(['/usr/bin/swiftc', 'native/SummaryView.swift', 'tests/preview/main.swift',
                    '-o', binary], check=True, cwd=root)
    subprocess.run([binary], input=json.dumps(data).encode(), check=True, cwd=tmp)
    dest.mkdir(parents=True, exist_ok=True)
    for path in images.glob('*.png'):
        shutil.copyfile(path, dest/path.name)
