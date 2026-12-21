"""Cross-platform private stdio feed and the native macOS panel controller."""
from __future__ import annotations

import base64
import contextlib
import errno
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import uuid

WINDOWS = sys.platform == 'win32'
if not WINDOWS:
    import fcntl

BASE = Path(__file__).resolve().parent
ROUTE = re.compile(r"/local/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/?")
sys.path.insert(0, str(BASE))
from attribution import PanelLabel
from session_data import SessionReader, local_path, readonly_uri
from git_branches import BranchReader

HOME = local_path(Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser()).resolve()
CACHE = HOME / "cache" / "context-panel"


def active_id(home):
    # Deliberately do not guess from thread recency. No other chat is a fallback.
    try:
        db_path = local_path(home / ".codex-global-state.sqlite")
        with contextlib.closing(sqlite3.connect(readonly_uri(db_path),uri=True,timeout=.04)) as db:
            rows = db.execute("SELECT value FROM settings WHERE key='desktop-last-route-v1' LIMIT 2").fetchall()
        if len(rows) != 1:
            return None
        # Codex persists both a JSON path string and an object with a route
        # field. Both must pass the same exact local ID and window checks.
        value = json.loads(rows[0][0])
        route = value.get("route") if isinstance(value, dict) else value
        if not isinstance(route, str):
            return None
        result = ROUTE.fullmatch(route)
        return result[1] if result else None
    except (OSError,sqlite3.Error,ValueError,TypeError,AttributeError):
        return None


def _windows_title(db, thread, title):
    # An Electron window may have a product suffix. Never fall back to a generic
    # app caption, a substring, the newest thread, or a non-unique conversation.
    title = title.strip()
    bare = re.sub(r' (?:-|—) (?:Codex|ChatGPT)$', '', title)
    if bare.casefold() in ('', 'codex', 'chatgpt', 'new thread', 'new chat', '新对话', '新聊天'):
        return False
    columns = {row[1] for row in db.execute('PRAGMA table_info(threads)')}
    fields = [key for key in ('name', 'title') if key in columns]
    if not fields:
        return False
    condition = ' OR '.join('trim('+key+') IN (?, ?)' for key in fields)
    matches = db.execute('SELECT id FROM threads WHERE '+condition+' LIMIT 2',
                         (title, bare) * len(fields)).fetchall()
    return matches == [(thread,)]


def matches_window(home, thread, title):
    """The last route can briefly lag behind the actual foreground window."""
    if not title:
        return False
    try:
        db_path = local_path(home / "state_5.sqlite")
        with contextlib.closing(sqlite3.connect(readonly_uri(db_path),uri=True,timeout=.05)) as db:
            if WINDOWS:
                return _windows_title(db, thread, title)
            row = db.execute("SELECT name, title FROM threads WHERE id=?",(thread,)).fetchone()
        if not row:
            return False
        names = [n.strip() for n in row if n and n.strip()]
        return any(title.strip() in (name, name + " — ChatGPT", name + " — Codex") for name in names)
    except (OSError,sqlite3.Error,ValueError,TypeError,AttributeError):
        return False


def _english(value):
    """Project the same cached snapshot without translating literal messages or paths."""
    if isinstance(value, PanelLabel):
        return value.english
    if isinstance(value, list):
        return [_english(item) for item in value]
    if isinstance(value, dict):
        return {key: _english(item) for key, item in value.items()}
    return value


class Feed:
    def __init__(self, home, reader=None):
        self.home, self.reader = home, reader or SessionReader(home)
        self.branches = BranchReader(home)
        self.bound = None
        self.serial = 0
        self.data = None
        self.at = 0

    def reply(self, expanded, title, *, english=False):
        current = active_id(self.home)
        if current and not matches_window(self.home, current, title):
            current = None
        if current != self.bound:
            self.bound, self.data = current, None
            self.serial += 1
            return {}  # allow the client route to settle and hide the previous view
        if not current:
            return {}
        if (self.data is None or time.monotonic()-self.at >= 3 or
                (expanded and "composition" not in self.data)):
            data = self.reader.snapshot(current, breakdown=expanded)
            if expanded:
                data["git"] = self.branches.snapshot(current)
            if current != active_id(self.home) or (WINDOWS and not matches_window(self.home, current, title)):
                return {}
            self.data, self.at = data, time.monotonic()
        if not any(self.data.get(k) for k in ("model","capacity","updated")):
            return {}
        result = {k:self.data.get(k) for k in ("model","used","capacity","compactions","updated","cached")}
        result["serial"] = self.serial
        if expanded:
            for key in ("composition", "fileParts", "toolParts", "otherParts", "otherFlags", "timeline", "git"):
                result[key] = self.data.get(key)
            result["trend"] = self.data.get("trend", [])
            for k in ("goals","files","decisions","done","todo"):
                result[k] = self.data.get(k) or []
        return _english(result) if english and expanded else result


