"""Extract a release, test its native entry and install using an isolated, simulated launchd."""
import base64
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import plistlib
import sqlite3
import subprocess
import sys
import tempfile
import zipfile


def check_feed(home, scripts):
    thread = '00000000-0000-0000-0000-000000000011'
    log = home/'sessions/2026/01/01'/('rollout-test-'+thread+'.jsonl')
    log.parent.mkdir(parents=True)
    project = home/'project'
    refs = project/'.git/refs/heads'
    refs.mkdir(parents=True)
    (refs/'main').write_text('0'*40+'\n')
    (project/'.git/HEAD').write_text('ref: refs/heads/main\n')
    (project/'.git/config').write_text('[remote "origin"]\n url = https://github.com/example/repo.git\n')
    with closing(sqlite3.connect(home/'.codex-global-state.sqlite')) as db:
        db.execute('CREATE TABLE settings(key,value)')
        db.execute('INSERT INTO settings VALUES (?,?)',
                   ('desktop-last-route-v1', json.dumps({'route':'/local/'+thread})))
        db.commit()
    with closing(sqlite3.connect(home/'state_5.sqlite')) as db:
        db.execute('CREATE TABLE threads(id,name,title,cwd,rollout_path,model)')
        db.execute('INSERT INTO threads VALUES (?,?,?,?,?,?)',
                   (thread,'示例','示例',str(project),str(log),'test'))
        db.commit()
    usage = dict(type='token_usage_record', payload=dict(usage=dict(input_tokens=800)))
    events = []
    for name, tool in [('first.py','read_file'), ('second.py','read_file'), ('query','search')]:
        events.append(dict(type='response_item', payload=dict(type='function_call',name=tool,
                      arguments=json.dumps(dict(path=name)),call_id=name)))
    events.append(usage)
    for name, text in [('first.py','hello world'),('second.py','上下文组成'),('query','result')]:
        events.append(dict(type='response_item', payload=dict(type='function_call_output',call_id=name,output=text)))
    events.append(usage)
    log.write_text(''.join(json.dumps(row)+'\n' for row in events))
    title = base64.b64encode('示例'.encode()).decode()
    reply = subprocess.check_output([scripts/'runtime/bin/python3.13', '-I', '-B',
                                    scripts/'summary.py', 'feed'], text=True,
                                    input=''.join(cmd+' '+title+'\n' for cmd in
                                                  ('details','details','stats-en','details-en','details')), timeout=15)
    _, zh, stats, en, data = map(json.loads,reply.splitlines())
    assert stats['serial'] == en['serial'] == zh['serial'] == data['serial']
    assert en['composition'] == data['composition'] and en['fileParts'] == data['fileParts']
    assert data['used'] == 800 and data['composition']['files'] == 5, data
    assert [row['tokens'] for row in data['fileParts']] == [3, 2], data
    assert [r['name'] for r in data['toolParts']] == ['read_file','search'], data
    assert 'main' in str(data['git']) and 'GitHub' in str(data['git']), data
    print('Simulated Codex feed: SQLite, BPE, file and tool rankings and Git OK')


