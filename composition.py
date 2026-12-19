"""Estimate the visible parts of one model input. No transcript or file I/O beyond the rollout."""
from __future__ import annotations

import base64
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import shlex
import struct
import sys

from detail_counts import DetailCounts, rank_details


def _mergeable_ranks(vendor):
    """Read the release vocabulary, or the original text table in a source checkout."""
    packed = vendor / 'o200k_base.bin'
    if not packed.is_file():
        raw = (vendor / 'o200k_base.tiktoken').read_bytes()
        if hashlib.sha256(raw).hexdigest() != '446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d':
            raise ValueError('Unexpected o200k_base source')
        return {base64.b64decode(key): int(n) for key, n in (line.split() for line in raw.splitlines())}

    data = packed.read_bytes()
    if hashlib.sha256(data).hexdigest() != 'ef7abaae95ab35f158c131c787f2c643b19e74ffa90a34279a8b6c6846ccfff3':
        raise ValueError('Unexpected packed vocabulary')
    tokens = [bytes([b]) for b in data[:256]]
    # Reverse scripts/pack_vocab.py, padding each 24-bit reference to 32 bits.
    count = (len(data) - 256) // 3
    refs = bytearray(count * 4)
    for i in range(3):
        refs[i::4] = data[256 + i * count:256 + (i + 1) * count]
    for left, right in struct.iter_unpack('<II', refs):
        tokens.append(tokens[left] + tokens[right])
    return {token: rank for rank, token in enumerate(tokens)}


@lru_cache(maxsize=1)
def local_counter():
    """Load the pinned offline vocabulary only on first expansion, never download a cache."""
    vendor = Path(__file__).resolve().parent / 'vendor'
    sys.path.insert(0, str(vendor))
    try:
        from tiktoken import Encoding
        ranks = _mergeable_ranks(vendor)
        spec = json.loads((vendor / 'o200k_base.json').read_text())
        encoder = Encoding(**spec, mergeable_ranks=ranks)
    except (ImportError, OSError, ValueError, TypeError):
        return None  # The rest of the panel also works without the optional native wheel.
    finally:
        sys.path.pop(0)

    def count(text):
        # Bound the BPE cost of unusually long unbroken runs in tool results.
        return sum(len(encoder.encode_ordinary(text[i:i+8192])) for i in range(0, len(text), 8192))
    return count


def _texts(content):
    if isinstance(content, str):
        yield content
    elif isinstance(content, list):
        for part in content:
            if (isinstance(part, dict) and part.get('type') in ('text', 'Text', 'input_text', 'output_text')
                    and isinstance(part.get('text'), str)):
                yield part['text']


def _read_command(command):
    """Accept only whole read-only output streams. Do not evaluate shell fragments."""
    if isinstance(command, list) and all(isinstance(x, str) for x in command):
        if len(command) >= 3 and command[-2] in ('-c', '-lc'):
            command = command[-1]
        else:
            command = shlex.join(command)
    if not isinstance(command, str) or len(command) > 12000 or re.search(r'[<>$\x60#]|[|][|]', command):
        return False
    found = False
    for chunk in re.split(r';|&&|\n', command):
        if not chunk.strip():
            continue
        for pos, stage in enumerate(chunk.split('|')):
            try:
                args = shlex.split(stage)
            except ValueError:
                return False
            if not args:
                return False
            program = Path(args[0]).name
            if program == 'cd' and len(args) == 2 and '|' not in chunk:
                continue
            if program == 'sed':
                if not (len(args) >= (3 if pos else 4) and args[1] == '-n'
                        and re.fullmatch(r'\d+(?:,\d+)?p', args[2])):
                    return False
            elif program not in ('cat', 'head', 'tail', 'nl', 'less') or (not pos and len(args) < 2):
                return False
            found = True
    return found


def _file_command(item):
    if item.get('exit_code') != 0 or item.get('status', 'completed') != 'completed':
        return False
    parsed = item.get('parsed_cmd')
    if isinstance(parsed, list) and parsed:
        return all(isinstance(x, dict) and (x.get('type') == 'read' or
                   (x.get('type') == 'unknown' and _read_command(x.get('cmd')))) for x in parsed)
    return _read_command(item.get('command'))


def _reconcile(parts, used):
    if not used:
        return None
    total = sum(parts.values())
    if total > used:
        # Trimming or tokenizer differences can make the visible estimate exceed the window.
        # Constrain to the observed total, rounding the largest remainders first.
        scaled = {k: divmod(value * used, total) for k, value in parts.items()}
        parts = {k: q for k, (q, _) in scaled.items()}
        for key in sorted(parts, key=lambda k: -scaled[k][1])[:used-sum(parts.values())]:
            parts[key] += 1
    return dict(parts, other=used-sum(parts.values()))


def _context_group(text, role):
    """Recognize client-provided blocks. Only category totals leave the reader."""
    value = text.lstrip()
    if value.startswith(('<skill>', '<skills_instructions', '## Skills\n')):
        return 'skills'
    if value.startswith(('## Memory\n', '<memory_context', '<memory_summary')):
        return 'memory'
    if value.startswith(('<tools>', 'Deferred tool namespaces')):
        return 'definitions'
    if value.startswith(('# AGENTS.md', '# Instructions', '<user_instructions', '<environment_context',
                         '<app-context', '<permissions ', '<image ', '</image>', '<turn_aborted>')):
        return 'workspace'
    if value.startswith(('A previous model', 'Another language model began solving this problem')):
        return 'summary'
    if role in ('developer', 'system') or value.startswith('<collaboration_mode'):
        return 'instructions'
    return None


