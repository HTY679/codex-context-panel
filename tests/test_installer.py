"""Exercise the installer's control flow without touching launchd, TCC or any live app."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import setup_panel as setup


class InstallerTests(unittest.TestCase):
    def test_existing_authorized_app_only_restarts_panel(self):
        state=dict(loaded=True,trusted=True,client=100,state='started')
        with patch.object(setup.autostart,'state',return_value=state), \
                patch.object(setup,'python') as run, redirect_stdout(io.StringIO()):
            setup.activate()
        run.assert_called_once_with(setup.SCRIPTS/'summary.py','restart','--via-agent')

    def test_first_install_uses_packaged_source_for_authorization(self):
        states = [dict(loaded=False),dict(loaded=True,client=111,trusted=False,state='waiting-accessibility')]
        output=io.StringIO()
        with patch.object(setup.autostart,'state',side_effect=states), \
                patch.object(setup,'python') as run, redirect_stdout(output):
            setup.activate()
        run.assert_called_once_with(setup.ROOT/'autostart.py','authorize')
        self.assertIn('辅助功能',output.getvalue())

    def test_authorized_waiting_for_codex(self):
        state=dict(loaded=True,trusted=True,client=0,state='waiting-codex')
        with patch.object(setup.autostart,'state',return_value=state), \
                patch.object(setup,'python') as run, redirect_stdout(io.StringIO()):
            setup.activate()
        run.assert_not_called()

    def test_failure_is_reported(self):
        states=[dict(loaded=False),dict(loaded=True,trusted=True,state='launch-failed')]
        with patch.object(setup.autostart,'state',side_effect=states), \
                patch.object(setup,'python'), self.assertRaises(SystemExit):
            setup.activate()

    def test_input_scripts_parse_and_use_pinned_checksum(self):
        for name in ('install.sh','Install.command'):
            subprocess.run(['/bin/bash','-n',str(ROOT/name)],check=True)
        text=(ROOT/'install.sh').read_text()
        self.assertRegex(text,r'local expected=[a-f0-9]{64}\n')
        self.assertLess(text.index('shasum -a 256'),text.index('ditto -x'))

    def test_preflight_and_conflicting_skill_in_isolated_home(self):
        with tempfile.TemporaryDirectory() as d:
            env=dict(os.environ,HOME=d)
            args=[str(ROOT/'Install.command'),'--check']
            p=subprocess.run(args,env=env,text=True,capture_output=True)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertFalse((Path(d)/'.codex').exists())
            conflict=Path(d)/'.codex/skills/context-panel'
            conflict.mkdir(parents=True)
            f=conflict/'SKILL.md'
            f.write_text('existing')
            p=subprocess.run(args,env=env,text=True,capture_output=True)
            self.assertNotEqual(p.returncode,0)
            self.assertEqual(f.read_text(),'existing')
            self.assertFalse((Path(d)/'Library/LaunchAgents').exists())
