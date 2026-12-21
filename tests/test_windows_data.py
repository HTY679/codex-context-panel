"""Synthetic UTF-8 feed tests for the unpacked Windows runtime and the macOS source tree."""
import base64
from contextlib import closing
import json
import os
from pathlib import Path, PureWindowsPath
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(os.environ.get('PANEL_TEST_ROOT', Path(__file__).resolve().parents[1])).resolve()
sys.path.insert(0, str(ROOT))
import summary
from session_data import _windows_path, _file, readonly_uri
from attribution import argument_paths, command_paths, display_paths

THREAD = '00000000-0000-0000-0000-000000000001'
OTHER = '00000000-0000-0000-0000-000000000002'
TITLE = '项目进度'


class WindowsDataTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / '离线 测试'
        self.project = self.home / '项目'
        git = self.project / '.git'
        (git / 'refs/heads').mkdir(parents=True)
        (git / 'HEAD').write_bytes(b'ref: refs/heads/main\r\n')
        (git / 'refs/heads/main').write_bytes(b'a' * 40 + b'\r\n')
        (git / 'packed-refs').write_bytes(b'b' * 40 + b' refs/remotes/origin/topic\r\n')
        (git / 'config').write_bytes(b'[remote "origin"]\r\n url = https://github.com/demo/repo\r\n')
        log = self.home / 'sessions/2026/01/01' / ('rollout-test-' + THREAD + '.jsonl')
        log.parent.mkdir(parents=True)
        records = [
            dict(type='event_msg', payload=dict(type='user_message', message='核对进度')),
            dict(type='event_msg', payload=dict(type='plan_update', plan=[
                dict(step='检查 README', status='completed')])),
            dict(type='event_msg', payload=dict(type='task_started', model_context_window=800)),
            dict(type='response_item', payload=dict(type='function_call', call_id='p',
                 name='read_file', arguments=json.dumps(dict(path=r'C:\Users\demo\src\example.py')))),
            dict(type='token_usage_record', payload=dict(usage=dict(input_tokens=70))),
            dict(type='response_item', payload=dict(type='function_call_output', call_id='p', output='hello world')),
            dict(type='token_usage_record', payload=dict(usage=dict(input_tokens=111, cached_input_tokens=24))),
        ]
        log.write_bytes(''.join(json.dumps(r, ensure_ascii=False)+'\r\n' for r in records).encode())
        with closing(sqlite3.connect(self.home / '.codex-global-state.sqlite')) as db:
            db.execute('CREATE TABLE settings(key,value)')
            db.execute('INSERT INTO settings VALUES (?,?)',
                       ('desktop-last-route-v1', json.dumps(dict(route='/local/'+THREAD))))
            db.commit()
        self.db = self.home / 'state_5.sqlite'
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('CREATE TABLE threads(id,name,title,cwd,rollout_path,model)')
            db.execute('INSERT INTO threads VALUES (?,?,?,?,?,?)',
                       (THREAD, TITLE, TITLE, self.project.as_uri(), str(log), 'model'))
            db.commit()

    def test_readonly_local_uri(self):
        self.assertEqual(readonly_uri(PureWindowsPath('D:/部分 #1/50%.sqlite')),
                         'file:///D:/%E9%83%A8%E5%88%86%20%231/50%25.sqlite?mode=ro')
        with self.assertRaises(ValueError):
            readonly_uri(PureWindowsPath('//server/share/index.sqlite'))

    def test_local_drive_and_path_labels(self):
        for value in [r'C:\x\中文 test', r'\\?\C:\x\中文 test', 'file:///C:/x/中文%20test']:
            self.assertEqual(_windows_path(value), PureWindowsPath('C:/x/中文 test'))
        for value in [r'\\server\share\path', r'\\?\UNC\host\share', r'\\.\pipe\test', 'C:drive',
                      'file://server/dirname', 'file:////host/share', 'C:/a:stream', '../test']:
            with self.assertRaises(ValueError):
                _windows_path(value)
        self.assertEqual(_file(r'C:\Users\demo\.ssh\config'), '')
        self.assertEqual(_file(r'C:\Users\demo\src\readme.md'), 'src/readme.md')

    def test_unique_title_and_positive_route_required(self):
        with patch.object(summary, 'WINDOWS', True):
            for caption in [TITLE, TITLE+' - Codex', TITLE+' — Codex', TITLE+' - ChatGPT']:
                self.assertTrue(summary.matches_window(self.home, THREAD, caption))
            for caption in ['Codex', 'ChatGPT', '', '项目', '另一个会话 - Codex']:
                self.assertFalse(summary.matches_window(self.home, THREAD, caption))
            feed = summary.Feed(self.home)
            self.assertEqual(feed.reply(True, TITLE), {})
            self.assertEqual(feed.reply(True, TITLE)['used'], 111)
            with closing(sqlite3.connect(self.db)) as db:
                db.execute('INSERT INTO threads(id,title) VALUES (?,?)', (OTHER, TITLE))
                db.commit()
            self.assertEqual(feed.reply(True, TITLE), {})
            self.assertFalse(summary.matches_window(self.home, THREAD, TITLE + ' - Codex'))
            with closing(sqlite3.connect(self.home / '.codex-global-state.sqlite')) as db:
                db.execute('DELETE FROM settings')
                db.commit()
            self.assertEqual(feed.reply(True, TITLE), {})

    def test_powershell_literal_file_attribution(self):
        cwd = r'C:\project'
        shell = [r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe', '-NoProfile', '-Command']
        cmd = shell + [r"Get-Content -LiteralPath 'C:\project\src\文件 名.txt' -Raw"]
        self.assertEqual(command_paths(dict(cwd=cwd, command=cmd)), ['C:/project/src/文件 名.txt'])
        self.assertEqual(command_paths(dict(cwd=cwd, command=r'Get-Content .\README.md -TotalCount 10')),
                         ['C:/project/README.md'])
        self.assertEqual(argument_paths(dict(cwd=cwd, path=r'D:\src\foo.py')), ['D:/src/foo.py'])
        secret = command_paths(dict(cwd=cwd, command=r'cat C:\Users\demo\.ssh\id_rsa'))
        self.assertEqual(list(display_paths(secret).values()), ['敏感文件'])
        for cmd in ('Get-Content *', 'Get-Content $path', 'Get-Content a; echo unrelated', 'Get-Content a | command'):
            self.assertEqual(command_paths(dict(cwd=cwd, command=cmd)), [])

    def test_isolated_feed_and_reset(self):
        # Exercise the other Codex startup format in the bundled interpreter.
        with closing(sqlite3.connect(self.home / '.codex-global-state.sqlite')) as db:
            db.execute("UPDATE settings SET value=?", (json.dumps('/local/'+THREAD),))
            db.commit()
        title = TITLE + (' - Codex' if os.name == 'nt' else ' — Codex')
        key = base64.b64encode(title.encode()).decode()
        requests = [f'stats {key}', f'stats {key}', f'details {key}', f'stats-en {key}',
                    f'details-en {key}', f'details {key}', 'hide', f'details {key}']
        proc = subprocess.run([os.environ.get('PANEL_TEST_PYTHON', sys.executable), '-I', '-B', '-X', 'utf8', str(ROOT/'summary.py'), 'feed'],
                              input=('\n'.join(requests)+'\n').encode(), capture_output=True, timeout=25,
                              env=dict(os.environ, CODEX_HOME=str(self.home)))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        first, stats, details, compact, english, back, hidden, last = map(json.loads, proc.stdout.splitlines())
        self.assertEqual([first, hidden, last], [{}, {}, {}])
        self.assertEqual((stats['used'], stats['cached'], stats['capacity']), (111,24,800))
        self.assertNotIn('goals', stats)
        self.assertEqual(details['trend'], [70,111])
        self.assertEqual(details['goals'], ['核对进度'])
        self.assertEqual(stats, compact)
        self.assertEqual(details, back)
        self.assertEqual(details['timeline']['done'][0]['text'], '计划 · 检查 README')
        self.assertEqual(english['timeline']['done'][0]['text'], 'Plan · 检查 README')
        for field in ('serial', 'goals', 'composition', 'fileParts', 'toolParts', 'git'):
            self.assertEqual(details[field], english[field])
        self.assertEqual(details['git']['host'], 'GitHub')
        self.assertEqual([r['name'] for r in details['git']['branches']], ['main','topic'])
        if os.name == 'nt':
            self.assertEqual(details['composition']['files'], 2)
            self.assertEqual(details['fileParts'], [dict(name='example.py', tokens=2)])
            self.assertEqual(details['toolParts'][0]['name'], 'read_file')
        self.assertNotIn('demo', str(details))
        self.assertNotIn(str(self.home), str(details))


if __name__ == '__main__':
    unittest.main()