class Composition:
    """Track the input to each request. Retain counts, path keys and transient tool metadata."""
    def __init__(self, count):
        self.count = count
        self.reset()

    def reset(self, history=None):
        self.totals = dict(user=0, assistant=0, files=0, tools=0)
        self.boundary = self.result = None
        self.context = Counter()
        self.context_flags = set()
        self.other_parts = self.other_flags = None
        self.messages = {'user': Counter(), 'assistant': Counter()}
        self.details = DetailCounts(self.count)
        self.ranking = None
        if self.count and isinstance(history, list):
            for entry in history:
                if isinstance(entry, dict):
                    self._response(entry, retained=True)
            self.totals = self._current()
            self.messages = {'user': Counter(), 'assistant': Counter()}

    def _current(self):
        current = self.totals.copy()
        # Codex can mirror the same message in all three streams. Pick one per request.
        for role, options in self.messages.items():
            for source in ('item', 'legacy', 'response'):
                if source in options:
                    current[role] += options[source]
                    break
        return current

    def _before_output(self):
        if self.boundary is None:
            self.boundary = (self._current(), self.context.copy(), self.context_flags.copy(), self.details.snapshot())

    def checkpoint(self, used):
        if self.count:
            self.totals = self._current()
            parts, context, flags, self.ranking = self.boundary or (
                self.totals, self.context, self.context_flags, self.details.snapshot())
            self.result = _reconcile(parts, used)
            budget = self.result['other'] if self.result else 0
            # Estimate schema size from compact JSON. It can differ from the model's
            # internal encoding. Never add this estimate to the observed input total.
            details = _reconcile(dict(context), budget)
            self.other_parts = self.other_flags = None
            if details:
                details['unknown'] = details.pop('other')
                self.other_parts = {k:v for k,v in details.items() if v}
                self.other_flags = sorted(flags | ({'adjusted'} if sum(context.values()) > budget else set()))
            self.messages = {'user': Counter(), 'assistant': Counter()}
            self.boundary = None

    def _message(self, role, content, source, measured=None, phase=None, retained=False):
        if role not in self.messages or (role == 'assistant' and phase not in (None, 'commentary', 'final_answer')):
            return
        if role == 'assistant' and not retained:
            self._before_output()
        if type(measured) is int and measured >= 0:
            self.messages[role][source] += measured
            return
        for text in _texts(content):
            if role == 'user' and source == 'response':
                group = _context_group(text, role)
                if group:
                    self.context[group] += self.count(text)
                    continue
            self.messages[role][source] += self.count(text)

    def ranked_parts(self):
        if self.result and self.ranking:
            return rank_details(*self.ranking, self.result)
        return [], []

    def _command(self, item):
        self.details.command(item, _file_command(item))

    def _response(self, data, retained=False):
        kind = data.get('type')
        if kind in ('message', 'function_call_output', 'custom_tool_call_output'):
            content = data.get('content' if kind == 'message' else 'output')
            if isinstance(content, list) and any(isinstance(x, dict) and x.get('type') in
                    ('image', 'input_image', 'output_image') for x in content):
                self.context_flags.add('images')
        if kind == 'additional_tools' and isinstance(data.get('tools'), list) and data['tools']:
            schemas = json.dumps(data['tools'], ensure_ascii=False, separators=(',', ':'))
            self.context['definitions'] += self.count(schemas)
        elif kind == 'compaction':
            self.context_flags.add('compacted')
        elif kind == 'agent_message':
            for text in _texts(data.get('content')):
                self.context['agents'] += self.count(text)
        elif kind == 'message' and data.get('role') in ('developer', 'system'):
            for text in _texts(data.get('content')):
                self.context[_context_group(text, data['role'])] += self.count(text)
        elif kind == 'message':
            self._message(data.get('role'), data.get('content'), 'response',
                          phase=data.get('phase'), retained=retained)
        elif kind in ('function_call', 'custom_tool_call'):
            if not retained:
                self._before_output()
            name = data.get('name', '')
            if not isinstance(name, str):
                return
            args = data.get('arguments' if kind == 'function_call' else 'input', '')
            if isinstance(args, (dict, list)):
                args = json.dumps(args, ensure_ascii=False, separators=(',', ':'))
            if not isinstance(args, str):
                args = ''
            size = self.count(name) + self.count(args)
            self.totals['tools'] += size
            self.details.call(data, args, size)
        elif kind in ('function_call_output', 'custom_tool_call_output'):
            files, tools = self.details.result(data, _texts(data.get('output')))
            self.totals['files'] += files
            self.totals['tools'] += tools

    def ingest(self, typ, data):
        if not self.count:
            return
        if typ == 'response_item':
            self._response(data)
        elif typ == 'event_msg':
            kind = data.get('type')
            if kind == 'item_completed':
                item = data.get('item') or {}
                name = item.get('type')
                if name in ('UserMessage', 'AgentMessage'):
                    self._message('user' if name == 'UserMessage' else 'assistant', item.get('content'),
                                  'item', data.get('content_token_count'), item.get('phase'))
                elif name == 'FileChange':
                    self.details.patch()
                elif name == 'CommandExecution':
                    self._command(item)
            elif kind in ('user_message', 'agent_message'):
                self._message('user' if kind == 'user_message' else 'assistant',
                              data.get('message'), 'legacy', phase=data.get('phase'))
            elif kind == 'exec_command_end':
                self._command(data)
