from pathlib import Path
from http.client import HTTPConnection
import json
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import panel
from session_data import _Log, _simple_reads
from test_session_data import TID, user, record, token


class Reader:
    def __init__(self):
        self.goals = ["第一项请求"]
        self.todo = ["集成测试"]
        self.done = []

    def snapshot(self, thread):
        assert thread == TID
        return dict(goals=self.goals[:], todo=self.todo[:], done=self.done[:])


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.reader = Reader()
        self.app = panel.Panel(None, TID, self.reader)

    def test_brief_expires(self):
        self.app.annotate({"decisions": ["使用侧栏"], "todo": ["集成测试"]})
        self.assertEqual(self.app.get_data()["brief"]["todo"], ["集成测试"])
        self.reader.done.append("集成测试")
        self.reader.todo = []
        self.assertEqual(self.app.get_data()["brief"], {"decisions":["使用侧栏"]})
        self.reader.goals.insert(0,"另一项请求")
        self.assertNotIn("brief", self.app.get_data())
        with self.assertRaises(ValueError):
            self.app.annotate({"goals": ["误覆盖"]})
        with self.assertRaises(ValueError):
            panel.thread_arg("../another-thread")

    def test_switch_and_invoke(self):
        log = _Log(1, "model")
        log.ingest(user("主目标"))
        log.ingest(token(200000,258400))
        log.ingest(record("event_msg", type="task_started", model_context_window=96000))
        self.assertIsNone(log.result()["used"])
        self.assertIsNone(log.result()["updated"])
        log.ingest(token(500,96000))
        log.ingest(user("用 $context-panel 打开这段对话的右侧上下文面板。"))
        log.ingest(user("用 $context-panel 在摘要里显示上下文。"))
        self.assertEqual(log.result()["goals"],["主目标"])
        self.assertEqual(log.result()["used"],500)
        log.ingest(record("turn_context",model="new"))
        self.assertIsNone(log.result()["used"])

    def test_compound(self):
        directory = Path(__file__).resolve().parent
        with patch.object(Path, "home", return_value=directory.parent):
            self.assertEqual(list(_simple_reads(
                "cat test_panel.py; head -2 test_session_data.py; cat auth.json; cat > missing <<'PY'\ncat test_panel.py", directory.as_uri())),
                ["tests/test_panel.py","tests/test_session_data.py"])

    def test_private_endpoint(self):
        with panel.ThreadingHTTPServer((panel.HOST,0),panel.Handler) as http:
            http.panel = self.app
            t = threading.Thread(target=http.serve_forever, kwargs={"poll_interval":.03}, daemon=True)
            t.start()
            def req(method,path,**headers):
                link = HTTPConnection(panel.HOST,http.server_port,timeout=2)
                try:
                    link.request(method,path,headers=headers)
                    res = link.getresponse()
                    return res.status,res.read(),res.headers
                finally:
                    link.close()
            try:
                auth = dict(Authorization="Bearer "+http.panel.token)
                self.assertEqual(req("GET","/data")[0],404)
                self.assertEqual(req("GET","/../panel.py")[0],404)
                self.assertEqual(req("POST","/data")[0],403)
                self.assertEqual(req("POST","/data",Host="untrusted.example",**auth)[0],403)
                self.assertEqual(req("POST","/data",Origin="https://untrusted.example",**auth)[0],403)
                self.assertEqual(req("POST","/data",Authorization="Bearer "+panel.Panel(None,TID,self.reader).token)[0],403)
                code,content,headers = req("GET","/")
                self.assertEqual(code,200)
                self.assertNotIn(http.panel.token.encode(),content)
                self.assertNotIn(self.reader.goals[0].encode(),content)
                code,content,headers = req("POST","/data",**auth)
                self.assertEqual(code,200)
                self.assertEqual(headers["cache-control"],"no-store")
                self.assertNotIn("Access-Control-Allow-Origin", headers)
                self.assertEqual(json.loads(content)["goals"],self.reader.goals)
                self.assertEqual(req("POST","/data?thread=other",**auth)[0],404)
            finally:
                http.shutdown()
                t.join(timeout=1)

if __name__ == "__main__":
    unittest.main()
