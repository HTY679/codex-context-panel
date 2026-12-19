"""Synthetic log tests. len as the tokenizer makes attribution independent of the wheel."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from composition import local_counter, _read_command
from session_data import SessionReader

THREAD = '00000000-0000-0000-0000-000000000001'


def event(kind, **fields):
    return dict(type='event_msg', payload=dict(type=kind, **fields))


def completed(kind, text, **fields):
    return event('item_completed', item=dict(type=kind, content=[dict(type='text', text=text)], **fields))


def response(kind, **fields):
    return dict(type='response_item', payload=dict(type=kind, **fields))


def message(role, text):
    return response('message', role=role, content=[dict(type='input_text', text=text)])


def usage(n):
    return dict(type='token_usage_record', payload=dict(usage=dict(input_tokens=n, cached_input_tokens=n//2)))


def duplicate(n):
    return event('token_count', info=dict(model_context_window=500, last_token_usage=dict(input_tokens=n)))


class CompositionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.log = self.home / 'sessions/2026/12/19' / ('rollout-test-' + THREAD + '.jsonl')
        self.log.parent.mkdir(parents=True)
        self.reader = SessionReader(self.home)
        mock = patch('composition.local_counter', return_value=len)
        self.mock = mock.start()
        self.addCleanup(mock.stop)

    def append(self, *rows):
        with self.log.open('a') as stream:
            for row in rows:
                stream.write(json.dumps(row) + '\n')

    def parts(self):
        snapshot = self.reader.snapshot(THREAD, breakdown=True)
        parts = snapshot['composition']
        if parts is not None:
            self.assertEqual(sum(parts.values()), snapshot['used'])
            self.assertEqual(set(parts), {'user','assistant','files','tools','other'})
            self.assertTrue(all(type(x) is int and x >= 0 for x in parts.values()))
        return parts

    def test_request_boundary_public_only_and_duplicates(self):
        answer = completed('AgentMessage','回答内容',phase='final_answer')
        answer['payload']['content_token_count'] = 7
        self.append(message('user','# AGENTS.md instructions: not a user prompt'),
                    message('developer','private'),message('user','abc'),completed('UserMessage','abc'),
                    event('user_message',message='abc'),completed('Reasoning','private'),
                    completed('AgentMessage','secret',phase='analysis'),
                    answer,message('assistant','回答内容'),usage(80),duplicate(80))
        self.assertNotIn('composition', self.reader.snapshot(THREAD))
        self.mock.assert_not_called()
        self.assertEqual(self.parts(),dict(user=3,assistant=0,files=0,tools=0,other=77))
        self.append(completed('UserMessage','hi'),usage(100),duplicate(100))
        parts=self.parts()
        self.assertEqual(parts,dict(user=5,assistant=7,files=0,tools=0,other=88))
        parts['user']=0
        self.assertEqual(self.parts()['user'],5)
        self.mock.assert_called_once()
        self.assertNotIn('composition', self.reader.snapshot(THREAD))

    def test_nested_commands_count_only_visible_file_returns_once(self):
        body='text of file'
        envelope=json.dumps(dict(chunk_id='x',exit_code=0,output=body,original_token_count=400000))
        self.append(event('user_message',message='go'),response('custom_tool_call',name='exec',input='cat',call_id='outer'),
                    usage(50),event('item_completed',item=dict(type='CommandExecution', id='inner',
                    exit_code=0, aggregated_output=body,parsed_cmd=[dict(type='unknown',cmd='cd src && cat x')])),
                    response('custom_tool_call_output',call_id='outer',output=[
                      dict(type='input_text',text=envelope),dict(type='input_image',image_url='ignore this'),
                      dict(type='input_text',text='abc')]),duplicate(50))
        self.assertEqual(self.parts(),dict(user=2,assistant=0,files=0,tools=0,other=48))
        self.append(usage(500))
        self.assertEqual(self.parts(),dict(user=2,assistant=0,files=len(body),
                          tools=7+len(envelope)-len(body)+3,other=500-2-7-len(envelope)-3))

    def test_direct_read_calls_unmatched_and_mixed_command(self):
        self.append(response('function_call',name='read_file',arguments='{}',call_id='a'),
                    usage(100),response('function_call_output',call_id='a',output='first'),
                    event('exec_command_end',exit_code=0,aggregated_output='discarded',parsed_cmd=[dict(type='read')]),
                    response('function_call_output',call_id='b',output='shown'),
                    event('exec_command_end',exit_code=0,aggregated_output='mixed',parsed_cmd=[
                        dict(type='unknown',cmd='cat a && run-tests')]),
                    response('function_call_output',call_id='c',output='mixed'),usage(130))
        self.assertEqual(self.parts(),dict(user=0,assistant=0,files=5,tools=21,other=104))

    def test_compaction_retained_history_duplicate_notice_and_expansion(self):
        retained=[message('user','abc')['payload'],message('developer','private')['payload'],
                  message('user','<environment_context>ignore')['payload'],message('assistant','done')['payload']]
        self.append(completed('UserMessage','forgotten'),usage(100),
                    dict(type='compacted',payload=dict(replacement_history=retained)),
                    duplicate(0),completed('ContextCompaction',''),usage(20))
        self.reader.snapshot(THREAD)
        self.assertEqual(self.parts(),dict(user=3,assistant=4,files=0,tools=0,other=13))
        self.append(event('context_compacted'),dict(type='compacted',payload=dict(replacement_history='X'*2200000)),
                    event('user_message',message='fresh'),usage(30))
        self.assertEqual(self.parts(),dict(user=5,assistant=0,files=0,tools=0,other=25))

    def test_legacy_and_budget(self):
        self.append(message('user','hi'),event('agent_message',message='ok'),duplicate(10))
        self.assertEqual(self.parts()['user'],2)
        self.append(duplicate(13))
        self.assertEqual(self.parts()['assistant'],2)
        self.append(duplicate(3))
        self.assertEqual(self.parts(), dict(user=2,assistant=1,files=0,tools=0,other=0))
        self.append(duplicate(0))
        self.assertIsNone(self.parts())

    def test_missing_counter_does_not_break_summary(self):
        self.mock.return_value=None
        self.append(completed('UserMessage','abc'),usage(8))
        self.assertIsNone(self.parts())
        self.assertEqual(self.reader.snapshot(THREAD)['used'],8)

    def test_other_is_private_bounded_and_follows_last_input(self):
        tools = [{'name':'private-tool','type':'function'}]
        schemas = len(json.dumps(tools, separators=(',',':')))
        self.append(response('additional_tools', tools=tools),
                    message('developer','## Memory\nhidden'),message('developer','<skills_instructions>hidden'),
                    message('user','# AGENTS.md hidden'),message('developer','rules'),
                    message('user','ok'),response('agent_message',content=[
                        dict(type='input_text',text='agent'),dict(type='encrypted_content',text='ignore')]),
                    response('message',role='user',content=[dict(type='input_image',image_url='private')]),
                    response('function_call',name='tool',arguments='{}'),
                    message('developer','later'),usage(500),duplicate(500))
        base=self.reader.snapshot(THREAD)
        self.assertNotIn('otherParts',base)
        out=self.reader.snapshot(THREAD,breakdown=True)
        details=out['otherParts']
        self.assertEqual(out['otherFlags'],['images'])
        self.assertEqual(out['composition']['user'],2)
        self.assertEqual(sum(details.values()),out['composition']['other'])
        self.assertEqual(details['definitions'],schemas)
        self.assertEqual(details['workspace'],len('# AGENTS.md hidden'))
        self.assertEqual(details['skills'],len('<skills_instructions>hidden'))
        self.assertEqual(details['memory'],len('## Memory\nhidden'))
        self.assertEqual(details['instructions'],5)
        self.assertEqual(details['agents'],5)
        self.assertNotIn('private',str(out))
        self.assertNotIn('hidden',str(out))
        details.clear()
        self.append(usage(510))
        self.assertEqual(self.reader.snapshot(THREAD,breakdown=True)['otherParts']['instructions'],10)

    def test_other_after_compaction_and_overflow(self):
        self.append(message('developer','## Memory\nold content'),usage(80),
                    dict(type='compacted',payload=dict(replacement_history=[
                        message('developer','<tools>new')['payload'],
                        dict(type='compaction',encrypted_content='skip')])),
                    completed('ContextCompaction',''),usage(5))
        out=self.reader.snapshot(THREAD,breakdown=True)
        self.assertEqual(out['otherParts'],dict(definitions=5))
        self.assertEqual(out['otherFlags'],['adjusted','compacted'])
        self.append(usage(30))
        out=self.reader.snapshot(THREAD,breakdown=True)
        self.assertEqual(out['otherParts'],dict(definitions=10,unknown=20))
        self.assertEqual(out['otherFlags'],['compacted'])

    def test_strict_read_recognition(self):
        for cmd in ('cat a b', 'cd dir\nhead a; tail -20 b', "sed -n '1,35p' a", 'cat a | head -30'):
            self.assertTrue(_read_command(cmd),cmd)
        for cmd in ('cat a; make','cat a > b','cat $(cmd)','cat <<END', "sed -i 's/a/b/' x", 'echo a | cat'):
            self.assertFalse(_read_command(cmd),cmd)


class OfflineVocabularyTests(unittest.TestCase):
    def test_actual_deployed_runtime_offline(self):
        import subprocess
        subprocess.run(['/usr/bin/python3','-I','-B','-c',"""
import sys
from unittest.mock import patch
sys.path.insert(0, '.')
from composition import local_counter
with patch('socket.socket', side_effect=AssertionError('offline only')):
    count=local_counter()
    assert count('hello world') == 2 and count('上下文组成') == 3
    assert count('<|endoftext|>') > 1
"""], cwd=Path(__file__).resolve().parents[1], check=True)


if __name__=='__main__':
    unittest.main()
