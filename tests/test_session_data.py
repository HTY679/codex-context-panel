"""Synthetic, isolated checks. No personal Codex files are read."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from session_data import SessionReader


TID = '00000000-0000-0000-0000-000000000001'
NOW = '2026-12-01T00:00:00.000Z'


def record(kind, **payload):
    return {'type': kind, 'timestamp': NOW, 'payload': payload}


def item(name, **data):
    return record('event_msg', type='item_completed', item={'type': name, **data})


def user(text):
    return item('UserMessage', content=[{'type': 'text', 'text': text}])


def token(used, capacity):
    return record('event_msg', type='token_count', info={
        'total_token_usage': {'input_tokens': 1200000},
        'last_token_usage': {'input_tokens': used, 'cached_input_tokens': 13, 'total_tokens': used + 400},
        'model_context_window': capacity,
    })


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.path = self.home / 'sessions' / '2026' / '12' / '01' / ('rollout-test-' + TID + '.jsonl')
        self.path.parent.mkdir(parents=True)
        self.path.touch()
        self.db = self.home / 'state_5.sqlite'
        db = sqlite3.connect(self.db)
        with db:
            db.execute('CREATE TABLE threads(id, rollout_path, model)')
            db.execute('INSERT INTO threads VALUES (?, ?, ?)', (TID, str(self.path), 'earlier-model'))
        db.close()
        self.reader = SessionReader(self.home)

    def append(self, *rows):
        with self.path.open('a') as f:
            for row in rows:
                f.write(json.dumps(row) + '\n')

    def get(self):
        return self.reader.snapshot(TID)

    def test_new_and_legacy_token_records(self):
        self.append(record('turn_context', model='new-model'), token(100, 1000),
                    record('token_usage_record', model='latest', usage={'input_tokens': 161}),
                    record('event_msg', type='token_count', info=None))
        self.assertEqual(self.get(), dict(model='latest', used=161, capacity=1000,
                                          trend=[161], cached=None,
                                          compactions=0, updated=NOW, goals=[], files=[],
                                          decisions=[], done=[], todo=[], notes=[]))
        self.append(token(0, 1000))
        self.assertEqual(self.get()['used'], 0)
        self.assertIsNone(self.get()['cached'])

    def test_paired_requests_are_counted_once_across_reads(self):
        self.append(record('token_usage_record', usage={'input_tokens': 84}))
        self.assertEqual(self.get()['trend'], [84])
        self.append(token(84, 120))
        self.assertEqual(self.get()['trend'], [84])
        self.assertEqual(self.get()['cached'], 13)
        self.append(record('token_usage_record', usage={'input_tokens': 84, 'cached_input_tokens': 13}),
                    token(84, 120), token(90, 120))
        self.assertEqual(self.get()['trend'], [84, 84, 90])
        self.append(record('token_usage_record', usage={'input_tokens': 90}))
        self.assertEqual(self.get()['trend'], [84, 84, 90])
        self.assertEqual(self.get()['cached'], 13)

    def test_bounded_history_compaction_and_window_change(self):
        self.append(*(token(n, 200) for n in range(80, 100)))
        samples = self.get()['trend']
        self.assertEqual(samples, list(range(82, 100)))
        samples.clear()
        self.append(record('compacted'), token(24, 200))
        self.assertEqual(self.get()['trend'], list(range(83, 100)) + [24])
        self.append(record('event_msg', type='task_started', model_context_window=500))
        self.assertEqual(self.get()['trend'], [])
        self.assertIsNone(self.get()['cached'])
        self.append(record('token_usage_record', usage={'input_tokens': 38, 'cached_input_tokens': 0}))
        self.assertEqual(self.get()['cached'], 0)
        self.assertEqual(self.get()['trend'], [38])
        self.append(record('turn_context', model='other-model'))
        self.assertEqual(self.get()['trend'], [])
        self.assertIsNone(self.get()['cached'])
        self.append(token(31, 500))
        self.assertEqual(self.get()['trend'], [31])

    def test_missing_or_corrupt_cache_is_not_zero_or_stale(self):
        self.assertIsNone(self.reader.snapshot('../bad')['cached'])
        self.assertEqual(self.reader.snapshot('../bad')['trend'], [])
        for bad in (None, -1, True, '10', 201):
            self.append(token(100, 300), record('token_usage_record',
                        usage={'input_tokens': 200, 'cached_input_tokens': bad}))
            self.assertIsNone(self.get()['cached'])
            self.assertEqual(self.get()['used'], 200)

    def test_tasks_and_allowed_sources(self):
        self.append(user('目标一'), user('目标二'), user('[$context-panel](/local/SKILL.md)'),
                    user('帮我打开上下文面板吧'), user('打开上下文监控面板'),
                    user('密码是 hidden'), user('# AGENTS.md instructions\nhidden'),
                    item('Reasoning', summary_text='hidden'),
                    item('AgentMessage', phase='analysis', content=[dict(type='Text', text='我决定 hidden')]),
                    record('response_item', type='message', role='system', content=[dict(text='hidden')]),
                    item('AgentMessage', phase='commentary', content=[dict(type='Text', text='我决定保留原文。已验证全部输入。')]),
                    item('CommandExecution', status='completed', exit_code=0, aggregated_output='hidden',
                         parsed_cmd=[dict(type='read', path='/path/to/code.py'),
                                     dict(type='read', path='/path/to/auth.json'),
                                     dict(type='search', path='hidden')]),
                    item('CommandExecution', status='failed', exit_code=1,
                         parsed_cmd=[dict(type='read', path='hidden')]),
                    item('FileChange', status='completed', changes={'/src/test.py': {'diff': 'hidden'}}))
        data = self.get()
        self.assertEqual(data['goals'], ['目标二', '目标一'])
        self.assertEqual(data['files'], ['to/code.py'])
        self.assertEqual(data['done'], ['已修改 src/test.py', '已验证全部输入'])
        self.assertEqual(data['decisions'], ['我决定保留原文'])
        self.assertNotIn('hidden', str(data))

    def test_latest_plan_only_and_legacy_sources(self):
        self.append(record('event_msg', type='user_message', message='制作面板'),
                    record('event_msg', type='plan_update', plan=[dict(step='检查数据', status='pending')]),
                    record('response_item', type='function_call', name='update_plan', arguments=json.dumps({
                        'plan': [dict(step='检查数据', status='completed'), dict(step='测试', status='in_progress')]})))
        self.assertEqual(self.get()['goals'], ['制作面板'])
        self.assertEqual(self.get()['done'], ['检查数据'])
        self.assertEqual(self.get()['todo'], ['测试'])
        self.append(record('event_msg', type='plan_update', plan=[dict(step='测试', status='completed')]))
        self.assertEqual(self.get()['todo'], [])

    def test_cache_partial_and_rotated_records(self):
        self.append(user('先前'), token(111, 777), record('event_msg', type='context_compacted'),
                    record('compacted', replacement_history='hidden' * 400000))
        data = self.get()
        self.assertEqual(data['compactions'], 1)
        data['goals'].clear()
        with self.path.open('a') as f:
            f.write(json.dumps(token(222, 777)))
        self.assertEqual(self.get()['used'], 111)
        self.assertEqual(self.get()['goals'], ['先前'])
        with self.path.open('a') as f:
            f.write('\nmalformed\n')
        self.assertEqual(self.get()['used'], 222)
        self.assertTrue(self.get()['notes'])
        self.path.write_text('')
        self.append(user('新目标'))
        self.assertIsNone(self.get()['used'])
        self.assertEqual(self.get()['goals'], ['新目标'])

    def test_missing_database_fallback_and_invalid_path(self):
        self.append(user('允许的输入'))
        self.db.unlink()
        self.assertEqual(self.get()['goals'], ['允许的输入'])
        self.assertIsNone(self.reader.snapshot('../bad')['used'])
        dest = self.home / self.path.name
        self.path.rename(dest)
        self.path.symlink_to(dest)
        self.assertEqual(self.get()['goals'], [])


if __name__ == '__main__':
    unittest.main()
