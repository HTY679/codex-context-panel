from pathlib import Path
from unittest.mock import patch
import tempfile
import unittest
import sys
import plistlib

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import autostart
import summary


class AutoStartTests(unittest.TestCase):
    def test_login_agent_invokes_only_observer(self):
        config=plistlib.loads(plistlib.dumps(autostart.agent_config(autostart.BIN)))
        self.assertEqual(config["ProgramArguments"],[str(autostart.BIN)])
        self.assertEqual(config["LimitLoadToSessionType"],"Aqua")
        self.assertTrue(config["RunAtLoad"])
        self.assertEqual(config["KeepAlive"],{"SuccessfulExit":False})
        self.assertFalse("StartInterval" in config)

    def test_auto_reuses_current_panel(self):
        import os
        mask=os.umask(0o077)
        self.addCleanup(os.umask,mask)
        with tempfile.TemporaryDirectory() as d, patch.object(summary,"CACHE",Path(d)), \
                patch.object(summary,"status",return_value={"pid":1234,"trusted":True}), \
                patch.object(summary.subprocess,"Popen") as start, patch.object(summary,"stop") as stop:
            summary.run("auto")
            start.assert_not_called()
            stop.assert_not_called()

    def test_fails_safe_on_another_launchagent(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"existing.plist"
            original=plistlib.dumps({"Label":"other","ProgramArguments":["/usr/bin/true"]})
            path.write_bytes(original)
            with patch.object(autostart,"JOB",path):
                with self.assertRaises(SystemExit):
                    autostart.check_existing()
            self.assertEqual(path.read_bytes(),original)
