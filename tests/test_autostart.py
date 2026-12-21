import errno
import os
from pathlib import Path
from unittest.mock import Mock, patch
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


class ColdStartTests(unittest.TestCase):
    """Simulate child processes and elapsed time without invoking launchd or AX."""
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.umask, os.umask(0o077))
        self.root = Path(temp.name)
        (self.root/'ContextSummary').touch()
        self.lease = self.root/'summary-lease'
        self.now = 0

        def replace(obj, key, *args, **kwargs):
            stub = patch.object(obj, key, *args, **kwargs)
            self.addCleanup(stub.stop)
            return stub.start()

        for key in ('BASE', 'HOME', 'CACHE'):
            replace(summary, key, self.root)
        self.status = replace(summary, 'status', return_value={})
        self.spawn = replace(summary.subprocess, 'Popen')
        replace(summary.time, 'monotonic', lambda: self.now)
        self.sleep = replace(summary.time, 'sleep', side_effect=self.advance)
        replace(summary, 'print', create=True)

    def advance(self, seconds):
        self.now += seconds

    def test_transient_error_then_early_exit_then_healthy_wait(self):
        exited = Mock(pid=1)
        exited.poll.return_value = 1
        waiting = Mock(pid=2)
        waiting.poll.return_value = None
        self.spawn.side_effect = [BlockingIOError(errno.EAGAIN, "busy"), exited, waiting]
        info = dict(pid=2, trusted=True, visible=False, state="no-summary")
        self.status.side_effect = lambda: info if self.spawn.call_count == 3 else {}
        summary.run("auto")
        self.assertEqual(self.spawn.call_count, 3)
        self.assertGreater(self.now, 0)
        self.assertLess(self.now, 5.2)
        self.assertEqual({call.args[0][2] for call in self.spawn.call_args_list}, {self.lease.read_text()})
        summary.run("auto")  # Rapid Codex relaunch reuses the same live panel.
        self.assertEqual(self.spawn.call_count, 3)

    def test_no_duplicate_for_slow_live_child(self):
        self.spawn.return_value.poll.return_value = None
        with self.assertRaisesRegex(SystemExit, "未响应"):
            summary.run("auto")
        self.assertEqual(self.spawn.call_count, 1)
        self.assertAlmostEqual(self.now, 5.2)

    def test_exit_retries_bounded(self):
        self.spawn.return_value.poll.return_value = 1
        with self.assertRaisesRegex(SystemExit, "未响应"):
            summary.run("auto")
        self.assertEqual(self.spawn.call_count, 3)
        self.assertLessEqual(self.now, 5.2)

    def test_stop_during_backoff_cancels_retry(self):
        self.spawn.return_value.poll.return_value = 1
        self.sleep.side_effect = lambda delay: summary.stop()
        summary.run("auto")
        self.assertFalse(self.lease.exists())
        self.assertEqual(self.spawn.call_count, 1)

    def test_manual_start_does_not_retry(self):
        self.spawn.return_value.poll.return_value = 1
        with self.assertRaisesRegex(SystemExit, "未响应"):
            summary.run("start")
        self.assertEqual(self.spawn.call_count, 1)

    def test_permanent_error_does_not_retry(self):
        self.spawn.side_effect = PermissionError(errno.EACCES, "denied")
        with self.assertRaises(PermissionError):
            summary.run("auto")
        self.assertEqual(self.spawn.call_count, 1)

    def test_no_retry_when_permission_missing(self):
        self.spawn.return_value.pid = 9
        self.spawn.return_value.poll.return_value = None
        self.status.side_effect = lambda: (dict(pid=9, trusted=False)
                                           if self.spawn.called and self.lease.exists() else {})
        with self.assertRaisesRegex(SystemExit, "辅助功能权限"):
            summary.run("auto")
        self.assertFalse(self.lease.exists())
        self.assertEqual(self.spawn.call_count, 1)