def exercise_update(setup):
    """Use the packed interpreter and swap real files, with no live user or app interaction."""
    import fcntl
    agent = setup.agent
    scripts = setup.SKILL/'scripts'
    version = scripts/'VERSION'
    old, new = '1.4.0', setup.read_version(version)
    assert setup.version_number('1.10.0') > setup.version_number('1.9.9')
    assert setup.read_version(setup.SCRIPTS/'VERSION') == new
    disabled = agent.CACHE/'updates-disabled'
    marker = setup.SKILL/setup.MARKER
    helper = {p: (p.stat().st_ino, p.read_bytes()) for p in (agent.BIN, agent.JOB, agent.STATE, agent.PROMPT)}
    launches = []
    running = False
    fail = False
    opt_out_on_stop = False
    real_run = subprocess.run
    original = (agent.run, setup.summary.status, setup.summary.stop)

    def no_launchd(*args, **kwargs):
        raise AssertionError('Silent updates may not change startup settings')

    def stop():
        nonlocal running
        running = False
        if opt_out_on_stop:
            disabled.touch()

    def simulate_run(command, *args, **kwargs):
        nonlocal fail, running
        if command[-1] != 'auto':
            return real_run(command, *args, **kwargs)
        assert command[1:] == ['-I', '-B', scripts/'summary.py', 'auto']
        launches.append((setup.read_version(version), str(command[0])))
        assert not running
        if fail:
            fail = False
            raise subprocess.CalledProcessError(1, command)
        running = True
        return subprocess.CompletedProcess(command, 0)

    def reject(before=old, after=new, error=ValueError):
        try:
            setup.update(before, after)
        except error:
            pass
        else:
            raise AssertionError('Expected update rejection or rollback')

    agent.run = no_launchd
    setup.summary.status = lambda: {'trusted': True} if running else {}
    setup.summary.stop = stop
    subprocess.run = simulate_run
    try:
        version.write_text(old+'\n')
        previous = b'previous panel'
        (scripts/'ContextSummary').write_bytes(previous)
        for before, after in ((old, old), (old, '1.3.9'), ('1.2.0', new),
                              (old, '99.0.0'), (old, '1.5.0-rc1'), (old, '01.5.0')):
            reject(before, after)
        marker.unlink()
        reject()
        marker.touch()
        disabled.touch()
        reject()
        disabled.unlink()
        with (agent.CACHE/'install.lock').open('a') as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            reject(error=BlockingIOError)
        assert setup.read_version(version) == old and not launches
        assert (scripts/'ContextSummary').read_bytes() == previous
        # A stopped panel must remain stopped. Preserve the helper, login item and permission state.
        setup.update(old, new)
        assert not running and not launches and version.read_bytes() == (setup.SCRIPTS/'VERSION').read_bytes()
        assert (scripts/'ContextSummary').read_bytes() == (setup.SCRIPTS/'ContextSummary').read_bytes()
        reject()  # Competing download finished after a successful upgrade.

        runtime = scripts/'runtime'
        python = str(runtime/'bin/python3.13')
        version.write_text(old+'\n')
        (scripts/'ContextSummary').write_bytes(previous)
        running = True
        opt_out_on_stop = True
        reject()
        opt_out_on_stop = False
        disabled.unlink()
        assert running and launches == [(old, python)]
        for legacy in (False, True):
            if legacy:
                runtime.rename(setup.SKILL/'saved-runtime')
            fail = True
            reject(error=subprocess.CalledProcessError)
            assert launches[-2:] == [(new, python), (old, '/usr/bin/python3' if legacy else python)]
            assert running and setup.read_version(version) == old
            assert (scripts/'ContextSummary').read_bytes() == previous
            if legacy:
                assert not runtime.exists()
                (setup.SKILL/'saved-runtime').rename(runtime)
        setup.update(old, new)
        assert running and launches[-1] == (new, python) and setup.read_version(version) == new
        assert (scripts/'ContextSummary').read_bytes() == (setup.SCRIPTS/'ContextSummary').read_bytes()
        assert all((p.stat().st_ino, p.read_bytes()) == state for p, state in helper.items())
        assert (setup.SKILL/'notes.txt').read_text() == 'keep this'
    finally:
        agent.run, setup.summary.status, setup.summary.stop = original
        subprocess.run = real_run
    print('Quiet upgrade, opt-out, lock, stale download, startup and rollback checks OK')


