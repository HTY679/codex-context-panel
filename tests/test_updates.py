"""Exercise macOS update validation offline. All files live in an isolated user folder."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = (ROOT / 'tests/updates-v1.txt').read_bytes()


@unittest.skipUnless(sys.platform == 'darwin', 'Requires the macOS Security framework')
class UpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.home = Path(cls.tmp.name).resolve()
        cls.scripts = cls.home / '.codex/skills/context-panel/scripts'
        cls.cache = cls.home / '.codex/cache/context-panel'
        cls.scripts.mkdir(parents=True)
        cls.cache.mkdir(parents=True)
        (cls.scripts.parent / '.installed-context-panel').touch()
        (cls.scripts / 'VERSION').write_text('1.5.0\n')
        cls.updater = cls.scripts / 'PanelUpdate'
        subprocess.run(['/usr/bin/swiftc', 'native/ReleaseKey.swift', 'native/PanelUpdate.swift',
                        'native/UpdateState.swift', '-o', cls.updater], cwd=ROOT, check=True)

    def invoke(self, *args, success=True):
        p = subprocess.run([self.updater, *args], timeout=10, text=True, capture_output=True,
                           env=dict(HOME=str(self.home), PATH='/usr/bin:/bin'))
        self.assertEqual(p.returncode == 0, success, p.stderr)
        return p.stdout

    def test_signature_and_asset(self):
        manifest = self.home/'updates-v1.txt'
        asset = self.home/'fixture.zip'
        manifest.write_bytes(FIXTURE)
        asset.write_bytes(b'mac fixture\n')
        self.assertEqual(self.invoke('--verify', manifest, asset).strip(), '0.0.1')
        for invalid in (FIXTURE.replace(b'0.0.1', b'9.0.1'), FIXTURE[:-1], FIXTURE+b'\n',
                        FIXTURE.replace(b'\n', b'\r\n'), FIXTURE[:200]+b'!'+FIXTURE[201:]):
            manifest.write_bytes(invalid)
            self.invoke('--verify', manifest, asset, success=False)
        manifest.write_bytes(FIXTURE)
        for corrupt in (b'mac FIXTURE\n', b'mac fixture', b''):
            asset.write_bytes(corrupt)
            self.invoke('--verify', manifest, asset, success=False)

    def test_daily_check_and_disabled(self):
        self.invoke('--test')
        (self.cache/'pending-update.txt').write_bytes(FIXTURE)
        (self.cache/'pending-update.zip').write_bytes(b'mac fixture\n')
        self.invoke('--disable')
        self.invoke('--scheduled')
        self.assertFalse((self.cache/'pending-update.txt').exists())
        self.assertFalse((self.cache/'pending-update.zip').exists())
        status = json.loads(self.invoke('--status'))
        self.assertFalse(status['enabled'])
        self.assertEqual(status['checked'], 0)
        (self.cache/'updates-disabled').unlink()
        status.update(phase='current', checked=time.time())
        (self.cache/'update-state.json').write_text(json.dumps(status))
        self.invoke('--scheduled')
        again = json.loads(self.invoke('--status'))
        self.assertTrue(again['enabled'])
        self.assertEqual(again['checked'], status['checked'])
        self.assertEqual(again['phase'], 'current')


if __name__ == '__main__':
    unittest.main()
