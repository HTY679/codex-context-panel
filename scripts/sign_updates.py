"""Sign the two verified release artifacts on the maintainer's Mac. No upload or key generation."""
import base64
import hashlib
import os
from pathlib import Path
import plistlib
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
KEY = Path.home() / '.config/codex-context-panel/release-signing.pem'
MAC = 'Codex-Context-Panel-macOS-arm64.zip'
WIN = 'Codex-Context-Panel-Windows-x64.exe'


def checked_asset(name, version):
    path = DIST / name
    data = path.read_bytes()
    if not 0 < len(data) <= 64 * 1024 * 1024:
        raise ValueError('Unexpected file size for ' + name)
    digest = hashlib.sha256(data).hexdigest()
    if (DIST / (name + '.sha256')).read_text().strip() != digest + '  ' + name:
        raise ValueError('Release checksum mismatch for ' + name)
    if name == MAC:
        with zipfile.ZipFile(path) as archive:
            info = plistlib.loads(archive.read('Codex Context Panel.app/Contents/Info.plist'))
            if info['CFBundleShortVersionString'] != version or archive.testzip():
                raise ValueError('Wrong macOS build')
    elif data[:2] != b'MZ' or (version + '-').encode('utf-16le') not in data:
        raise ValueError('Wrong Windows build')
    return f'{len(data)} {digest}\n'


def sign():
    version = (ROOT / 'VERSION').read_text().strip()
    if not re.fullmatch(r'(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}', version):
        raise ValueError('Expected a stable x.y.z release')
    body = ('codex-context-panel-v1\n' + version + '\n' +
            checked_asset(MAC, version) + checked_asset(WIN, version)).encode('ascii')
    if KEY.is_symlink() or not KEY.is_file() or KEY.stat().st_uid != os.getuid() or KEY.stat().st_mode & 0o077:
        raise ValueError('The private release key must be readable only by its owner')
    openssl = '/usr/bin/openssl'
    public = subprocess.check_output([openssl, 'rsa', '-in', KEY, '-RSAPublicKey_out', '-outform', 'DER'])
    modulus = subprocess.check_output([openssl, 'rsa', '-in', KEY, '-modulus', '-noout'])
    raw = bytes.fromhex(modulus.decode().strip().split('=')[1])
    for part, file in [(raw, 'windows/ReleaseKey.cs'), (public, 'native/ReleaseKey.swift')]:
        if len(raw) != 384 or b'"' + base64.b64encode(part) + b'"' not in (ROOT / file).read_bytes():
            raise ValueError('Key does not match ' + file)
    signature = subprocess.check_output([openssl, 'dgst', '-sha256', '-sign', KEY], input=body)
    output = DIST / 'updates-v1.txt'
    output.write_bytes(body + base64.b64encode(signature) + b'\n')
    print('Signed', version, output.name)


if __name__ == '__main__':
    sign()