def exercise(resources):
    assert sys.flags.isolated and sys.dont_write_bytecode
    assert Path.home().resolve() == resources.parents[3]/'home'
    assert all(Path(p).is_relative_to(resources) for p in sys.path)
    sys.path.insert(0,str(resources))
    import packaged_install as setup
    agent = setup.agent
    assert agent.HOME.resolve() == Path.home().resolve() and not setup.SKILL.exists()
    assert setup.summary.CACHE.resolve().is_relative_to(agent.HOME.resolve())
    assert not os.environ.get('CODEX_HOME')
    loaded = False
    fail_once = False

    def simulate(program, *args, **kwargs):
        nonlocal loaded, fail_once
        if program == '/usr/bin/plutil':
            assert plistlib.loads(agent.JOB.read_bytes())['ProgramArguments'] == [str(agent.BIN)]
        else:
            assert program == agent.CTL
            if args[0] == 'bootstrap':
                assert agent.BIN.is_file()
                loaded = True
                state = 'launch-failed' if fail_once else 'waiting-accessibility'
                fail_once = False
                agent.STATE.write_text(json.dumps(dict(state=state,trusted=False,client=0)))
            elif args[0] == 'bootout':
                loaded = False
            else:
                assert args[0] == 'print'
        return subprocess.CompletedProcess(args, 0 if loaded else 1)

    # No process can register a job or prompt for Accessibility during this test.
    agent.CTL = '/nonexistent/mock-launchctl'
    agent.run = simulate
    setup.preflight()
    assert setup.install() == dict(loaded=True, trusted=False, client=0)
    scripts = setup.SKILL/'scripts'
    assert agent.APP.is_dir() and agent.PROMPT.is_file()
    assert not list(scripts.rglob('*cpython-39*'))
    assert not list(scripts.rglob('*.pyc'))
    assert (scripts/'vendor/o200k_base.bin').is_file()
    assert not (scripts/'vendor/o200k_base.tiktoken').exists()
    assert b'/usr/bin/python3' not in agent.BIN.read_bytes()
    assert b'runtime/bin/python3.13' in agent.BIN.read_bytes()
    assert subprocess.check_output([scripts/'panelctl','status'],text=True).strip() == '{}'
    assert (scripts/'runtime/licenses/LICENSE.cpython.txt').is_file()
    assert (scripts/'vendor/tiktoken-0.12.0.dist-info/licenses/LICENSE').is_file()
    print('Fresh install with mock launchd OK')
    check_feed(setup.SKILL.parents[1], scripts)
    previous = b'v1.0 helper'
    agent.BIN.write_bytes(previous)
    extra = setup.SKILL/'notes.txt'
    extra.write_text('keep this')
    (scripts/'summary.py').write_bytes(b'old summary')
    fail_once = True
    try:
        setup.install()
    except ValueError as exc:
        assert '启动助手' in str(exc)
    else:
        raise AssertionError('Expected simulated launch failure')
    assert agent.BIN.read_bytes() == previous and (scripts/'summary.py').read_bytes() == b'old summary'
    assert loaded and agent.JOB.is_file()
    assert setup.install()['loaded'] and agent.BIN.read_bytes() != previous
    assert (scripts/'summary.py').read_bytes() == (setup.SCRIPTS/'summary.py').read_bytes()
    inode = agent.BIN.stat().st_ino
    assert setup.install()['loaded'] and agent.BIN.stat().st_ino == inode
    assert extra.read_text() == 'keep this'
    print('Failed update rollback, old helper migration and repeat install OK')
    exercise_update(setup)


def check(archive):
    with tempfile.TemporaryDirectory(prefix='panel-test-') as d:
        root = Path(d).resolve()
        home = root/'home'
        home.mkdir()
        env = {'HOME':str(home), 'PATH':'/nonexistent', 'LANG':'en_US.UTF-8'}
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == archive.with_suffix('.zip.sha256').read_text().split()[0]
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            assert all(n.startswith('Codex Context Panel.app/') and '..' not in Path(n).parts for n in z.namelist())
        target = root/'离线 安装'
        subprocess.run(['/usr/bin/ditto','-x','-k',archive,target], check=True)
        app = target/'Codex Context Panel.app'
        resources = app/'Contents/Resources'
        python = resources/'payload/scripts/runtime/bin/python3.13'
        subprocess.run(['/usr/bin/codesign','--verify','--strict','--deep',app],check=True)
        entry = app/'Contents/MacOS/InstallPanel'
        subprocess.run([entry,'--check'], env=env, check=True)
        assert not (home/'.codex').exists()
        subprocess.run([python,'-I','-B',Path(__file__).resolve(),'--isolated',resources],env=env,check=True)
        subprocess.run(['/usr/bin/codesign','--verify','--strict','--deep',app],check=True)
        subprocess.run(['/usr/bin/codesign','--verify','--strict',home/'Applications/Codex 上下文助手.app'],check=True)
        print('Extracted installer and installed helper signatures OK')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--isolated']:
        exercise(Path(sys.argv[2]))
    else:
        check(Path(sys.argv[1]) if len(sys.argv)>1 else
              Path(__file__).resolve().parents[1]/'dist/Codex-Context-Panel-macOS-arm64.zip')
