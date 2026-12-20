"""Read one local Codex rollout, retaining only the fields used by the panel."""
from __future__ import annotations

import json
import os
import re
import shlex
import sqlite3
import stat
from collections import OrderedDict, deque
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from threading import Lock
from urllib.parse import quote, unquote

from attribution import PanelLabel


_ID = re.compile(r'[\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12}')
_MAX_LINE = 2 * 1024 * 1024
_SECRETS = re.compile(
    r'(?i)(?:\b(?:bearer\s+|sk-[a-z0-9_-]{10}|gh[pors]_|github_pat_|AKIA[A-Z0-9]{10})'
    r'|(?:password|passwd|secret|access[_-]?key|api[_-]?key|authorization|cookie|密码|密钥|口令|令牌|'
    r'token)\s*["\x27]?\s*(?:为|是|[:=])\s*\S|-----BEGIN .*PRIVATE KEY|https?://[^/\s]+@'
    r'|https?://(?:127\.0\.0\.1|localhost)(?=[:/]))'
)
_PANEL = re.compile(
    r'(?i)(?:请|现在|帮我|给我|麻烦|用|一下|打开|查看|显示|启动|下|吧|这个|当前|的|对话|右侧|'
    r'\s|[。！!，,]|[/\$]?context-panel|上下文|监控|面板|侧边栏|这段|本轮|刷新|更新|摘要|侧边|在|里|中|分组)+'
)
_SENSITIVE_FILE = re.compile(
    r'(?i)(?:^|/)(?:\.env(?:\..*)?|\.ssh|\.aws|auth\.json|credentials[^/]*|id_rsa|.*\.(?:key|pem))($|/)'
)


def _windows_path(value):
    """Normalize local drive paths before any filesystem call. Never probe a UNC host."""
    value = os.fspath(value).replace('\\', '/')
    if value.startswith('file:///'):
        value = unquote(value[8:]).replace('\\', '/')
    if value.startswith('//?/'):
        value = value[4:]
    if not re.fullmatch(r'[a-zA-Z]:/[^:\0\r\n]*', value):
        raise ValueError('Not a local drive path')
    return PureWindowsPath(value)


def local_path(value):
    """Reject network drives, device paths and reparse points in Windows metadata."""
    if os.name != 'nt':
        return Path(value)
    import ctypes
    path = Path(_windows_path(value))
    if os.path.isreserved(path) or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
        raise ValueError('Local filesystem required')
    path = Path(os.path.normpath(path))
    for item in (*reversed(path.parents), path):
        try:
            attrs = item.lstat().st_file_attributes
        except FileNotFoundError:
            break
        if attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError('Unexpected Windows reparse point')
    return path


def readonly_uri(path):
    # Python 3.14's Windows Path.as_uri imports the entire HTTP client stack.
    # Quote local filesystem bytes, never interpreting '#' or '?' as URI metadata.
    if isinstance(path, PureWindowsPath):
        drive_path = _windows_path(path).as_posix()
        return 'file:///' + quote(drive_path, safe='/:') + '?mode=ro'
    return path.as_uri() + '?mode=ro'


def rollout_paths(root, thread):
    if os.name != 'nt':
        yield from root.glob('*/*/*/rollout-*-' + thread + '.jsonl')
        return
    # Do not let a fallback glob descend into redirected Windows folders.
    dirs = [local_path(root)]
    for pattern in ('[0-9]'*4, '[0-9]'*2, '[0-9]'*2):
        dirs = [local_path(sub) for folder in dirs for sub in folder.glob(pattern)]
    for folder in dirs:
        for path in folder.glob('rollout-*-' + thread + '.jsonl'):
            yield local_path(path)


def _text(value, limit=180):
    if not isinstance(value, str):
        return ''
    value = value[:4096].strip()
    if not value or value.startswith(('<', '# AGENTS.md', '# Instructions', '[SYSTEM]')):
        return ''
    if _SECRETS.search(value):
        return ''
    # Drop fenced blocks, link destinations, pasted XML context and extra whitespace.
    value = re.split(r'\x60{3}|<[\w/-]+[>\s]', value, maxsplit=1)[0]
    value = re.sub(r'\[([^]]+)\]\([^)]+\)', r'\1', value)
    value = ' '.join(value.replace('**', '').split()).strip(' #')
    return value[:limit] + ('…' if len(value) > limit else '')


