"""Exercise only isolated temporary Git repositories. No remote transport is used."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from git_branches import BranchReader


A = '00000000-0000-0000-0000-000000000001'
B = '00000000-0000-0000-0000-000000000002'


class GitBranchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / '示例 project'
        self.cwd = self.project / 'nested'
        self.cwd.mkdir(parents=True)
        self.git('init', '--quiet', '-b', 'main')
        with closing(sqlite3.connect(self.home / 'state_5.sqlite')) as db:
            db.execute('CREATE TABLE threads(id, cwd)')
            db.execute('INSERT INTO threads VALUES (?, ?)', (A, str(self.cwd)))
            db.commit()
        self.reader = BranchReader(self.home)

    def git(self, *args, data=None):
        env = {'HOME': str(self.home), 'PATH': '/usr/bin:/bin',
               'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
               'GIT_ALLOW_PROTOCOL': '', 'GIT_TERMINAL_PROMPT': '0'}
        return subprocess.run(['/usr/bin/git', '-c', 'user.name=Demo', '-c',
                               'user.email=demo@example.invalid', *args], cwd=self.project,
                              check=True, input=data, capture_output=True, text=True,
                              env=env).stdout.strip()

    def test_local_and_known_remote_refs_without_url_or_credentials(self):
        self.git('remote', 'add', 'origin', 'https://demo:fake-token@github.com/owner/private.git')
        self.git('commit', '--allow-empty', '-m', 'init')
        self.git('branch', 'aaa')
        self.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
        self.git('update-ref', 'refs/remotes/origin/feature/输出', 'HEAD')
        self.git('update-ref', 'refs/remotes/stale/unconfigured', 'HEAD')
        self.git('symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main')
        config = self.project / '.git/config'
        before = config.read_bytes()
        with patch.dict(os.environ, {'GIT_DIR': '/invalid/override'}):
            state = self.reader.snapshot(A)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(state, dict(repo=self.project.name, host='GitHub', current='main',
                                    branches=[dict(name='main', current=True, remote=False),
                                              dict(name='aaa', current=False, remote=False),
                                              dict(name='feature/输出', current=False, remote=True)],
                                    total=3))

    def test_cache_is_short_lived_and_thread_specific(self):
        self.git('remote', 'add', 'upstream', 'git@gitlab.com:example/demo.git')
        state = self.reader.snapshot(A)
        self.assertEqual(state['current'], 'main')
        self.assertEqual(state['host'], 'GitLab')
        state['branches'].clear()
        with patch('git_branches._repository') as run:
            self.assertEqual(len(self.reader.snapshot(A)['branches']), 1)
            run.assert_not_called()
        self.assertIsNone(self.reader.snapshot(B))
        self.git('commit', '--allow-empty', '-m', 'init')
        self.git('checkout', '--detach', 'HEAD')
        state = self.reader.snapshot(A)
        self.assertEqual(state['current'], 'HEAD · '+self.git('rev-parse', 'HEAD')[:8])
        self.assertFalse(any(b['current'] for b in state['branches']))
        self.git('checkout', 'main')
        self.reader._until = 0
        self.assertEqual(self.reader.snapshot(A)['current'], 'main')

    def test_only_linked_repositories_no_accidental_home_repo(self):
        self.assertIsNone(self.reader.snapshot(A))
        self.git('remote', 'add', 'origin', 'git@github.com:demo/project.git')
        with patch.object(Path, 'home', return_value=self.project):
            self.assertIsNone(BranchReader(self.home).snapshot(A))

    def test_rollout_fallback_bound_to_thread_and_file_uri(self):
        self.git('remote', 'add', 'origin', 'ssh://git@private.example:2222/demo')
        path = self.home / 'sessions/2026/12/19' / ('rollout-demo-'+B+'.jsonl')
        path.parent.mkdir(parents=True)
        meta = dict(type='session_meta', payload=dict(id=A, cwd=self.cwd.as_uri()))
        path.write_text(json.dumps(meta)+'\n')
        self.assertIsNone(self.reader.snapshot(B))
        meta['payload']['id'] = B
        path.write_text(json.dumps(meta)+'\n')
        state = BranchReader(self.home).snapshot(B)
        self.assertEqual(state['host'], 'Git')
        self.assertNotIn('private.example', str(state))
        self.assertIsNone(self.reader.snapshot('../'+B))

    def test_bounded_results_always_include_current_branch(self):
        self.git('remote', 'add', 'origin', 'git@github.com:demo/project.git')
        self.git('commit', '--allow-empty', '-m', 'init')
        self.git('update-ref', '--stdin', data=''.join(
            f'update refs/heads/a-{n} HEAD\n' for n in range(18)))
        state = self.reader.snapshot(A)
        self.assertEqual(state['total'], 19)
        self.assertEqual(len(state['branches']), 12)
        self.assertEqual(state['branches'][0]['name'], 'main')

    def test_worktree_private_head_and_shared_packed_refs(self):
        self.git('remote', 'add', 'origin', 'https://github.com/example/repo')
        self.git('commit', '--allow-empty', '-m', 'init')
        self.git('update-ref', 'refs/remotes/origin/feature/packed', 'HEAD')
        linked = self.home / '另一个 worktree'
        self.git('worktree', 'add', '-b', 'linked', str(linked))
        self.git('pack-refs', '--all', '--prune')
        self.git('branch', 'loose')
        with closing(sqlite3.connect(self.home / 'state_5.sqlite')) as db:
            db.execute('INSERT INTO threads VALUES (?, ?)', (B, str(linked)))
            db.commit()
        with patch('subprocess.Popen', side_effect=AssertionError('Unexpected command')):
            state = self.reader.snapshot(B)
        self.assertEqual(state['repo'], linked.name)
        self.assertEqual(state['current'], 'linked')
        self.assertEqual([b['name'] for b in state['branches']],
                         ['linked', 'loose', 'main', 'feature/packed'])
        self.assertTrue(state['branches'][-1]['remote'])


class NoToolsTests(unittest.TestCase):
    """Construct the files backend directly, without Git or developer tools."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        root = self.home / 'repo'
        self.gitdir = root / '.git'
        (self.gitdir / 'refs/heads').mkdir(parents=True)
        (self.gitdir / 'HEAD').write_text('ref: refs/heads/main\n')
        (self.gitdir / 'config').write_text(
            '[remote "origin"]\n url = git@github.com:demo/test.git\n'
            '[include]\n path = ignored.config\n')
        (self.gitdir / 'ignored.config').write_text('[remote "ignored"]\n url = ignored\n')
        (self.gitdir / 'packed-refs').write_text(
            '# pack-refs with: peeled\n' +
            'a' * 40 + ' refs/remotes/origin/one\n' +
            'b' * 40 + ' refs/remotes/ignored/two\n')
        with closing(sqlite3.connect(self.home / 'state_5.sqlite')) as db:
            db.execute('CREATE TABLE threads(id, cwd)')
            db.execute('INSERT INTO threads VALUES (?, ?)', (A, str(root)))
            db.commit()
        self.reader = BranchReader(self.home)

    def test_no_tools_or_symlink_traversal(self):
        outside = self.home / 'outside'
        outside.mkdir()
        (outside / 'private').write_text('f' * 40 + '\n')
        refs = self.gitdir / 'refs/heads'
        (refs / 'other').symlink_to(outside)
        (refs / 'alias').symlink_to(outside / 'private')
        (refs / 'temp.lock').write_text('f' * 40 + '\n')
        (refs / 'unfinished').write_text('invalid\n')
        os.mkfifo(refs / 'pipe')
        with patch('subprocess.Popen', side_effect=AssertionError('Unexpected command')):
            state = self.reader.snapshot(A)
        self.assertEqual(state['host'], 'GitHub')
        self.assertEqual([b['name'] for b in state['branches']], ['main', 'one'])

    def test_fail_closed_on_timeout(self):
        with patch('git_branches.time.monotonic', side_effect=[0, 1, 2]):
            self.assertIsNone(self.reader.snapshot(A))

    def test_rejects_oversized_or_linked_metadata(self):
        head = self.gitdir / 'HEAD'
        head.write_text('ref: refs/heads/' + 'a' * 4096)
        self.assertIsNone(self.reader.snapshot(A))
        head.unlink()
        head.symlink_to(self.gitdir / 'config')
        self.assertIsNone(BranchReader(self.home).snapshot(A))


if __name__ == '__main__':
    unittest.main()
