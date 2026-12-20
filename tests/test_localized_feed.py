"""Exercise both summary languages on one bound synthetic conversation."""
import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import summary
from detail_counts import rank_details


THREAD = '00000000-0000-0000-0000-000000000011'


class LocalizedFeedTests(unittest.TestCase):
    def test_toggle_same_snapshot_over_stdio(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        log = home / 'sessions/2026/12/19' / ('rollout-test-' + THREAD + '.jsonl')
        log.parent.mkdir(parents=True)
        records = [
            ('event_msg', dict(type='task_started', model_context_window=10000)),
            ('event_msg', dict(type='user_message', message='已修改 计划 · 例子')),
            ('event_msg', dict(type='agent_message', message='采用本地数据。已完成测试。')),
            ('event_msg', dict(type='plan_update', plan=[
                dict(step='已修改 原文', status='completed'), dict(step='未细分', status='pending')])),
            ('event_msg', dict(type='patch_apply_end', success=True, changes={
                'src/示例.py': {'type': 'add'}, 'src/b.py': {'type': 'delete'}, 'src/c.py': {}})),
            ('response_item', dict(type='function_call', call_id='r', name='read_multiple_files',
                                   arguments=dict(paths=['敏感文件.md', 'b', '.env', 'c', 'd']))),
            ('token_usage_record', dict(usage=dict(input_tokens=700))),
            ('response_item', dict(type='function_call_output', call_id='r', output='combined')),
            ('response_item', dict(type='function_call_output', call_id='orphan', output='abc')),
            ('token_usage_record', dict(usage=dict(input_tokens=800))),
        ]
        log.write_bytes(b''.join(json.dumps(dict(type=k, payload=v)).encode() + b'\n' for k, v in records))
        title = base64.b64encode('示例'.encode()).decode()
        modes = ('stats-en', 'stats', 'details', 'stats-en', 'details-en', 'details', 'hide', 'details-en')
        requests = ''.join('hide\n' if mode == 'hide' else f'{mode} {title}\n' for mode in modes)
        output = io.StringIO()
        with patch.object(summary, 'HOME', home), patch.object(summary, 'active_id', return_value=THREAD), \
                patch.object(summary, 'matches_window', side_effect=lambda h, t, n: n == '示例'), \
                patch('composition.local_counter', return_value=len) as tokenizer, \
                patch('sys.stdin', io.StringIO(requests)), patch('sys.stdout', output):
            summary.feed()
        first, stats, zh, compact, en, back, hidden, last = map(json.loads, output.getvalue().splitlines())
        self.assertEqual([first, hidden, last], [{}, {}, {}])
        tokenizer.assert_called_once()
        self.assertEqual(stats, compact)
        self.assertNotIn('timeline', compact)
        self.assertEqual(zh, back)
        for key in ('serial', 'composition', 'trend', 'goals', 'decisions', 'todo'):
            self.assertEqual(zh[key], en[key])
        self.assertEqual(en['goals'], ['已修改 计划 · 例子'])
        self.assertEqual(en['todo'], ['未细分'])
        self.assertEqual(en['timeline']['decisions'][0]['text'], '采用本地数据')
        self.assertEqual([row['text'] for row in en['timeline']['done']], [
            '已完成测试', 'Plan · 已修改 原文', 'Added src/示例.py', 'Deleted src/b.py', 'Modified src/c.py'])
        self.assertIn('Modified src/c.py', en['done'])
        self.assertIn('已修改 src/c.py', zh['done'])
        self.assertEqual(zh['fileParts'], [dict(name='合并读取 · 敏感文件.md、b、敏感文件、c 等 5 个文件', tokens=8)])
        self.assertEqual(en['fileParts'], [dict(name='Combined read · 敏感文件.md, b, Sensitive file, c, … (5 files)', tokens=8)])
        self.assertEqual([row['name'] for row in en['toolParts']], ['read_multiple_files', 'Unmatched tool'])
        self.assertNotIn('.env', str(en))

    def test_fallback_labels_keep_rank_and_counts(self):
        counts = {('.env',): 7, (): 6, ('未细分',): 5, ('Sensitive file',): 4}
        files, tools = rank_details(counts, {}, dict(files=22, tools=3))
        self.assertEqual(files[-1]['name'], 'Sensitive file')
        self.assertEqual(summary._english(files), [
            dict(name='Sensitive file', tokens=7), dict(name='Unidentified file', tokens=6),
            dict(name='未细分', tokens=5), dict(name='Sensitive file · 1', tokens=4)])
        self.assertEqual(summary._english(tools), [dict(name='Unattributed', tokens=3)])


if __name__ == '__main__':
    unittest.main()
