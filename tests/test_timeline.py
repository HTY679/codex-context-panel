"""Synthetic rollouts for the chronological and task-grouped expanded views."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from session_data import SessionReader


THREAD = '00000000-0000-0000-0000-000000000001'


def stamp(n):
    return f'2026-12-19T12:00:{n:02d}.000Z'


def event(n, kind, **fields):
    return dict(timestamp=stamp(n), type='event_msg', payload=dict(type=kind, **fields))


def item(n, turn, kind, **fields):
    return event(n, 'item_completed', turn_id=turn, item=dict(type=kind, **fields))


def user(n, turn, text):
    return item(n, turn, 'UserMessage', content=[dict(type='text', text=text)])


def agent(n, turn, text, phase='commentary'):
    return item(n, turn, 'AgentMessage', phase=phase, content=[dict(type='Text', text=text)])


class TimelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.log = home / 'sessions/2026/12/19' / ('rollout-test-' + THREAD + '.jsonl')
        self.log.parent.mkdir(parents=True)
        self.reader = SessionReader(home)
        counter = patch('composition.local_counter', return_value=len)
        counter.start()
        self.addCleanup(counter.stop)

    def append(self, *rows):
        with self.log.open('a') as stream:
            for row in rows:
                stream.write(json.dumps(row) + '\n')

    def history(self):
        return self.reader.snapshot(THREAD, breakdown=True)['timeline']

    def test_message_order_turn_association_and_no_mirror_duplicates(self):
        self.append(event(0, 'user_message', message='目标甲'), user(1, 'a', '目标甲'),
                    agent(3, 'a', '我决定使用本地数据。已完成文档。'),
                    event(4, 'agent_message', phase='commentary', message='我决定使用本地数据。已完成文档。'),
                    user(5, 'b', '目标乙'), agent(7, 'b', '我决定保留文字。'),
                    agent(6, 'a', '改用折线图。'),
                    user(8, 'b', '追加目标'), agent(9, 'b', '采用系统字体。'))
        self.assertNotIn('timeline', self.reader.snapshot(THREAD))
        data = self.history()
        self.assertEqual(data['goals'], [dict(at=stamp(0), text='目标甲'), dict(at=stamp(5), text='目标乙'),
                                         dict(at=stamp(8), text='追加目标')])
        self.assertEqual(data['decisions'], [
            dict(at=stamp(3), text='我决定使用本地数据', parent='目标甲'),
            dict(at=stamp(6), text='改用折线图', parent='目标甲'),
            dict(at=stamp(7), text='我决定保留文字', parent='目标乙'),
            dict(at=stamp(9), text='采用系统字体', parent='追加目标')])
        self.assertEqual(data['done'], [dict(at=stamp(3), text='已完成文档')])
        data['goals'][0]['text'] = 'changed'
        self.assertEqual(self.history()['goals'][0]['text'], '目标甲')
        self.assertNotIn('timeline', self.reader.snapshot(THREAD))

    def test_plan_snapshots_and_file_statuses(self):
        steps = [dict(step='分析', status='completed'), dict(step='测试', status='pending')]
        self.append(user(0, 'a', '制作面板'), event(1, 'plan_update', plan=steps),
                    item(2, 'a', 'FileChange', status='completed', changes={
                        '/project/source/a.py': {'type':'add'}, '/project/source/b.py': {'type':'update'},
                        '/project/source/c.py': {'type':'delete'}, '/project/.env': {'type':'update'}}),
                    item(3, 'a', 'FileChange', status='failed', changes={'/tmp/hidden': {}}),
                    event(4, 'plan_update', plan=steps))
        self.assertEqual(self.history()['done'], [
            dict(at=stamp(1), text='计划 · 分析'),
            dict(at=stamp(2), text='已新增 source/a.py'), dict(at=stamp(2), text='已修改 source/b.py'),
            dict(at=stamp(2), text='已删除 source/c.py')])
        steps[1]['status'] = 'completed'
        self.append(item(5, 'a', 'PlanUpdate', plan=steps),
                    event(6, 'patch_apply_end', success=True,
                          changes=[dict(path='/src/test.py', kind=dict(type='add'))]))
        self.assertEqual(self.history()['done'][4:], [dict(at=stamp(5), text='计划 · 测试'),
                                                      dict(at=stamp(6), text='已新增 src/test.py')])

    def test_wrappers_hidden_prompts_and_private_or_hypothetical_content(self):
        self.append(user(1, 'a', '# Files mentioned by the user:\n## /tmp/hidden.jpg\n## My request:\n优化摘要'),
                    agent(2, 'a', '我会把摘要放在右边。'),
                    user(3, 'a', '密码是 hidden'), agent(4, 'a', '采用本机运行。'),
                    user(5, 'a', '# AGENTS.md instructions\nhidden'), user(6, 'a', '<environment_context>hidden'),
                    user(7, 'a', '请打开上下文面板'), user(8, 'a', '# Files mentioned by the user:\nhidden'),
                    agent(9, 'a', '我决定 hidden。', 'analysis'), agent(10, 'a', '已完成工作、待完成工作'),
                    agent(11, 'a', '我决定隐藏密码是 hidden。已完成了吗？如果已完成 hidden。我会把结果发给你。'),
                    item(12, 'a', 'Reasoning', summary_text='已完成 hidden'))
        data = self.history()
        self.assertNotIn('hidden', str(data))
        self.assertEqual(data['goals'], [dict(at=stamp(1), text='优化摘要')])
        self.assertEqual([row['parent'] for row in data['decisions']], ['优化摘要', ''])
        self.assertFalse(data['done'])

    def test_bounded_recent_history_and_missing_dates(self):
        self.append(*(user(n, str(n), f'任务{n}') for n in range(20)))
        data = self.history()
        self.assertEqual(len(data['goals']), 12)
        self.assertEqual(data['goals'][0]['text'], '任务8')
        undated = event(21, 'agent_message', message='已验证工具。')
        undated['timestamp'] = 'not-a-date'
        self.append(undated, event(22, 'agent_message', message='已保存内容。'))
        self.assertEqual(self.history()['done'], [dict(at='', text='已验证工具'),
                                                 dict(at=stamp(22), text='已保存内容')])


if __name__ == '__main__':
    unittest.main()
