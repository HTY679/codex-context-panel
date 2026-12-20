"""Per-input token attribution using tool metadata, never executing logged code."""
from __future__ import annotations

from collections import Counter, OrderedDict, deque
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shlex

from attribution import PanelLabel, argument_paths, command_paths, display_paths

_UNKNOWN_TOOL = PanelLabel('未匹配工具', 'Unmatched tool')
_UNKNOWN_FILE = PanelLabel('未识别文件', 'Unidentified file')
_WRAPPER = 'functions.exec'
_READERS = ('read_file', 'read_text_file', 'read_multiple_files')
_NAME = re.compile(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,175}')
# Only recognize a direct call at the beginning of an exec script. The payload
# can contain arbitrary source, comments, nested quotations or a pasted log.
_DIRECT = re.compile(
    r'^\s*(?://[ \t]*@exec:[^\n]*\n\s*)?(?:(?:var|let|const)\s+\w+\s*=\s*)?'
    r'(?:(?:text|image|audio|generatedImage|notify)\s*\(\s*)?\(*\s*await\s+'
    r'tools\.([a-zA-Z_]\w{0,144})\s*\('
)


def _name(raw):
    if not isinstance(raw, str) or not _NAME.fullmatch(raw) or re.search(
            r'(?i)(?:^|[._])(?:sk-|gh[pors]_|github_pat_|AKIA[A-Z0-9]{10})',raw):
        return _UNKNOWN_TOOL
    return raw


def _tool(data, args):
    name = _name(data.get('name'))
    namespace = data.get('namespace')
    if name in ('exec', _WRAPPER) and data.get('type') == 'custom_tool_call' and namespace in (None, '', 'functions'):
        match = _DIRECT.match(args)
        if match and not re.search(r'\btools\.\w+\s*\(',args[match.end():]):
            return _name(match[1])
        return _WRAPPER
    if isinstance(namespace, str) and namespace and namespace!='functions' and name!=_UNKNOWN_TOOL:
        name=_name(namespace+'.'+name)
    return name


def _key(value):
    return value if isinstance(value,str) and 0<len(value)<=256 else None


def _signature(text):
    stripped=text.strip()
    return len(stripped),hash(stripped)


def _body(text):
    if text.lstrip().startswith('{'):
        try:
            obj=json.loads(text)
            if isinstance(obj,dict) and isinstance(obj.get('output'),str) and (
                    'chunk_id' in obj or 'exit_code' in obj):
                return obj['output'],obj.get('exit_code')
        except (ValueError, RecursionError):
            pass
    return text,None


def _line_plan(command, n):
    """One stream per path. At most one unconstrained cat plus numeric head/tail slices."""
    if isinstance(command,list) and command:
        command=command[-1] if len(command)>=3 and command[-2] in ('-c','-lc') else ''
    if not isinstance(command,str) or len(command)>12000 or n<2:
        return ()
    lengths=[]
    for chunk in re.split(r';|&&|\n',command):
        if not chunk.strip():
            continue
        try:
            stages=[shlex.split(s) for s in chunk.split('|')]
        except ValueError:
            return ()
        if not all(stages) or len(stages)>2:
            return ()
        start=stages[0]
        if Path(start[0]).name=='cd' and len(stages)==1:
            continue
        if len(stages)==2 and (Path(start[0]).name!='cat' or len(start)!=2):
            return ()
        args=stages[-1]
        tool=Path(args[0]).name
        if len(stages)==1 and tool=='cat' and len(args)==2:
            lengths.append(None)
        elif tool in ('head','tail'):
            flags=args[1:-1] if len(stages)==1 else args[1:]
            match=re.fullmatch(r'-(?:n\s*)?([1-9]\d{0,5})',' '.join(flags))
            if not match:
                return ()
            lengths.append(int(match[1]))
        else:
            return ()
    return tuple(lengths) if len(lengths)==n and lengths.count(None)<=1 else ()


def _split(body,paths,plan):
    """Use explicit file headers first, then only a consistent bounded line plan."""
    if len(paths)<2 or 'tokens truncated' in body or len(paths)>128:
        return []
    headers=list(re.finditer(r'(?m)^==> (.+?) <==\r?\n',body))
    if not headers:
        # Some filesystem tools return "path:\ncontents" sections in request order.
        expected={Path(path).name for path in paths}
        headers=[m for m in re.finditer(r'(?m)^([^\r\n]{1,1024}):\r?\n',body)
                 if Path(m[1]).name in expected]
    if headers:
        if len(headers)!=len(paths) or headers[0].start()!=0:
            return []
        if any(Path(h[1]).name!=Path(path).name for h,path in zip(headers,paths)):
            return []
        starts=[h.start() for h in headers]+[len(body)]
        return [body[i:j] for i,j in zip(starts,starts[1:])]
    if not plan or not body.endswith('\n'):
        return []
    remaining=body.count('\n')-sum(n or 0 for n in plan)
    if (None in plan and remaining<=0) or (None not in plan and remaining!=0):
        return []
    result=[]
    start=0
    for length in plan:
        end=start
        for _ in range(length or remaining):
            end=body.index('\n',end)+1
        result.append(body[start:end])
        start=end
    return result


def _allocate(weights, total):
    """Integer proportions with deterministic largest-remainder rounding."""
    denom=sum(weights)
    if not denom:
        return []
    if denom==total:
        return weights
    pairs=[divmod(n*total,denom) for n in weights]
    counts=[n for n,_ in pairs]
    for i in sorted(range(len(counts)),key=lambda k:-pairs[k][1])[:total-sum(counts)]:
        counts[i]+=1
    return counts