def _content(item):
    content = item.get('content', [])
    if isinstance(content, list):
        return ' '.join(part['text'] for part in content if isinstance(part, dict)
                        and part.get('type') in ('Text', 'text') and isinstance(part.get('text'), str))
    return ''


def _file(path):
    if isinstance(path, str) and path.startswith("file:///"):
        path = unquote(path[7:])
    if isinstance(path, str):
        path = path.replace('\\', '/')
    if not isinstance(path, str) or not path or len(path) > 1024 or _SENSITIVE_FILE.search(path):
        return ''
    if _SECRETS.search(path) or any(c in path for c in '\r\n\0'):
        return ''
    # Retain a parent directory to distinguish frequently repeated names such as SKILL.md.
    path = re.sub(r'^/?(?:[a-zA-Z]:/)?Users/[^/]+/', '', path, flags=re.I)
    return '/'.join(Path(path.lstrip('/')).parts[-2:])[-120:]


def _count(number, minimum=0):
    return isinstance(number, int) and not isinstance(number, bool) and number >= minimum


def _simple_reads(command, cwd):
    """Compound tool invocations often have no per-command read classification.

    Only accept literal paths to existing files. Never execute shell syntax or
    read file contents. Skip programs embedded in here-documents.
    """
    if os.name == 'nt':
        # Never stat a command argument from a Windows rollout (could be a UNC path).
        from attribution import command_paths
        for path in command_paths(dict(command=command, cwd=cwd)):
            yield _file(path)
        return
    if isinstance(cwd, str) and cwd.startswith("file:///"):
        cwd = unquote(cwd[7:])
    if not isinstance(command, str) or not isinstance(cwd, str) or not Path(cwd).is_absolute():
        return
    directory = Path(cwd)
    for line in command[:12000].split('<<', 1)[0].splitlines():
        if line.rstrip().endswith('\\'):
            break
        for chunk in re.split(r';|&&', line):
            if any(c in chunk for c in ('`', '$(', '||', '#', '>', '<')):
                continue
            try:
                args = shlex.split(chunk.split('|', 1)[0])
            except ValueError:
                continue
            if len(args) < 2 or any(c in chunk for c in ('*', '?', '$', '{', '}')):
                continue
            if args[0] == 'cd' and len(args) == 2 and not re.match(r'~[^/]',args[1]):
                directory = directory / Path(args[1]).expanduser()
                continue
            program = Path(args[0]).name
            if program not in ('cat', 'head', 'tail', 'sed', 'less', 'nl'):
                continue
            if program == 'sed' and not (len(args) == 4 and args[1] == '-n' and
                                         re.fullmatch(r'\d+(?:,\d+)?p', args[2])):
                continue
            for word in (args[-1:] if program == 'sed' else args[1:]):
                if word.startswith('-') or word.isdecimal() or re.match(r'~[^/]',word) or not _file(word):
                    continue
                try:
                    path = directory / Path(word).expanduser()
                    if '..' not in path.parts and Path.home() in path.parents and path.is_file():
                        yield _file(str(path))
                except (OSError, ValueError, RuntimeError):
                    continue


def _blank(note):
    return dict(model=None, used=None, capacity=None, compactions=None, updated=None,
                cached=None, trend=[],
                goals=[], files=[], decisions=[], done=[], todo=[], notes=[note])


def _timeline_goal(message):
    if not isinstance(message, str):
        return ''
    # The desktop attachment preamble includes local paths and is not the user's request.
    message = message.lstrip()
    if message.startswith('# Files mentioned by the user:'):
        request = re.search(r'(?m)^#{1,3}\s*My request:\s*', message)
        if not request:
            return ''
        message = message[request.end():]
    message = re.sub(r'^#{1,3}\s*My request:\s*', '', message)
    goal = _text(message)
    if re.search('context-panel|上下文', goal, re.I) and _PANEL.fullmatch(goal):
        return ''
    return goal