def feed():
    source = Feed(HOME)
    for request in sys.stdin:
        try:
            if request.strip() == "hide":
                source.data = None
                source.bound = None
                source.reader = SessionReader(HOME)
                source.branches = BranchReader(HOME)
                out = {}
            else:
                kind, _, encoded = request.rstrip().partition(" ")
                title = base64.b64decode(encoded,validate=True).decode()
                out = source.reply(kind in ("details", "details-en"), title,
                                   english=kind in ("stats-en", "details-en"))
            print(json.dumps(out,ensure_ascii=WINDOWS), flush=True)
        except BrokenPipeError:
            return
        except Exception:
            print("{}", flush=True)


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def status():
    if WINDOWS:
        return {}  # os.kill(pid, 0) does not perform a liveness probe on Windows.
    data = load(CACHE/"summary-state.json")
    if not data or time.time()-data.get("ts",0)>6:
        return {}
    try:
        os.kill(data["pid"],0)
    except (OSError,KeyError,TypeError):
        return {}
    return data


def stop():
    # Revoking the random lease only affects this utility, never other processes.
    (CACHE/"summary-lease").unlink(missing_ok=True)
    for _ in range(40):
        if not status():
            return
        time.sleep(.08)


def _launch(binary, python, token, automatic):
    # Keep all attempts under the controller lock and the original startup budget.
    # Installers also call "auto" and need time to roll back a failed upgrade.
    deadline = time.monotonic() + 5.2
    delays = (0, .25, .8) if automatic else (0,)
    for attempt, delay in enumerate(delays):
        if delay:
            if time.monotonic() + delay >= deadline:
                break
            time.sleep(delay)
            try:
                if (CACHE/"summary-lease").read_text() != token:
                    return  # A stop or a newer controller superseded this start.
            except FileNotFoundError:
                return
            if time.monotonic() >= deadline:
                break
        try:
            proc = subprocess.Popen([str(binary),str(CACHE),token,python,str(BASE/"summary.py")],
                 stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                 start_new_session=True,close_fds=True,env={**{k:os.environ[k] for k in
                 ("HOME","PATH","USER","TMPDIR","LANG","LOGNAME","__CF_USER_TEXT_ENCODING") if k in os.environ},
                 "CODEX_HOME":str(HOME)})
        except OSError as exc:
            if attempt+1 == len(delays) or exc.errno not in (
                    errno.EAGAIN, errno.EINTR, errno.ETXTBSY, errno.EBUSY, errno.ENOENT):
                raise
            continue
        while True:
            info = status()
            if proc.poll() is not None:
                break  # Confirmed exit before a live heartbeat.
            if info.get("pid") == proc.pid:
                if automatic and not info.get("trusted"):
                    stop()
                    raise SystemExit("自动启动的摘要程序没有辅助功能权限")
                # Waiting for Summary or the conversation route is a healthy startup.
                print(json.dumps(info, ensure_ascii=False))
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SystemExit("摘要视图未响应，请检查辅助功能权限和 Codex 窗口。")
            time.sleep(min(.08, remaining))
    raise SystemExit("摘要视图未响应，请检查辅助功能权限和 Codex 窗口。")


def run(action):
    os.umask(0o077)
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    if CACHE.is_symlink() or CACHE.stat().st_uid != os.getuid():
        raise SystemExit("运行目录不可用")
    with (CACHE/"summary-controller.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if action == "auto":
            existing=status()
            if existing and existing.get("trusted"):
                return
            if existing:
                stop()
        if action in ("stop","restart"):
            stop()
        if action == "stop":
            print("已停止摘要视图" if not status() else "正在停止")
            return
        if action == "status" or (status() and action!="restart"):
            print(json.dumps(status(),ensure_ascii=False))
            return
        if action not in ("start","restart","auto"):
            raise SystemExit("用法：summary.py start | status | stop | restart")
        binary = BASE/"ContextSummary"
        if not binary.is_file():
            raise SystemExit("请先运行 install.py 编译摘要视图")
        token = uuid.uuid4().hex
        (CACHE/"summary-lease").write_text(token)
        # Keep the data feed on the same Python ABI as the invoking controller.
        runtime = BASE / "runtime" / "bin" / "python3.13"
        python = str(runtime) if (BASE/"runtime").is_dir() else sys.executable
        _launch(binary, python, token, action == "auto")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv)>1 else "start"
    if action == "feed":
        feed()
    elif WINDOWS:
        raise SystemExit("请通过 Windows 版上下文面板管理启动和退出。")
    elif action == "restart" and "--via-agent" in sys.argv:
        import autostart
        if not autostart.state().get("trusted"):
            raise SystemExit("需先允许自动启动助手的辅助功能权限")
        # Release the old instance and its controller lock before the observer starts the new binary.
        with (CACHE/"summary-controller.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            stop()
        autostart.main("reload")
        for _ in range(50):
            current=status()
            if current.get("trusted"):
                print(json.dumps(current))
                break
            time.sleep(.1)
        else:
            raise SystemExit("后台启动未能通过校验。")
    else:
        run(action)
