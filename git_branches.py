"""Read only locally available Git refs for a single selected Codex thread."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
from urllib.parse import unquote, urlsplit

from session_data import local_path, readonly_uri, rollout_paths


_THREAD = re.compile(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')
_LIMIT = 12
_OID = re.compile(r'(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})')
_REMOTE = re.compile(r'^\[\s*remote(?:\s+"([^"]+)"|\.([^\]]+))\s*\]', re.I)
_HOSTS = {'github.com': 'GitHub', 'ssh.github.com': 'GitHub', 'gitlab.com': 'GitLab',
          'bitbucket.org': 'Bitbucket', 'gitee.com': 'Gitee', 'codeberg.org': 'Codeberg',
          'gitcode.com': 'GitCode', 'dev.azure.com': 'Azure DevOps'}


def _directory(value):
    if not isinstance(value, str):
        return None
    if os.name != 'nt' and value.startswith('file:///'):
        value = unquote(urlsplit(value).path)
    path = local_path(value)
    if path.is_absolute() and path.is_dir():
        return path.resolve()
    return None


def _thread_directory(home, thread):
    db = local_path(home / 'state_5.sqlite')
    if db.is_file():
        try:
            with closing(sqlite3.connect(readonly_uri(db), uri=True, timeout=.05)) as conn:
                row = conn.execute('SELECT cwd FROM threads WHERE id=?', (thread,)).fetchone()
            if row and row[0]:
                return _directory(row[0])
        except sqlite3.Error:
            pass
    # Some older indexes have no cwd. Never infer it from recent activity or a tool's cd.
    sessions = home / 'sessions'
    for path in rollout_paths(sessions, thread):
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


def _read(path, limit=4096):
    # Never follow a metadata symlink or block on a FIFO in a checked-out project.
    if os.name == 'nt':
        path = local_path(path)
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError('Unsupported Git metadata')
        fd = os.open(path, os.O_RDONLY | os.O_BINARY)
    else:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError('Unsupported Git metadata')
        return stream.read(limit).decode('utf-8', 'replace').rstrip('\r\n')


def _git_dirs(root):
    marker = local_path(root / '.git')
    if marker.is_symlink():
        raise ValueError('Unexpected Git symlink')
    if marker.is_dir():
        return marker, marker
    # A linked worktree has a private HEAD and shares config and refs with its parent.
    pointer = _read(marker)
    if not pointer.startswith('gitdir: '):
        raise ValueError('Invalid Git pointer')
    private = local_path(root / pointer.removeprefix('gitdir: ')).resolve()
    if not local_path(private / 'commondir').exists():
        return private, private  # Submodule or separate Git directory.
    common = local_path(private / _read(private / 'commondir')).resolve()
    if local_path(private / _read(private / 'gitdir')).resolve() != marker:
        raise ValueError('Unrelated worktree')
    return private, common


def _remotes(common):
    # Read only local section names and URL providers. Ignore include files, helpers
    # and global config. No full URL, user name or private host is returned.
    result = {}
    name = None
    for line in _read(common / 'config', 1024 * 1024).splitlines():
        line = line.strip()
        if line.startswith('['):
            match = _REMOTE.match(line)
            name = (match[1] or match[2]) if match else None
        elif name:
            key, _, value = line.partition('=')
            url = value.strip().strip('"')
            if key.strip().lower() == 'url' and url:
                result.setdefault(name, _provider(url))
    return result


def _valid_name(name):
    return (name and name.isprintable() and not name.endswith('.') and '..' not in name
            and '@{' not in name and not re.search(r'[\s~^:?*\[\\]', name)
            and all(part and not part.startswith('.') and not part.endswith('.lock')
                    for part in name.split('/')))


def _refs(common, deadline):
    refs = set()
    packed = local_path(common / 'packed-refs')
    if packed.exists():
        for line in _read(packed, 8 * 1024 * 1024).splitlines():
            if time.monotonic() > deadline:
                raise TimeoutError
            oid, _, ref = line.partition(' ')
            if (ref.startswith(('refs/heads/', 'refs/remotes/')) and _OID.fullmatch(oid)
                    and _valid_name(ref)):
                refs.add(ref)
    # Loose refs supersede packed refs. Omit symbolic aliases such as origin/HEAD.
    base = local_path(common / 'refs')
    if base.is_symlink():
        raise ValueError('Unexpected refs symlink')
    pending = [base / 'heads', base / 'remotes']
    while pending:
        folder = local_path(pending.pop())
        if folder.is_symlink() or not folder.is_dir():
            continue
        with os.scandir(folder) as entries:
            for item in entries:
                if time.monotonic() > deadline:
                    raise TimeoutError
                if not _valid_name(item.name):
                    continue
                if os.name == 'nt' and item.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                if item.is_dir(follow_symlinks=False):
                    pending.append(Path(item.path))
                elif item.is_file(follow_symlinks=False):
                    ref = Path(item.path).relative_to(common).as_posix()
                    if _OID.fullmatch(_read(item.path)):
                        refs.add(ref)
                    else:
                        refs.discard(ref)
    return sorted(refs)


def _repository(cwd):
    # Reading the standard files backend avoids launching the macOS Git shim, which
    # prompts to install developer tools on a fresh Mac. Never invoke a Git transport.
    deadline = time.monotonic()+.4
    root = next((p for p in (cwd, *cwd.parents) if local_path(p / '.git').exists()), None)
    if not root or root == root.parent or (root != cwd and root == Path.home().resolve()):
        return None
    private, common = _git_dirs(root)
    remotes = _remotes(common)
    if not remotes:
        return None
    provider = remotes.get('origin', next(iter(remotes.values())))
    head = _read(private / 'HEAD')
    branch = head.removeprefix('ref: refs/heads/')
    if branch != head and _valid_name(branch):
        current = branch
    elif _OID.fullmatch(head):
        branch = ''
        current = 'HEAD · ' + head[:8]
    else:
        return None
    names = {branch: False} if branch else {}  # An unborn branch has no ref yet.
    prefixes = tuple('refs/remotes/'+name+'/' for name in sorted(remotes, key=len, reverse=True))
    for ref in _refs(common, deadline):
        if time.monotonic() > deadline:
            raise TimeoutError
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
        self.home = local_path(Path(home).expanduser()).resolve()
        self._thread = self._data = None
        self._until = 0

    def snapshot(self, thread_id: str) -> dict | None:
        if not isinstance(thread_id, str) or not _THREAD.fullmatch(thread_id):
            return None
        if thread_id != self._thread or time.monotonic() >= self._until:
            try:
                cwd = _thread_directory(self.home, thread_id)
                self._data = _repository(cwd) if cwd else None
            except (OSError, sqlite3.Error, ValueError, RuntimeError,
                    AttributeError, TypeError, RecursionError):
                self._data = None
            self._thread = thread_id
            self._until = time.monotonic()+5
        return deepcopy(self._data)
