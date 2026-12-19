"""Read only locally available Git refs for a single selected Codex thread."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from urllib.parse import unquote, urlsplit


_THREAD = re.compile(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')
_LIMIT = 12
_HOSTS = {'github.com': 'GitHub', 'ssh.github.com': 'GitHub', 'gitlab.com': 'GitLab',
          'bitbucket.org': 'Bitbucket', 'gitee.com': 'Gitee', 'codeberg.org': 'Codeberg',
          'gitcode.com': 'GitCode', 'dev.azure.com': 'Azure DevOps'}


def _directory(value):
    if not isinstance(value, str):
        return None
    if value.startswith('file:///'):
        value = unquote(urlsplit(value).path)
    path = Path(value)
    if path.is_absolute() and path.is_dir():
        return path.resolve()
    return None


def _thread_directory(home, thread):
    db = home / 'state_5.sqlite'
    if db.is_file():
        try:
            with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True, timeout=.05)) as conn:
                row = conn.execute('SELECT cwd FROM threads WHERE id=?', (thread,)).fetchone()
            if row and row[0]:
                return _directory(row[0])
        except sqlite3.Error:
            pass
    # Some older indexes have no cwd. Never infer it from recent activity or a tool's cd.
    sessions = home / 'sessions'
    for path in sessions.glob('*/*/*/rollout-*-' + thread + '.jsonl'):
        if sessions not in path.resolve().parents or not path.is_file():
            continue
        with path.open('rb') as stream:
            record = json.loads(stream.readline(2 * 1024 * 1024))
        meta = record.get('payload') or {}
        if record.get('type') == 'session_meta' and meta.get('id') == thread:
            return _directory(meta.get('cwd'))
    return None


def _provider(url):
    # Neither unrecognized hostnames nor any portion of the URL leave this function.
    if '://' in url:
        host = urlsplit(url).hostname
    else:
        match = re.fullmatch(r'(?:[^/@:]+@)?([^/:]+):.+', url)
        host = match[1].lower() if match else None
    return _HOSTS.get(host, 'Git')


def _repository(cwd):
    # Restrict Git to local reads even for partial clones. Do not inherit GIT_DIR or
    # worktree overrides from the controller. Bound total wait across all commands.
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(Path.home()), 'LC_ALL': 'C',
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
           'GIT_TERMINAL_PROMPT': '0', 'GIT_OPTIONAL_LOCKS': '0',
           'GIT_NO_LAZY_FETCH': '1', 'GIT_ALLOW_PROTOCOL': ''}
    deadline = time.monotonic()+.4

    def git(*args, optional=False):
        remaining = deadline-time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        out = subprocess.run(['/usr/bin/git', '-c', 'core.fsmonitor=false', *args],
                             cwd=cwd, env=env, timeout=remaining, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if out.returncode == 1 and optional:
            return ''
        out.check_returncode()
        return out.stdout.decode('utf-8', 'replace').rstrip('\n')

    root = Path(git('rev-parse', '--show-toplevel')).resolve()
    if (root == root.parent or (root != cwd and (root == Path.home().resolve() or root not in cwd.parents))):
        return None
    remotes = {}
    for entry in git('config', '--local', '--null', '--get-regexp', r'^remote\..+\.url$', optional=True).split('\0'):
        key, _, url = entry.partition('\n')
        if url.strip():
            remotes.setdefault(key[7:-4], _provider(url))
    if not remotes:
        return None
    provider = remotes.get('origin', next(iter(remotes.values())))
    head = git('symbolic-ref', '--quiet', 'HEAD', optional=True)
    branch = head.removeprefix('refs/heads/')
    current = branch or 'HEAD · ' + git('rev-parse', '--verify', 'HEAD')[:8]
    names = {branch: False} if branch else {}  # An unborn branch has no ref yet.
    prefixes = tuple('refs/remotes/'+name+'/' for name in sorted(remotes, key=len, reverse=True))
    refs = git('for-each-ref', '--format=%(refname)%09%(symref)', 'refs/heads', 'refs/remotes')
    for line in refs.splitlines():
        ref, _, alias = line.partition('\t')
        if alias:
            continue
        if ref.startswith('refs/heads/'):
            names[ref[len('refs/heads/'):]] = False
        else:
            for prefix in prefixes:
                if ref.startswith(prefix):
                    short = ref[len(prefix):]
                    if short and short != 'HEAD':
                        names.setdefault(short, True)
                    break
    # Dict insertion order puts current first, then local refs, then remote-only refs.
    branches = [dict(name=name, current=name == branch, remote=names[name])
                for name in list(names)[:_LIMIT]]
    return dict(repo=root.name, host=provider, current=current, branches=branches, total=len(names))


class BranchReader:
    """Short per-thread cache including misses, for use on the private UI feed."""
    def __init__(self, home: Path):
        self.home = Path(home).expanduser().resolve()
        self._thread = self._data = None
        self._until = 0

    def snapshot(self, thread_id: str) -> dict | None:
        if not isinstance(thread_id, str) or not _THREAD.fullmatch(thread_id):
            return None
        if thread_id != self._thread or time.monotonic() >= self._until:
            try:
                cwd = _thread_directory(self.home, thread_id)
                self._data = _repository(cwd) if cwd else None
            except (OSError, sqlite3.Error, subprocess.SubprocessError, ValueError, RuntimeError,
                    AttributeError, TypeError, RecursionError):
                self._data = None
            self._thread = thread_id
            self._until = time.monotonic()+5
        return deepcopy(self._data)