def _rank(counter,budget):
    if not budget:
        return []
    labels=sorted(k for k,v in counter.items() if v>0)
    if not labels:
        return [dict(name=PanelLabel('未细分', 'Unattributed'),tokens=budget)]
    shares=_allocate([counter[label] for label in labels],budget)
    pairs=sorted(zip(labels,shares),key=lambda item:(-item[1],item[0]))
    return [dict(name=name,tokens=n) for name,n in pairs if n]


def rank_details(files, tools, totals):
    names=display_paths(list(dict.fromkeys(p for paths in files for p in paths)))
    counts=Counter()
    for paths,size in files.items():
        labels=list(dict.fromkeys(names.get(p,_UNKNOWN_FILE) for p in paths))
        if not labels:
            label=_UNKNOWN_FILE
        elif len(labels)==1:
            label=labels[0]
        else:
            zh='合并读取 · '+'、'.join(labels[:4])
            en='Combined read · '+', '.join(getattr(s, 'english', s) for s in labels[:4])
            if len(labels)>4:
                zh+=f' 等 {len(labels)} 个文件'
                en+=f', … ({len(labels)} files)'
            label=PanelLabel(zh, en)
        counts[label]+=size
    return _rank(counts,totals['files']), _rank(tools,totals['tools'])


@dataclass
class _Call:
    name:str
    size:int
    paths:tuple=()
    direct:bool=False
    patch:bool=False
    shell:bool=False
    plan:tuple=()


@dataclass
class _Read:
    owner:str | None
    signature:tuple
    paths:tuple | None
    plan:tuple


class DetailCounts:
    """Bounded in-flight calls. Counters contain names and totals but no raw results."""
    def __init__(self,count):
        self.count=count
        self.files=Counter()
        self.tools=Counter()
        self.calls=OrderedDict()
        self.reads=deque(maxlen=64)

    def snapshot(self):
        return self.files.copy(),self.tools.copy()

    def call(self,data,args,size):
        name=_tool(data,args)
        self.tools[name]+=size
        key=_key(data.get('call_id'))
        if key:
            leaf=name.split('.')[-1].split('__')[-1]
            direct=leaf in _READERS
            paths=tuple(argument_paths(args)) if direct else ()
            call=_Call(name,size,paths,direct)
            if leaf in ('exec_command','shell_command','shell') and len(args)<65536:
                try:
                    spec=json.loads(args)
                except (ValueError,RecursionError):
                    spec=None
                if isinstance(spec,dict):
                    cmd=spec.get('cmd') or spec.get('command')
                    cwd=spec.get('workdir') or spec.get('cwd')
                    call.paths=tuple(command_paths(dict(command=cmd,cwd=cwd)))
                    call.shell=bool(call.paths)
                    call.plan=_line_plan(cmd,len(call.paths))
            self.calls[key]=call
            if len(self.calls)>128:
                self.calls.popitem(last=False)

    def _wrapper(self):
        pending=[key for key,c in self.calls.items() if c.name in (_WRAPPER,'exec_command','apply_patch')]
        return pending[0] if len(pending)==1 else None

    def patch(self):
        key=self._wrapper()
        if key:
            self.calls[key].patch=True

    def command(self,item,known_read):
        text=item.get('aggregated_output')
        if not isinstance(text,str) or not text.strip():
            return
        key=_key(item.get('call_id')) or _key(item.get('id'))
        owner=key if key in self.calls else self._wrapper()
        ok=item.get('exit_code')==0 and item.get('status','completed')=='completed'
        paths=tuple(command_paths(item)) if ok else ()
        # None means the command was not an unambiguous read. An empty tuple
        # means a read was confirmed but the path is missing.
        if known_read or paths:
            self.reads.append(_Read(owner,_signature(text),paths,_line_plan(item.get('command'),len(paths))))
        elif owner:
            self.reads.append(_Read(owner,_signature(text),None,()))

    def result(self,data,texts):
        key=_key(data.get('call_id'))
        call=self.calls.pop(key,None)
        name=call.name if call else _UNKNOWN_TOOL
        file_total=tool_total=0
        matched=False
        for text in texts:
            total=self.count(text)
            body,exit_code=_body(text)
            sig=_signature(body)
            record=next((r for r in self.reads if r.owner in (key,None) and r.signature==sig),None)
            if record:
                self.reads.remove(record)
                matched=True
            paths=call.paths if call and call.direct else (record.paths if record else None)
            plan=record.plan if record else ()
            if not record and call and call.shell and exit_code==0:
                paths,plan=call.paths,call.plan
            if (paths is None or exit_code not in (0,None) or data.get('is_error')
                    or data.get('status')=='failed'):
                tool_total+=total
                continue
            def measure(part):
                return self.count(part if body is text else json.dumps(part,ensure_ascii=False)[1:-1])
            size=total if body is text else min(total,measure(body))
            pieces=_split(body,paths,plan)
            shares=_allocate([measure(part) for part in pieces],size) if pieces else []
            if shares:
                for path,n in zip(paths,shares):
                    self.files[(path,)]+=n
            elif size:
                self.files[tuple(dict.fromkeys(paths))]+=size
            file_total+=size
            tool_total+=total-size
        if call and name==_WRAPPER and (matched != call.patch):
            resolved='exec_command' if matched else 'apply_patch'
            self.tools[name]-=call.size
            self.tools[resolved]+=call.size
            name=resolved
        self.tools[name]+=tool_total
        self.reads=deque((r for r in self.reads if r.owner not in (key,None)),maxlen=64)
        return file_total,tool_total
