"""Derive file identities from recorded commands only, without shell or filesystem access."""
from __future__ import annotations

from collections import Counter
import json
import posixpath
import re
import shlex
from urllib.parse import unquote


class PanelLabel(str):
    """Keep generated labels distinct from literal log text in cached snapshots.

    Chinese remains the default string for JSON, grouping and allocation ties.
    """
    def __new__(cls, zh, en):
        label = super().__new__(cls, zh)
        label.english = en
        return label

    def __getnewargs__(self):
        return str(self), self.english


_SENSITIVE_LABEL = PanelLabel('敏感文件', 'Sensitive file')


def _path(value, cwd=''):
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise ValueError
    if value.startswith('file:///'):
        value = unquote(value[7:])
    # Canonicalize recorded drive paths lexically. Do not prepend a cwd to an
    # already absolute Windows argument or let shlex consume its backslashes.
    if re.match(r'^/?[A-Za-z]:[\\/]', value):
        value, cwd = value.lstrip('/').replace('\\', '/'), ''
    elif re.match(r'^[A-Za-z]:/', cwd):
        value = value.replace('\\', '/')
    if '://' in value or any(c in value for c in '\0\r\n') or re.match(r'~[^/]', value):
        raise ValueError
    if value == '~' or value.startswith('~/'):
        # Derive HOME from the recorded cwd only. Never consult a password database.
        home = re.match(r'^/(?:Users|home)/[^/]+', cwd)
        value = (home[0] if home else '~') + value[1:]
    elif cwd:
        value = posixpath.join(cwd, value)
    return posixpath.normpath(value)


def argument_paths(args: dict | str) -> list[str]:
    """Preserve path order and multiplicity. One ambiguous item invalidates the mapping."""
    try:
        if isinstance(args, str) and len(args) <= 65536:
            args = json.loads(args)
        if not isinstance(args, dict):
            return []
        cwd = args.get('cwd') or args.get('workdir')
        base = _path(cwd) if cwd else ''
        values = [args[k] for k in ('path', 'file_path', 'filePath', 'paths', 'file_paths') if k in args]
        if len(values) != 1:
            return []
        paths = values[0] if isinstance(values[0], list) else values
        return [_path(path, base) for path in paths]
    except (ValueError, RecursionError):
        return []


# A deliberately small grammar. Unsupported commands, redirections, shell
# expansion and mixed-output pipelines cannot be assigned to a particular file.
_FLAGS = {
    'cat': r'-[AbeEnstTuv]+',
    'less': r'-[FINRSXins]+',
    'head': r'-(?:[qv]+|[nc]?[+-]?\d+)|--(?:quiet|silent|verbose|(?:lines|bytes)=[+-]?\d+)',
    'tail': r'-(?:[qvr]+|[nc]?[+-]?\d+)|--(?:quiet|silent|verbose|(?:lines|bytes)=[+-]?\d+)',
    'nl': r'-(?:p|[bhf][atn]|[wi]\d+|v[+-]?\d+|n(?:ln|rn|rz)|s.)',
}
_NUMERIC = {'-n', '-c', '--lines', '--bytes'}


def _operands(program, args):
    if program == 'sed':
        if len(args) < 2 or args[0] != '-n' or not re.fullmatch(r'\d+(?:,\d+)?p', args[1]):
            raise ValueError
        return args[3:] if args[2:3] == ['--'] else args[2:]
    if program not in _FLAGS:
        raise ValueError
    i = 0
    while i < len(args) and args[i].startswith('-'):
        flag = args[i]
        i += 1
        if flag == '--':
            break
        if program in ('head', 'tail') and flag in _NUMERIC:
            if i >= len(args) or not re.fullmatch(r'[+-]?\d+', args[i]):
                raise ValueError
            i += 1
        elif program == 'nl' and flag in ('-b', '-h', '-f', '-w', '-v', '-i', '-n', '-s'):
            if i >= len(args):
                raise ValueError
            i += 1
        elif not re.fullmatch(_FLAGS[program], flag):
            raise ValueError
    return args[i:]


def _stages(command, windows=False):
    if isinstance(command, list) and command and all(isinstance(v, str) for v in command):
        if len(command) == 3 and posixpath.basename(command[0]) in ('sh', 'bash', 'zsh', 'dash') \
                and command[1] in ('-c', '-lc'):
            command = command[2]
        else:
            yield command, False
            return
    if not isinstance(command, str) or len(command) > 12000 or re.search(r'[<>$\x60#*?{}\[\]()\0]', command):
        raise ValueError
    for line in command.splitlines():
        if not line.strip():
            continue
        lexer = shlex.shlex(line, posix=True, punctuation_chars=';&|')
        lexer.whitespace_split = True
        lexer.commenters = ''
        if windows or re.search(r'[A-Za-z]:\\', line):
            # A PowerShell path separator is not a POSIX escape. Retain it so
            # privacy filters still recognize e.g. Users, .ssh and .env.
            lexer.escape = ''
        stage, connector = [], ''
        for token in lexer:
            if re.fullmatch('[;&|]+', token):
                if not stage or token not in (';', '&&', '|'):
                    raise ValueError
                yield stage, connector == '|'
                stage, connector = [], token
            else:
                stage.append(token)
        if stage:
            yield stage, connector == '|'
        elif connector != ';':
            raise ValueError