class _Timeline:
    """Bounded expanded-view history. Group by observed user messages, not inferred dependencies."""
    limits = {'goals': 12, 'done': 24, 'decisions': 16}

    def __init__(self):
        self.rows = {key: OrderedDict() for key in self.limits}
        self.parents = OrderedDict()
        self.current = self.latest = (0, '')
        self.latest_turn = ''
        self.plan_done = set()

    def event(self, timestamp, turn):
        self.at, self.when = '', None
        if isinstance(timestamp, str) and len(timestamp) <= 40 and 'T' in timestamp:
            try:
                at = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
                self.when = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
                self.at = timestamp
            except ValueError:
                pass
        self.turn = turn if isinstance(turn, str) and len(turn) <= 128 else ''
        fallback = (0, '') if self.turn and self.latest_turn else self.latest
        self.current = self.parents.get(self.turn, fallback)

    def add(self, key, text):
        if not text:
            return
        group, parent = self.current
        rows = self.rows[key]
        entry = dict(text=text, at=self.at)
        if key == 'decisions':
            entry['parent'] = parent
        # The legacy and structured event streams can mirror the same item.
        previous = rows.get((group, text))
        if not previous or (previous[0] is None and self.when):
            rows[group, text] = self.when, entry
        if len(rows) > self.limits[key]:
            rows.popitem(last=False)

    def user(self, message):
        goal = _timeline_goal(message)
        # A suppressed prompt must not attach later decisions to an earlier goal.
        if not goal or self.current[1] != goal:
            self.current = self.latest = (self.latest[0] + 1, goal)
            self.latest_turn = self.turn
        if self.turn:
            if self.current == self.latest:
                self.latest_turn = self.turn
            self.parents[self.turn] = self.current
            self.parents.move_to_end(self.turn)
            if len(self.parents) > self.limits['goals']:
                self.parents.popitem(last=False)
        self.add('goals', goal)

    def agent(self, message):
        # Use only explicit public statements, preserving their wording and tense.
        for sentence in re.split(r'[\n。！]|(?<=[?？])', message[:2400].split(chr(96) * 3)[0]):
            if re.search(r'如果|假如|预计|可能|计划|建议|假设|示例|[?？]', sentence):
                continue
            text = _text(sentence.strip(' \t-*'), 140)
            if re.match(r'^已完成工作(?:$|[、，：:])', text):
                continue
            if re.match(r'^(?:我(?:们)?|本次|这里|这版|新版|最终)?(?:决定|选用|采用|选择了|改用|确定使用|'
                        r'将使用|会用|会采用|会改成|会做成|决策[：:]|'
                        r'会把.*(?:放在|贴在|绑定|单列|分开|改为|拆成|合并|作为|设为|移到|固定|归到))', text):
                if not re.search(r'会用.*技能', text):
                    self.add('decisions', text)
            elif re.match(r'^(?:我(?:们)?|目前|现|新版|展开区)?(?:已经|已)(?:完成|写好|实现|修复|创建|验证|'
                          r'添加|更新|测试|检查|接入|生成|保存|确认|安装|配置|通过|加好|核实|做好)'
                          r'|^\d+\s*项测试(?:都|全部)?通过', text):
                self.add('done', text)

    def plan(self, done):
        for label in done:
            if label not in self.plan_done:
                self.add('done', PanelLabel('计划 · ' + label, 'Plan · ' + label))
        self.plan_done = set(done)

    def result(self):
        result = {}
        for key, rows in self.rows.items():
            # Preserve log positions for missing dates, and log order for ties.
            dated = iter(sorted((pair for pair in rows.values() if pair[0]), key=lambda pair: pair[0]))
            result[key] = [(next(dated)[1] if when else row).copy() for when, row in rows.values()]
        return result


