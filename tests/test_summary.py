"""Use a temporary UI route database and synthetic window titles."""
from pathlib import Path
import sys
import tempfile
import sqlite3
import json
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from summary import Feed, active_id

A = "00000000-0000-0000-0000-000000000001"
B = "00000000-0000-0000-0000-000000000002"


class FakeReader:
    def __init__(self):
        self.lookups = []

    def snapshot(self, thread, *, breakdown=False):
        self.lookups.append((thread,breakdown))
        data = dict(model="mock",used=45,cached=33,trend=[22,45],capacity=125,compactions=3,goals=[thread])
        if breakdown:
            data["composition"] = dict(user=4,assistant=2,files=11,tools=5,other=23)
            data["fileParts"] = [dict(name="a.py",tokens=11)]
            data["toolParts"] = [dict(name="run",tokens=5)]
            data["otherParts"] = dict(skills=11,unknown=12)
            data["timeline"] = dict(goals=[dict(text=thread,at="")],done=[],decisions=[])
        return data


class FollowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.db = sqlite3.connect(self.home/".codex-global-state.sqlite")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE settings(key,value)")
        threads = sqlite3.connect(self.home/"state_5.sqlite")
        self.addCleanup(threads.close)
        threads.execute("CREATE TABLE threads (id,name,title)")
        threads.executemany("INSERT INTO threads VALUES (?,?,?)",[(A,"甲","甲"),(B,"乙","乙")])
        threads.commit()
        self.select("/local/"+A)
        self.source=Feed(self.home,FakeReader())

    def select(self,route,add=False):
        if not add:
            self.db.execute("DELETE FROM settings")
        self.db.execute("INSERT INTO settings VALUES ('desktop-last-route-v1',?)",(json.dumps({"route":route}),))
        self.db.commit()

    def test_settle_and_follow(self):
        self.assertEqual(self.source.reply(False,"甲"),{})
        stats=self.source.reply(False,"甲")
        self.assertEqual(stats["used"],45)
        self.assertNotIn("goals",stats)
        self.assertNotIn("trend", stats)
        self.assertNotIn("composition", stats)
        for k in ("fileParts","toolParts","otherParts","timeline","git"):
            self.assertNotIn(k, stats)
        self.assertEqual(stats["cached"],33)
        self.assertEqual(self.source.reply(True,"甲")["trend"],[22,45])
        self.assertEqual(self.source.reply(True,"甲")["goals"],[A])
        self.assertEqual(self.source.reply(True,"甲")["composition"]["files"],11)
        self.assertEqual(self.source.reply(True,"甲")["fileParts"][0]["tokens"],11)
        self.assertEqual(self.source.reply(True,"甲")["toolParts"][0]["name"],"run")
        self.assertEqual(self.source.reply(True,"甲")["otherParts"]["skills"],11)
        self.assertEqual(self.source.reply(True,"甲")["timeline"]["goals"][0]["text"], A)
        self.assertNotIn("composition", self.source.reply(False,"甲"))
        self.assertEqual(self.source.reply(True,"乙"),{})
        self.select("/local/"+B)
        self.assertEqual(self.source.reply(True,"乙"),{})
        detail=self.source.reply(True,"乙")
        self.assertNotEqual(stats["serial"],detail["serial"])
        self.assertEqual(detail["goals"],[B])
        self.assertIsNone(detail["git"])
        self.assertEqual(detail["timeline"]["goals"][0]["text"],B)
        self.assertEqual(self.source.reader.lookups,[(A,False),(A,True),(B,True)])

    def test_ambiguous_or_unrelated(self):
        self.select("/local/"+B,add=True)
        self.assertIsNone(active_id(self.home))
        self.assertEqual(self.source.reply(True,"甲"),{})
        self.select("/settings")
        self.assertEqual(self.source.reply(False,"甲"),{})
        self.select("/local/"+A)
        self.assertEqual(self.source.reply(True,"乙"),{})
        self.assertEqual(self.source.reply(True,"乙"),{})
        self.assertFalse(self.source.reader.lookups)

    def test_route_formats_during_startup_and_thread_switch(self):
        def write(value):
            self.db.execute("UPDATE settings SET value=?", (json.dumps(value),))
            self.db.commit()

        for value in (None, 42, [], {"route":False}, {}, "/settings", "/local/"+A+"?x"):
            write(value)
            self.assertIsNone(active_id(self.home))
        write("/local/"+A)
        self.assertEqual(self.source.reply(False,"甲"),{})
        first=self.source.reply(False,"甲")
        self.assertEqual(first["used"],45)
        self.select("/local/"+A)
        self.assertEqual(self.source.reply(False,"甲"),first)
        write("/local/"+B)
        self.assertEqual(self.source.reply(True,"甲"),{})
        self.assertEqual(self.source.reply(True,"乙"),{})
        self.assertEqual(self.source.reply(True,"乙")["goals"],[B])
        self.assertEqual(self.source.reader.lookups,[(A,False),(B,True)])