def _parse(command, cwd):
    # Only a complete, literal PowerShell read. Reject expansions, wildcards,
    # redirections and pipelines rather than attributing mixed output to a file.
    if isinstance(command, list) and len(command) >= 3 and all(isinstance(c, str) for c in command):
        shell = command[0].replace('\\', '/').split('/')[-1].lower().removesuffix('.exe')
        if (shell in ('powershell', 'pwsh') and command[-2].lower() in ('-command', '-c') and
                all(v.lower() in ('-noprofile', '-noninteractive', '-nologo') for v in command[1:-2])):
            command = command[-1]
    if isinstance(command, str) and re.match(r'(?i)^\s*get-content\s+', command):
        if len(command) > 12000 or re.search(r'[\x60$&;|<>*?#\[\]{},()\r\n]', command):
            raise ValueError
        match = re.fullmatch(
            r'''(?i)\s*get-content\s+(?:-raw\s+)?(?:-(?:literal)?path\s+)?'''
            r'''(?:"([^"]+)"|'([^']+)'|([^\s'"\-][^\s'"]*))'''
            r'''(?:\s+-(?:raw|(?:totalcount|first|tail|last)\s+\d+|encoding\s+[\w-]+))*\s*''', command)
        if not match:
            raise ValueError
        return [_path(next(v for v in match.groups() if v), cwd)], cwd
    paths = []
    previous_read = False
    for stage, piped in _stages(command, windows=bool(re.match(r'^[A-Za-z]:/', cwd))):
        program, args = posixpath.basename(stage[0]), stage[1:]
        if program == 'cd':
            if args[:1] == ['--']:
                args = args[1:]
            if piped or len(args) != 1 or args[0].startswith('-'):
                raise ValueError
            cwd = _path(args[0], cwd)
            previous_read = False
            continue
        operands = _operands(program, args)
        if piped:
            if operands or not previous_read:
                raise ValueError
        elif not operands or '-' in operands:
            raise ValueError
        paths.extend(_path(name, cwd) for name in operands)
        previous_read = True
    return paths, cwd


def command_paths(item: dict) -> list[str]:
    """Return lexical paths for the *entire* read stream, with no output splitting."""
    if not isinstance(item, dict) or item.get('exit_code', 0) != 0 or item.get('status', 'completed') != 'completed':
        return []
    try:
        cwd = _path(item['cwd']) if item.get('cwd') else ''
        parsed = item.get('parsed_cmd') or []
        if not isinstance(parsed, list) or any(not isinstance(p, dict) or p.get('type') not in
                                               ('read', 'unknown') for p in parsed):
            return []
        if item.get('command'):
            paths, _ = _parse(item['command'], cwd)
        else:
            paths = []
            for p in parsed:
                if p.get('cmd'):
                    found, cwd = _parse(p['cmd'], cwd)
                    paths.extend(found)
                elif p['type'] == 'read':
                    paths.append(_path(p.get('path') or p.get('name'), cwd))
                else:
                    return []
        # Structured absolute paths may resolve a missing working directory.
        if len(paths) == len(parsed):
            for i, p in enumerate(parsed):
                if p['type'] == 'read' and p.get('path') and not paths[i].startswith('/'):
                    full = _path(p['path'])
                    if full.startswith('/') and full.endswith('/'+paths[i]):
                        paths[i] = full
        return paths
    except ValueError:
        return []


_SENSITIVE = re.compile(
    r'(?i)(?:[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]|://|[@?]|'
    r'(?:^|/)(?:\.env(?:rc)?(?:\.[^/]*)?|\.ssh|\.aws|\.gnupg|\.netrc|\.npmrc|\.pypirc|\.git-credentials|'
    r'\.kube/config|\.docker/config\.json|auth\.json|credentials[^/]*|id_(?:rsa|ed25519|dsa|ecdsa)[^/]*|'
    r'[^/]*\.(?:key|pem|p12|pfx|kdbx|keychain))(?:/|$)|'
    r'(?:^|[./_-])(?:credentials?|passwords?|passwd|secrets?|cookies?|tokens?|api[_-]?key|access[_-]?key|'
    r'private[_-]?key|authorization|bearer)(?:$|[./_:=\s-])|密码|密钥|令牌|口令|'
    r'sk-[\w-]{10}|gh[pors]_|github_pat_|AKIA[A-Z0-9]{10}|[A-Za-z0-9_-]{40,})'
)


def display_paths(paths: list[str]) -> dict[str, str]:
    """Use the shortest distinguishing suffix, never the full local directory tree."""
    labels, choices = {}, {}
    for path in dict.fromkeys(p for p in paths if isinstance(p, str)):
        value = unquote(path).replace('\\', '/')
        if not value.strip() or _SENSITIVE.search(value):
            labels[path] = _SENSITIVE_LABEL
            continue
        parts = [p for p in value.split('/') if p not in ('', '.', '..', '~')]
        if parts and parts[0].endswith(':'):
            parts = parts[1:]
        if parts and parts[0].lower() in ('users', 'home'):
            parts = parts[2:]
        if not parts:
            labels[path] = _SENSITIVE_LABEL
            continue
        choices[path] = ['/'.join(parts[-n:]) for n in range(1, min(len(parts), 3)+1)]
    counts = Counter(label for names in choices.values() for label in names)
    for path, names in choices.items():
        label = next((n for n in names if counts[n] == 1), names[-1])
        labels[path] = label if len(label) <= 72 else '…'+label[-71:]
    # Shared directory tails (or clipped names) need disambiguation without
    # revealing additional parents. Keep the numbering stable across reordering.
    repeated = Counter(labels.values())
    serial = Counter()
    for path in sorted(choices):
        label = labels[path]
        if repeated[label] > 1 or label == _SENSITIVE_LABEL:
            serial[label] += 1
            labels[path] = f'{label} · {serial[label]}'
        elif label == _SENSITIVE_LABEL.english and _SENSITIVE_LABEL in repeated:
            labels[path] = PanelLabel(label, f'{label} · 1')
    return labels
