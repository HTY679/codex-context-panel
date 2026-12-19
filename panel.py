#!/usr/bin/env python3
"""One on-demand, loopback-only Codex context panel per explicitly selected chat."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import plistlib
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser().resolve()
HOST = "127.0.0.1"
IDLE = 12 * 3600
ASSETS = {"/": ("index.html", "text/html"), "/ui.js": ("ui.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/icon.svg": ("icon.svg", "image/svg+xml")}
FIELDS = ("decisions", "done", "todo")


def thread_arg(value):
    if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", value or ""):
        raise ValueError("请在需要查看的本地 Codex 对话中使用 $context-panel。")
    return value


def runtime(home, thread):
    root = home / "cache" / "context-panel"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if root.is_symlink() or root.stat().st_uid != os.getuid():
        raise ValueError("面板的运行目录不可用。")
    root.chmod(0o700)
    return root / (thread_arg(thread) + ".json")


def brief_items(body):
    if not isinstance(body, dict) or set(body) - set(FIELDS):
        raise ValueError("摘要格式错误")
    result = {}
    for key, items in body.items():
        if not isinstance(items, list) or len(items) > 10 or any(
                not isinstance(i, str) or len(i) > 300 for i in items):
            raise ValueError("每项最多十条，每条最多三百字。")
        result[key] = [i.strip() for i in items if i.strip()]
    return result


class Panel:
    def __init__(self, home, thread, reader=None):
        if reader is None:
            from session_data import SessionReader
            reader = SessionReader(home)
        self.thread, self.reader = thread_arg(thread), reader
        self.token = secrets.token_urlsafe(32)
        self.last = time.monotonic()
        self.stopping = False
        self.brief, self.baseline, self.written = {}, {}, None
        self.served = 0
        self.lock = threading.RLock()

    def get_data(self):
        with self.lock:
            obj = self.reader.snapshot(self.thread).copy()
            if obj.get("goals") != self.baseline.get("goals"):
                self.brief = {}
            for key in tuple(self.brief):
                if obj.get(key) != self.baseline.get(key):
                    self.brief.pop(key)
            if set(obj.get("done", [])) & set(self.brief.get("todo", [])):
                self.brief.pop("todo", None)
            if self.brief:
                obj["brief"] = self.brief.copy()
                obj["brief_at"] = self.written
            obj["thread_suffix"] = self.thread[-6:]
            return obj

    def annotate(self, brief):
        clean = brief_items(brief)
        with self.lock:
            self.baseline = self.reader.snapshot(self.thread)
            self.brief, self.written = clean, int(time.time())


class Handler(BaseHTTPRequestHandler):
    server_version = "ContextPanel"
    sys_version = ""

    def setup(self):
        self.request.settimeout(3)
        super().setup()

    def log_message(self, *args):
        pass

    def reply(self, status, data=None, content_type="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'self'; img-src 'self'; connect-src 'self'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def valid_origin(self):
        host = f"{HOST}:{self.server.server_port}"
        return (self.headers.get("Host") == host and
                self.headers.get("Origin") in (None, "http://" + host) and
                self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none"))

    def do_GET(self):
        if self.headers.get("Host") != f"{HOST}:{self.server.server_port}":
            return self.reply(403)
        if self.path not in ASSETS:
            return self.reply(404)
        name, kind = ASSETS[self.path]
        self.reply(200, (ROOT / "web" / name).read_bytes(), kind)

    def do_POST(self):
        app = self.server.panel
        auth = self.headers.get("Authorization", "")
        if not self.valid_origin() or not secrets.compare_digest(
                auth.encode(), ("Bearer " + app.token).encode()):
            return self.reply(403)
        app.last = time.monotonic()
        if self.path == "/ping":
            return self.reply(200, {"ok": True, "views": app.served})
        if self.path == "/stop":
            app.stopping = True
            return self.reply(200, {"ok": True})
        if self.path == "/brief":
            try:
                n = int(self.headers.get("Content-Length", "-1"))
                if not 0 <= n <= 40000:
                    return self.reply(413)
                app.annotate(json.loads(self.rfile.read(n)))
            except (ValueError, TypeError):
                return self.reply(400)
            return self.reply(200, {"ok": True})
        if self.path != "/data":
            return self.reply(404)
        try:
            data = app.get_data()
        except Exception:
            return self.reply(503, {"error": "暂时无法读取本地会话，稍后会自动重试。"})
        self.reply(200, data)
        app.served += 1


def serve(home, thread):
    os.umask(0o077)
    meta = runtime(home, thread)
    with ThreadingHTTPServer((HOST, 0), Handler) as http:
        app = http.panel = Panel(home, thread)
        http.timeout = 0.4
        record = {"port": http.server_port, "token": app.token}
        tmp = meta.with_suffix(".tmp")
        tmp.write_text(json.dumps(record))
        tmp.replace(meta)
        try:
            while not app.stopping and time.monotonic() - app.last < IDLE:
                http.handle_request()
        finally:
            if read_record(meta) == record:
                meta.unlink(missing_ok=True)


def read_record(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def command(info, endpoint, payload=None, *, details=False):
    if not info:
        return False
    conn = None
    try:
        conn = http.client.HTTPConnection(HOST, info["port"], timeout=5)
        conn.request("POST", "/" + endpoint,
                     body=json.dumps(payload, ensure_ascii=False).encode() if payload is not None else b"",
                     headers={"Authorization": "Bearer " + info["token"], "Content-Type": "application/json"})
        res = conn.getresponse()
        data = res.read(1024)
        if details and res.status == 200:
            return json.loads(data)
        return res.status == 200
    except (OSError, http.client.HTTPException, ValueError, KeyError):
        return False
    finally:
        if conn:
            conn.close()


def launch(home, thread, action="open", brief=None):
    meta = runtime(home, thread)
    domain = "gui/" + str(os.getuid())
    label = "local.codex.context-panel." + hashlib.sha256(str(meta).encode()).hexdigest()[:20]
    def unload():
        if sys.platform == "darwin":
            subprocess.run(["/bin/launchctl", "bootout", domain + "/" + label],
                           check=False, capture_output=True)
    with meta.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = read_record(meta)
        if action == "stop":
            if command(current, "stop"):
                for _ in range(40):
                    if not meta.exists():
                        break
                    time.sleep(.05)
            unload()
            meta.unlink(missing_ok=True)
            return None
        if not command(current, "ping"):
            unload()
            meta.unlink(missing_ok=True)
            args = [sys.executable, "-I", "-B", str(ROOT / "panel.py"), "serve",
                    "--home", str(home), "--thread", thread]
            if sys.platform == "darwin":
                # One-shot job in this login session only, never a login item.
                plist = meta.with_suffix(".plist")
                plist.write_bytes(plistlib.dumps(dict(Label=label, ProgramArguments=args,
                                  RunAtLoad=True, KeepAlive=False, ProcessType="Background")))
                try:
                    proc = subprocess.run(["/bin/launchctl", "bootstrap", domain, str(plist)],
                                          capture_output=True, check=False)
                    if proc.returncode:
                        raise ValueError("macOS 未能加载本地面板。错误码 " + str(proc.returncode))
                finally:
                    plist.unlink(missing_ok=True)
            else:
                subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            for _ in range(100):
                current = read_record(meta)
                if command(current, "ping"):
                    break
                time.sleep(.08)
            else:
                raise ValueError("未能启动本地面板，请检查 Python 或会话目录。")
        if brief is not None and not command(current, "brief", brief):
            raise ValueError("任务摘要暂时无法更新。")
        return f"http://{HOST}:{current['port']}/#{current['token']}"


def main():
    p = argparse.ArgumentParser(description="打开当前 Codex 对话的本地上下文面板")
    p.add_argument("action", choices=["open", "stop", "serve", "status"], nargs="?", default="open")
    p.add_argument("--thread", default=os.environ.get("CODEX_THREAD_ID"))
    p.add_argument("--home", type=Path, default=HOME)
    p.add_argument("--brief", action="store_true", help="从标准输入读入本轮整理的任务摘要")
    a = p.parse_args()
    try:
        thread = thread_arg(a.thread)
        if a.action == "status":
            status = command(read_record(runtime(a.home, thread)), "ping", details=True)
            if status:
                print("服务运行中，已响应页面数据请求", status["views"], "次")
            else:
                print("面板服务未启动")
        elif a.action == "serve":
            sys.path.insert(0, str(ROOT))
            serve(a.home, thread)
        else:
            brief = brief_items(json.loads(sys.stdin.read(40001))) if a.brief else None
            url = launch(a.home, thread, a.action, brief)
            if url:
                print(url)
    except (ValueError, OSError) as e:
        p.exit(1, str(e) + "\n")


if __name__ == "__main__":
    main()
