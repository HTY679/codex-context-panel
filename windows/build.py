"""Build and exercise the self-contained x64 executable on a Windows runner."""
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from pack_vocab import pack
from runtime_files import WIN_RUNTIME, keep_module

BUILD = ROOT/'build/windows'
DIST = ROOT/'dist'
EXE = DIST/'Codex-Context-Panel-Windows-x64.exe'
PYTHON = ('https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip',
          '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964')
WHEEL = ('https://files.pythonhosted.org/packages/80/57/ce64fd16ac390fafde001268c364d559447ba09b509181b2808622420eec/tiktoken-0.12.0-cp314-cp314-win_amd64.whl',
         '399c3dd672a6406719d84442299a490420b458c44d3ae65516302a99675888f3')
MODULES = ('summary.py','git_branches.py','attribution.py','session_data.py','composition.py','detail_counts.py')


def dependency(filename, source):
    url, sha = source
    target = BUILD/filename
    if not target.is_file():
        with urllib.request.urlopen(url, timeout=90) as stream:
            target.write_bytes(stream.read())
    if hashlib.sha256(target.read_bytes()).hexdigest() != sha:
        raise ValueError('SHA-256 mismatch for '+filename)
    return zipfile.ZipFile(target)


def payload():
    output = BUILD/'payload.zip'
    def put(name, data):
        if not name.isascii() or name.startswith('/') or '..' in Path(name).parts or ':' in name:
            raise ValueError(name)
        z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(output,'w') as z, dependency('embed.zip',PYTHON) as python, dependency('token.whl',WHEEL) as wheel:
        for name in sorted(WIN_RUNTIME):
            put('runtime/'+name, python.read(name))
        # Repack the official bytecode without requiring the builder to run Python 3.14.
        reduced = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(python.read('python314.zip'))) as full, zipfile.ZipFile(reduced,'w') as lib:
            for name in sorted(full.namelist()):
                if keep_module(name, windows=True):
                    lib.writestr(zipfile.ZipInfo(name), full.read(name), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        put('runtime/python314.zip', reduced.getvalue())
        for name in wheel.namelist():
            if not name.endswith(('/', '/RECORD')):
                put('vendor/'+name,wheel.read(name))
        put('vendor/o200k_base.bin', pack((ROOT/'vendor/o200k_base.tiktoken').read_bytes()))
        for name in (*MODULES, 'vendor/o200k_base.json'):
            put(name,(ROOT/name).read_bytes())
        put('runtime/SOURCES.txt',('Embedded CPython 3.14.11 (selected library modules) and tiktoken 0.12.0\n'+PYTHON[0]+'\n'+WHEEL[0]+'\n').encode())
        put('demo.json',(ROOT/'tests/preview/demo.json').read_bytes())
    return output


def compile_exe(archive):
    fx = Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319'
    wpf = fx/'WPF'
    references = ('System','System.Core','System.Xml','System.Drawing','System.Windows.Forms',
                  'System.Web.Extensions','System.IO.Compression','System.IO.Compression.FileSystem','System.Xaml',
                  'WindowsBase','PresentationCore','PresentationFramework','UIAutomationClient','UIAutomationTypes')
    args = [fx/'csc.exe','/nologo','/codepage:65001','/optimize+','/platform:x64','/target:winexe',
            '/win32manifest:windows/app.manifest','/win32icon:windows/Panel.ico','/resource:'+str(archive)+',Payload',
            '/out:'+str(EXE)]
    for ref in references:
        assembly = ref+'.dll'
        args.append('/reference:'+str(next(p/assembly for p in (wpf,fx) if (p/assembly).exists())))
    subprocess.run([*args, *sorted((ROOT/'windows').glob('*.cs'))],cwd=ROOT,check=True)


def verify():
    with tempfile.TemporaryDirectory(prefix='panel try ') as tmp:
        root = Path(tmp)
        env = dict(os.environ,PATH=os.environ['SystemRoot']+'\\System32',PYTHONPATH='invalid',PYTHONHOME='invalid')
        # Show missing imports in CI before the graphical executable redirects stdio.
        with zipfile.ZipFile(BUILD/'payload.zip') as archive:
            archive.extractall(root/'probe')
        subprocess.run([root/'probe/runtime/python.exe', '-I', '-B', '-X', 'utf8', 'summary.py', 'feed'],
                       input=b'hide\n', env=dict(env,CODEX_HOME=str(root/'empty')),cwd=root/'probe',
                       check=True,timeout=20)
        shutil.copyfile(ROOT/'tests/updates-v1.txt', root/'updates-v1.txt')
        result = subprocess.run([EXE, '--self-test',root], env=env, cwd=root,timeout=100)
        if (root/'test.log').is_file():
            print((root/'test.log').read_text(encoding='utf-8-sig'))
        result.check_returncode()
        scripts = root/'payload'
        env['PANEL_TEST_ROOT'] = str(scripts)
        # Keep unittest, mock and their dependencies in the test runner only. Every
        # end-to-end request below still runs in the extracted, reduced interpreter.
        with dependency('embed.zip', PYTHON) as full:
            full.extractall(root/'test-runtime')
        env['PANEL_TEST_PYTHON'] = str(scripts/'runtime/python.exe')
        subprocess.run([root/'test-runtime/python.exe','-I','-B','-X','utf8',ROOT/'tests/test_windows_data.py'],
                       env=env,cwd=root,check=True,timeout=60)
        for image in root.glob('preview*.png'):
            shutil.copyfile(image, DIST/image.name)
    digest = hashlib.sha256(EXE.read_bytes()).hexdigest()
    EXE.with_suffix('.exe.sha256').write_bytes((digest+'  '+EXE.name+'\n').encode('ascii'))
    print(EXE.name,EXE.stat().st_size,digest)


if __name__ == '__main__':
    BUILD.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(exist_ok=True)
    archive = payload()
    if '--payload-only' not in sys.argv:
        compile_exe(archive)
        verify()
