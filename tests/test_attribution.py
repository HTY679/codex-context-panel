"""Synthetic command and tool records. No original files or credentials needed."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from attribution import argument_paths, command_paths, display_paths


class FileAttributionTests(unittest.TestCase):
    def test_recorded_multiline_commands_keep_output_order(self):
        for command, expected in [
            ('cat native/Checks.swift; cat vendor/o200k_base.json | head -6; head -30 native/SummaryView.swift',
             ['native/Checks.swift', 'vendor/o200k_base.json', 'native/SummaryView.swift']),
            ('cat native/SummaryView.swift; cat native/Anchor.swift | head -90; cat native/main.swift | tail -115',
             ['native/SummaryView.swift', 'native/Anchor.swift', 'native/main.swift'])
        ]:
            script = 'cd codex-context-panel\n' + command
            item = dict(type='CommandExecution', exit_code=0, status='completed',
                        command=['/bin/zsh', '-lc', script], cwd='file:///example%20folder',
                        parsed_cmd=[dict(type='unknown', cmd=script)])
            self.assertEqual(command_paths(item), ['/example folder/codex-context-panel/' + p for p in expected])

    def test_quoted_paths_options_and_repeated_reads(self):
        item = dict(type='exec_command_end', exit_code=0, cwd='/project')
        cases = [
            ("cd '源码 dir' && cat -n 'foo; bar' | head -n 5 | tail -1; cat ../f", ['源码 dir/foo; bar', 'f']),
            ("nl -ba sub/a | sed -n '1,20p'; less -N sub/b", ['sub/a', 'sub/b']),
            ("sed -n '18p' test.py; head --lines=3 test.py; tail -n +5 2026", ['test.py', 'test.py', '2026']),
            ('cat -- -filename && cat a b c', ['-filename', 'a', 'b', 'c']),
            (['/bin/cat', 'folder/file name'], ['folder/file name']),
        ]
        for cmd, expected in cases:
            with self.subTest(cmd=cmd):
                self.assertEqual(command_paths(dict(item, command=cmd)), ['/project/'+p for p in expected])

    def test_parsed_records_and_absolute_paths(self):
        read = dict(type='read', path='/docs/a.md', name='a.md', cmd='cat a.md')
        self.assertEqual(command_paths(dict(parsed_cmd=[read])), ['/docs/a.md'])
        self.assertEqual(command_paths(dict(parsed_cmd=[dict(type='read', path='file:///docs/%E7%94%B2.md')])),
                         ['/docs/甲.md'])
        self.assertEqual(command_paths(dict(cwd='/docs', parsed_cmd=[
            dict(type='unknown', cmd='cd sub'), dict(type='read', name='intro.md')])), ['/docs/sub/intro.md'])
        self.assertEqual(command_paths(dict(parsed_cmd=[read,dict(type='search', name='query')])), [])
        self.assertEqual(command_paths(dict(parsed_cmd=[read],command='cat a.md && make')), [])
        self.assertEqual(command_paths(dict(parsed_cmd=[read],exit_code=1)), [])
        self.assertEqual(command_paths(dict(parsed_cmd=[read],status='failed')), [])

    def test_conservative_grammar_no_disk_access_or_shell(self):
        invalid = ['cat file; echo ok', 'cat a; run-tests', 'cat a | tee b', 'cat a | head -3 b',
                   'cat a | rm b', 'head -n 5', 'tail -n 7 -', 'cat > f', 'cat <<EOF\nanything\nEOF',
                   'cat "$(touch file)"', 'cat $HOME/key', 'cat *.py', 'cat a; touch x', 'cat a || cat b',
                   'cat a &', 'cat a |', 'cat \x60cmd\x60', 'nl -ba', 'cat "unclosed', 'cd -; cat a',
                   "sed -i 's/x/y/' f", "sed -n '1p;20w a' b", 'cat a | sed -n 2d']
        with patch('builtins.open', side_effect=AssertionError('file accessed')), \
             patch('os.stat', side_effect=AssertionError('file stat')), \
             patch('subprocess.run', side_effect=AssertionError('subprocess')):
            self.assertEqual(command_paths(dict(cwd='/not-real',command='cat ./foo')), ['/not-real/foo'])
            for cmd in invalid:
                self.assertEqual(command_paths(dict(command=cmd)), [], cmd)

    def test_argument_fields_and_malformed_values(self):
        self.assertEqual(argument_paths({'path':'a/../intro.txt'}), ['intro.txt'])
        self.assertEqual(argument_paths('{"file_path":"file:///dir/first%20file"}'), ['/dir/first file'])
        self.assertEqual(argument_paths(dict(cwd='/root/project', filePath='./b')), ['/root/project/b'])
        self.assertEqual(argument_paths(json.dumps(dict(paths=['one', '/two', 'one']))), ['one','/two','one'])
        for bad in [None, 'not-json', '{}', 123, [], {'paths':['one',None]}, dict(paths=[''],path='x'),
                    {'path':{}}, {'path':'https://example.invalid/p'}, {'path':'a\nb'}]:
            self.assertEqual(argument_paths(bad), [])
        for bad in [None, {}, {'command':{}}, {'parsed_cmd':[{}]}, {'cwd':43,'command':'cat x'}]:
            self.assertEqual(command_paths(bad), [])

    def test_shortest_unambiguous_suffix_and_no_home_prefix(self):
        paths = ['/Users/example/work/app/lib/index.py','/Users/example/work/ui/lib/index.py',
                 '/Users/example/work/main.py','/Users/example/notes','/Users/another/notes']
        result = display_paths(paths)
        self.assertEqual(result[paths[0]], 'app/lib/index.py')
        self.assertEqual(result[paths[1]], 'ui/lib/index.py')
        self.assertEqual(result[paths[2]], 'main.py')
        self.assertEqual(len(set(result.values())),len(paths))
        self.assertEqual(result,display_paths(list(reversed(paths))))
        for label in result.values():
            self.assertNotIn('example', label)
            self.assertNotIn('another', label)
            self.assertNotIn('Users', label)

    def test_redaction_including_parents_and_url_escapes(self):
        sensitive = ['~/.ssh/config', '/project/.env.prod', '.aws/config', '/.codex/auth.json', '/id_ed25519.pub',
                     '/project/.envrc', '/home/demo/.docker/config.json', 'credentials42.json',
                     'folder/test.pem', 'foo.key', '/path/to/credentials.json', 'api_key=hidden.txt',
                     '/project/ghp_abcdefgh/file.txt', '/code/.env%2Flocal', 'secret/path',
                     'https://user:pass@example.invalid/a', '/folder/private-key.txt', '/a/\u202etest',
                     'C:\\Users\\person\\.ssh\\id_rsa']
        self.assertEqual(set(display_paths(sensitive).values()), {'敏感文件'})
        self.assertEqual(display_paths(['/lib/tokenizer.py']), {'/lib/tokenizer.py':'tokenizer.py'})


if __name__ == '__main__':
    unittest.main()