class _Log:
    def __init__(self, identity, model, *, breakdown=False, count_from=0):
        self.identity = identity
        self.offset = 0
        self.count_from = count_from
        self.last_compaction = 0
        self.meter = None
        self.timeline = _Timeline() if breakdown else None
        if breakdown:
            from composition import Composition, local_counter
            self.meter = Composition(local_counter())
        self.model = model
        self.capacity = None
        self.trend = deque(maxlen=18)
        self._reset_usage()
        self.counts = [0, 0, 0]
        self.turns = deque(maxlen=4)
        self.plan_turn = None
        self.partial = False
        self._new_turn('')

    def _new_turn(self, goal):
        self.turns.append(dict(goals=[goal] if goal else [], files=[], decisions=[], done=[], todo=[]))

    def _add(self, key, text):
        if text:
            items = self.turns[-1][key]
            if text in items:
                items.remove(text)
            items.insert(0, text)
            del items[16:]

    def _user(self, message):
        if self.timeline:
            self.timeline.user(message)
        goal = _text(message)
        if not goal or goal in self.turns[-1]['goals']:
            return
        if re.search('context-panel|上下文', goal, re.I) and _PANEL.fullmatch(goal):
            return
        self._new_turn(goal)

    def _agent(self, message):
        if not isinstance(message, str):
            return
        if self.timeline:
            self.timeline.agent(message)
        # Only explicit statements in public responses. Never infer progress from tool prompts.
        for piece in re.split(r'[\n。！？]', message[:2400].split(chr(96) * 3)[0]):
            piece = _text(piece.strip(' \t-*'), 140)
            if not piece or re.search(r'如果|假如|预计|可能|计划|建议|假设|示例|[?？]', piece):
                continue
            if re.match(r'^(?:我(?:们)?|本次|这里|这版|最终)?(?:决定|选用|采用|选择了|改用|确定使用|将使用|会用|决策[：:])', piece):
                self._add('decisions', piece)
            elif re.match(r'^(?:我(?:们)?|目前|现)?(?:已经|已)(?:完成|写好|实现|修复|创建|验证|添加|更新|测试|检查|接入|生成|保存|确认|安装|配置|通过)', piece):
                self._add('done', piece)

    def _plan(self, steps):
        if not isinstance(steps, list):
            return
        done, todo = [], []
        for step in steps[:32]:
            if isinstance(step, dict):
                label, status = _text(step.get('step')), step.get('status')
                if label and status in ('completed', 'pending', 'in_progress', 'inProgress'):
                    (done if status == 'completed' else todo).append(label)
        if done or todo or not steps:
            if self.timeline:
                self.timeline.plan(done)
            self.plan_turn = self.turns[-1]
            self.plan_turn['todo'] = list(dict.fromkeys(todo))[:12]
            for label in reversed(done):
                self._add('done', label)

    def _command(self, item):
        if item.get('exit_code') != 0 or item.get('status', 'completed') != 'completed':
            return
        for parsed in item.get('parsed_cmd') or []:
            if isinstance(parsed, dict) and parsed.get('type') == 'read':
                self._add('files', _file(parsed.get('path') or parsed.get('name')))
            elif isinstance(parsed, dict) and parsed.get('type') == 'unknown':
                for filename in _simple_reads(parsed.get('cmd'), item.get('cwd')):
                    self._add('files', filename)

    def _patch(self, item):
        if item.get('status') != 'completed' and item.get('success') is not True:
            return
        changes = item.get('changes') or {}
        if isinstance(changes, (dict, list)):
            for change in changes:
                name = _file(change.get('path') if isinstance(change, dict) else change)
                if name:
                    text = PanelLabel('已修改 ' + name, 'Modified ' + name)
                    self._add('done', text)
                    if self.timeline and item.get('success') is not False and item.get('status', 'completed') == 'completed':
                        detail = changes[change] if isinstance(changes, dict) else change
                        kind = detail.get('kind', detail.get('type')) if isinstance(detail, dict) else None
                        if isinstance(kind, dict):
                            kind = kind.get('type')
                        kind = str(kind).lower()
                        if kind == 'add':
                            text = PanelLabel('已新增 ' + name, 'Added ' + name)
                        elif kind == 'delete':
                            text = PanelLabel('已删除 ' + name, 'Deleted ' + name)
                        self.timeline.add('done', text)

    def _item(self, item):
        kind = item.get('type')
        if kind == 'UserMessage':
            self._user(_content(item))
        elif kind == 'AgentMessage' and item.get('phase') in ('commentary', 'final_answer'):
            self._agent(_content(item))
        elif kind == 'CommandExecution':
            self._command(item)
        elif kind == 'FileChange':
            self._patch(item)
        elif kind in ('PlanUpdate', 'Plan'):
            self._plan(item.get('plan'))
        elif kind == 'ContextCompaction':
            self._compaction(2)

    def _compaction(self, source, history=None):
        # Replacement and notification can describe the same compaction, in either order.
        previous = max(self.counts)
        self.counts[source] += 1
        if source == 0 or max(self.counts) > previous:
            self.last_compaction = self.offset
            self._unpaired = None
            if self.meter and self.offset >= self.count_from:
                self.meter.reset(history)

    def _reset_usage(self):
        self.used = self.cached = self.updated = self._unpaired = None
        self.trend.clear()

    def _usage(self, usage, timestamp, source):
        if not isinstance(usage, dict) or not _count(usage.get('input_tokens')):
            return
        used = usage['input_tokens']
        cached = usage.get('cached_input_tokens')
        if not _count(cached) or cached > used:
            cached = None
        # Modern rollouts report a request twice, sometimes across separate file
        # reads. Pair opposite sources once; two distinct calls may be the same size.
        paired = (self._unpaired and self._unpaired != source and used == self.used
                  and (cached is None or self.cached is None or cached == self.cached))
        if not paired:
            self.trend.append(used)
            if self.meter and self.offset >= self.count_from:
                self.meter.checkpoint(used)
        self._unpaired = None if paired else source
        self.used = used
        self.cached = self.cached if paired and cached is None else cached
        self.updated = timestamp if isinstance(timestamp, str) else None

    def ingest(self, row):
        typ, data, timestamp = row.get('type'), row.get('payload'), row.get('timestamp')
        if not isinstance(data, dict):
            return
        kind = data.get('type')
        if self.timeline and typ in ('event_msg', 'response_item'):
            self.timeline.event(timestamp, data.get('turn_id'))
        if self.meter and self.offset >= self.count_from:
            self.meter.ingest(typ, data)
        if typ == 'compacted':
            self._compaction(0, data.get('replacement_history'))
        elif typ in ('turn_context', 'token_usage_record'):
            if isinstance(data.get('model'), str):
                if self.model is not None and self.model != data['model']:
                    self._reset_usage()
                self.model = data['model']
            if typ == 'token_usage_record':
                self._usage(data.get('usage'), timestamp, 'record')
        elif typ == 'response_item' and kind == 'function_call' and data.get('name') == 'update_plan':
            args = data.get('arguments')
            if isinstance(args, str):
                args = json.loads(args)
            if isinstance(args, dict):
                self._plan(args.get('plan'))
        elif typ == 'event_msg':
            if kind in ('task_started', 'token_count'):
                if kind == 'task_started':
                    self._unpaired = None
                info = (data.get('info') if kind == 'token_count' else data) or {}
                if _count(info.get('model_context_window'), 1):
                    if self.capacity and info['model_context_window'] != self.capacity:
                        self._reset_usage()
                    self.capacity = info['model_context_window']
                self._usage(info.get('last_token_usage'), timestamp, 'event')
            elif kind == 'item_completed':
                self._item(data.get('item') or {})
            elif kind == 'user_message':
                self._user(data.get('message'))
            elif kind == 'agent_message' and data.get('phase') in ('commentary', 'final_answer', None):
                self._agent(data.get('message'))
            elif kind == 'exec_command_end':
                self._command(data)
            elif kind == 'patch_apply_end':
                self._patch(data)
            elif kind == 'plan_update':
                self._plan(data.get('plan'))
            elif kind == 'context_compacted':
                self._compaction(1)

    def refresh(self, fh):
        fh.seek(self.offset)
        while True:
            line = fh.readline(_MAX_LINE)
            if not line:
                break
            large = not line.endswith(b'\n') and len(line) == _MAX_LINE
            if large:
                # Compaction records can contain many megabytes of replacement history.
                is_compaction = re.match(rb'^\{\s*(?:"timestamp"\s*:\s*"[^"]*"\s*,\s*)?"type"\s*:\s*"compacted"', line)
                while line and not line.endswith(b'\n'):
                    line = fh.readline(_MAX_LINE)
                if not line:
                    break
                if is_compaction:
                    self._compaction(0)
                else:
                    self.partial = True
            elif not line.endswith(b'\n'):
                break  # A writer may still be appending this JSONL record.
            else:
                try:
                    self.ingest(json.loads(line))
                except (ValueError, TypeError, AttributeError, RecursionError):
                    self.partial = True
            self.offset = fh.tell()

    def result(self, *, breakdown=False):
        # A single compaction may appear as both an event and a persisted replacement.
        out = dict(model=self.model, used=self.used, capacity=self.capacity,
                   cached=self.cached, trend=list(self.trend),
                   updated=self.updated, compactions=max(self.counts) if self.offset else None,
                   todo=self.plan_turn['todo'][:] if any(t is self.plan_turn for t in self.turns) else [],
                   notes=[])
        if breakdown:
            parts = self.meter.result if self.meter and self.used else None
            out['composition'] = parts.copy() if parts and sum(parts.values()) == self.used else None
            if out['composition']:
                out['fileParts'], out['toolParts'] = self.meter.ranked_parts()
            if out['composition'] and self.meter.other_parts:
                out['otherParts'] = self.meter.other_parts.copy()
                out['otherFlags'] = list(self.meter.other_flags)
        for key, n in (('goals', 3), ('files', 14), ('decisions', 6), ('done', 10)):
            out[key] = list(dict.fromkeys(x for t in reversed(self.turns) for x in t[key]))[:n]
        if breakdown and self.timeline:
            out['timeline'] = self.timeline.result()
        if self.used is None or self.capacity is None:
            out['notes'].append('等待会话记录上下文用量')
        if self.partial:
            out['notes'].append('已跳过过大或损坏的记录，部分信息可能不完整')
        return out


