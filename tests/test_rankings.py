"""Verify per-file and per-tool aggregation with deterministic single-character counts."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from session_data import SessionReader

TID = '00000000-0000-0000-0000-000000000011'


def record(kind, **fields):
    return dict(type=kind,payload=fields)


def call(key, name, args, namespace=None):
    return record('response_item',type='function_call',call_id=key,name=name,namespace=namespace,arguments=args)


def wrapper(key, code):
    return record('response_item',type='custom_tool_call',call_id=key,name='exec',input=code)


def output(key, text):
    return record('response_item',type='function_call_output',call_id=key,output=text)


def run(cmd, body):
    return record('event_msg',type='item_completed',item=dict(type='CommandExecution',id='nested',
        exit_code=0,command=['zsh','-lc',cmd],cwd='/Users/demo/demo-project',aggregated_output=body))


def usage(n=10000):
    return record('token_usage_record',usage={'input_tokens':n})


class RankingTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name)
        self.path=home/'sessions/2026/12/19'/('rollout-test-'+TID+'.jsonl')
        self.path.parent.mkdir(parents=True)
        self.reader=SessionReader(home)
        mask=patch('composition.local_counter',return_value=len)
        mask.start()
        self.addCleanup(mask.stop)

    def append(self, *events):
        with self.path.open('a') as stream:
            for e in events:
                stream.write(json.dumps(e)+'\n')

    def ranks(self):
        s=self.reader.snapshot(TID,breakdown=True)
        out=[]
        for field,key in [('fileParts','files'),('toolParts','tools')]:
            rows=s[field]
            entries={e['name']:e['tokens'] for e in rows}
            self.assertEqual(len(rows),len(entries))
            self.assertEqual(sum(entries.values()),s['composition'][key])
            self.assertEqual(list(entries.values()),sorted(entries.values(),reverse=True))
            self.assertTrue(all(x>0 for x in entries.values()))
            out.append(entries)
        return tuple(out)

    def test_sorted_repeated_reads_and_parallel_calls(self):
        a=json.dumps(dict(path='/Users/demo/repo/a/index.py'))
        b=json.dumps(dict(file_path='/Users/demo/repo/b/index.py'))
        self.append(call('a','read_file',a),call('b','read_file',b),usage(),
                    output('b','B'*4),output('a','A'*8),call('t','search','x','web'),usage())
        files,tools=self.ranks()
        self.assertEqual(files,{'a/index.py':8,'b/index.py':4})
        self.assertEqual(tools,{'read_file':2*len('read_file')+len(a)+len(b)})
        self.append(output('t','Y'*201),call('b2','read_file',b),usage(),output('b2','B'*6),usage())
        files,tools=self.ranks()
        self.assertEqual(list(files.items()),[('b/index.py',10),('a/index.py',8)])
        self.assertEqual(tools['web.search'],208)
        self.assertNotIn('/Users',str((files,tools)))
        self.assertNotIn('fileParts',self.reader.snapshot(TID))
        self.assertNotIn('toolParts',self.reader.snapshot(TID))

    def test_header_boundaries_line_slices_and_ambiguous_batches(self):
        body='aaa\nbb\nc\n12345\n'
        self.append(wrapper('a','via helper'),usage(),
                    run('cd x; cat alpha; head -1 beta; cat gamma | tail -1',body),
                    output('a',body),usage())
        files,tools=self.ranks()
        self.assertEqual(files,{'alpha':7,'beta':2,'gamma':6})
        self.assertEqual(tools,{'exec_command':len('execvia helper')})
        data='==> main.py <==\nabc\n==> ui.py <==\nzzz\n'
        self.append(wrapper('b','via helper'),usage(),run('head main.py ui.py',data),output('b',data),usage())
        files,_=self.ranks()
        self.assertEqual(files['main.py'],len('==> main.py <==\nabc\n'))
        self.assertEqual(files['ui.py'],len('==> ui.py <==\nzzz\n'))
        self.append(wrapper('c','via helper'),usage(),run('cat a b','zzzz'),output('c','zzzz'),usage())
        files,_=self.ranks()
        self.assertEqual(files['合并读取 · a、b'],4)

    def test_command_evidence_no_double_counting_and_mixed_result(self):
        body='a\nb\n'
        envelope=json.dumps(dict(chunk_id='abc',exit_code=0,output=body))
        program='text(await tools.exec_command({cmd:"cat a"}))'
        self.append(wrapper('a',program),usage(),run('cat a',body),output('a',envelope),usage())
        files,tools=self.ranks()
        self.assertEqual(files,{'a':6})
        self.assertEqual(tools,{'exec_command':len(program)+4+len(envelope)-6})
        self.append(wrapper('b','another'),usage(),run('cat b; make','abc'),output('b','abc'),usage())
        files,tools=self.ranks()
        self.assertEqual(files,{'a':6})
        self.assertEqual(tools['exec_command'],len(program)+4+len(envelope)-6+4+len('anotherabc'))

    def test_tool_resolver_no_execution_or_guesses_from_quoted_source(self):
        self.append(wrapper('t','text("await tools.delete_me()")'),usage(),output('t','xxx'),
                    wrapper('w','text(await tools.write_stdin({}))'),usage(),
                    run('make','done'),output('w','done'),output('orphan','unmatched'),usage())
        _,tools=self.ranks()
        self.assertEqual(set(tools),{'functions.exec','write_stdin','未匹配工具'})
        self.assertEqual(tools['未匹配工具'],9)

    def test_redaction_overflow_and_compaction(self):
        self.append(call('secret','read_file','{"path":"/Users/demo/.ssh/id_rsa"}'),usage(),
                    output('secret','x'*50),call('b','search','foo'),usage(),output('b','zzz'),usage(17))
        files,tools=self.ranks()
        self.assertEqual(set(files),{'敏感文件'})
        self.assertEqual(sum(files.values())+sum(tools.values()),17)
        self.append(record('compacted',replacement_history=[]),usage(500))
        self.assertEqual(self.ranks(),({},{}))
        self.append(call('new','read_text_file','{"path":"new.txt"}'),usage(),output('new','text'),usage())
        self.assertEqual(self.ranks()[0],{'new.txt':4})

    def test_explicit_file_headers_and_successful_shell_fallback(self):
        self.append(call('multi','read_multiple_files',dict(paths=['a.txt','b.txt'])),usage(),
                    output('multi','a.txt:\nabc\nb.txt:\nxy'),
                    call('ok','exec_command',dict(cmd='cat direct.txt')),usage(),
                    output('ok',json.dumps(dict(exit_code=0,output='hello'))),
                    call('err','exec_command',dict(cmd='cat failed.txt')),usage(),
                    output('err',json.dumps(dict(exit_code=1,output='error'))),usage())
        self.assertEqual(self.ranks()[0],{'a.txt':11,'b.txt':9,'direct.txt':5})


if __name__=='__main__':
    unittest.main()