class SessionReader:
    """Bounded, append-only cache for explicitly selected sessions."""
    def __init__(self, codex_home: Path):
        self.home = local_path(Path(codex_home).expanduser()).resolve()
        self._logs = OrderedDict()
        self._lock = Lock()

    def _locate(self, thread_id):
        root = self.home / 'sessions'
        db = local_path(self.home / 'state_5.sqlite')
        if db.is_file():
            try:
                with closing(sqlite3.connect(readonly_uri(db), uri=True, timeout=.15)) as conn:
                    row = conn.execute('SELECT rollout_path, model FROM threads WHERE id = ?', (thread_id,)).fetchone()
                if row and row[0]:
                    return local_path(row[0]), row[1]
            except sqlite3.Error:
                pass
        for path in rollout_paths(root, thread_id):
            return path, None
        return None, None

    def snapshot(self, thread_id: str, *, breakdown=False) -> dict:
        if not isinstance(thread_id, str) or not _ID.fullmatch(thread_id):
            return _blank('无效的会话编号')
        with self._lock:
            try:
                path, model = self._locate(thread_id)
                if not path:
                    return _blank('尚未找到这段对话的本地记录')
                path = path.resolve()
                if ((self.home / 'sessions') not in path.parents or
                        not path.name.endswith('-' + thread_id + '.jsonl') or not path.is_file()):
                    return _blank('此对话暂无可用的本地记录')
                with path.open('rb') as stream:
                    stat = os.fstat(stream.fileno())
                    identity = (stat.st_dev, stat.st_ino)
                    log = self._logs.pop(thread_id, None)
                    if log is None or log.identity != identity or log.offset > stat.st_size:
                        log = _Log(identity, model, breakdown=breakdown)
                    elif breakdown and log.meter is None:
                        # Backfill on first expansion. Skip tokenization of superseded windows.
                        log = _Log(identity, model, breakdown=True, count_from=log.last_compaction)
                    log.refresh(stream)
                    self._logs[thread_id] = log
                    while len(self._logs) > 4:
                        self._logs.popitem(last=False)
                    return log.result(breakdown=breakdown)
            except (OSError, RuntimeError, ValueError):
                return _blank('暂时无法读取本地会话记录')
