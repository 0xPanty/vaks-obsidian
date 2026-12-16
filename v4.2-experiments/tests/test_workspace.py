"""Full local integration including explicit human confirmation and re-open."""
from __future__ import annotations
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime
from subprocess import check_output
import sys
import json

from vaks.common import IntegrityError,open_db,VAULT_TIMEZONE
from vaks.workspace import Workspace
from vaks.indexing import index
from vaks.timeline import _recorded


class Application(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base=Path(tmp.name)
        self.notes=base/"笔记"
        self.run=base/"缓存"
        self.notes.mkdir()
        self.file=self.notes/"花廊通知.md"
        self.file.write_text("---\nvaks_id: flowers\nkind: original\ndomain: 园艺\n---\n花廊報名截止 2024-05-18。\n2025年花廊報名截止 2024-12-31。\n花展报名截止 2024年4月25日。\n")
        self.other=self.notes/"其他.md"
        self.other.write_text("---\nvaks_id: other\ndomain: 美术\n---\n花廊报名截止 2024-05-09。\n")
        self.sync()
        self.ws=self.open(False)
        self.ask=dict(question="花廊报名日期",domain="园艺",mode="requirements")

    def sync(self):
        return index(self.notes,self.run,space="展务",frozen=False,semantic=False)

    def open(self,read_only=True):
        w=Workspace.open(self.run,semantic="off",read_only=read_only)
        self.addCleanup(w.close)
        return w

    def find(self,**kwargs):
        out=self.ws.invoke("search",dict(self.ask,**kwargs))
        self.assertEqual({r["doc_id"] for r in out["hits"]},{"flowers"})
        return out

    def point(self,r,line):
        return dict(ref=next(h["ref"] for h in r["hits"] if h["start"]<=line<=h["end"]),start=line,end=line)

    def test_reads_scope_and_no_hidden_log(self):
        self.assertEqual(self.ws.invoke("health",{})["domains"],["园艺","美术"])
        out=self.find()
        self.assertEqual(out["diagnostics"]["memory_state"],"off")
        self.assertEqual(self.ws.invoke("search",dict(self.ask,domain="园"))["hits"],[])
        self.assertEqual(self.ws.invoke("search",dict(self.ask,restrict_to=["other"]))["hits"],[])
        self.assertFalse((self.run/"personal.sqlite").exists())
        self.assertEqual(set(self.notes.iterdir()),{self.file,self.other})
        with self.assertRaises(IntegrityError):
            self.ws.invoke("search",dict(self.ask,method="bm25"))
        with self.assertRaises(IntegrityError):
            index(self.notes,self.notes/"nested",space="展务",frozen=False)
        self.assertFalse((self.notes/"nested").exists())

    def test_confirm_only_from_issued_packet_and_generation(self):
        res=self.find()
        mark=dict(packet_id=res["packet_id"],sources=[self.point(res,6)],kind="prefer",confirmed=True)
        with self.assertRaises(IntegrityError):
            self.ws.invoke("mark",dict(mark,confirmed=1))
        with self.assertRaises(IntegrityError):
            self.open().invoke("mark",mark)
        item=self.ws.invoke("mark",mark)
        read=self.open()
        self.assertEqual(read.invoke("search",self.ask)["diagnostics"]["memory"],[])
        self.assertEqual(read.invoke("search",dict(self.ask,use_memory=True))["diagnostics"]["memory"][0]["positions"],1)
        self.assertFalse(read.invoke("search",dict(self.ask,use_memory=True,mode="quote"))["diagnostics"]["memory"])
        cmd=dict(id=item["id"],revision=item["revision"],confirmed=True)
        self.ws.invoke("revoke",cmd)
        self.assertEqual(self.find(use_memory=True)["diagnostics"]["memory_state"],"unmatched")
        replacement=self.ws.invoke("mark",dict(mark,renew=True))
        with self.assertRaises(IntegrityError):
            self.ws.invoke("revoke",cmd)
        self.assertEqual(self.ws.invoke("marks",{"domain":"园艺"})["active"],[replacement])

    def test_truncated_date_cannot_become_fact(self):
        r=self.find()
        key=dict(domain="园艺",subject="花廊",field="截止日期")
        def form(line,value):
            return dict(confirmed=True,packet_id=r["packet_id"],source=self.point(r,line),
                  edits=dict(**key,role="original",value=value,valid_from="2024-04-01",
                             recorded_at="2024-04-05",status="confirmed"))
        for line,value in ((6,"05-18"),(6,"2024-05-1"),(7,"2025年"),(6,"2024-05-17")):
            for name in ("preview","record"):
                with self.assertRaises(IntegrityError):
                    self.ws.invoke(name,form(line,value))
        self.assertFalse((self.run/"personal.sqlite").exists())
        valid=form(6,"2024-05-18")
        self.assertFalse(self.ws.invoke("preview",valid)["saved"])
        self.assertFalse((self.run/"personal.sqlite").exists())
        self.assertEqual(self.ws.invoke("record",valid)["summary"]["added"],1)
        self.assertEqual(self.ws.invoke("record",valid)["summary"]["duplicates"],1)
        view=self.open()
        answer=view.invoke("timeline",key)
        self.assertEqual(answer["timezone"],VAULT_TIMEZONE)
        self.assertEqual(answer["value"],"2024-05-18")
        self.assertIsNone(view.invoke("timeline",dict(key,known_on="2024-04-03"))["value"])
        with self.assertRaises(IntegrityError):
            self.ws.invoke("preview",form(8,"2024-04-25"))
        r=self.find()
        iso=form(8,"2024-04-25")
        self.assertEqual(self.ws.invoke("preview",iso)["event"]["value"],"2024-04-25")
        self.file.write_text(self.file.read_text()+"其他更改\n")
        self.assertIsNone(view.invoke("timeline",key)["value"])
        self.assertGreater(self.ws.invoke("impact",{})["count"],0)

    def test_refresh_blocks_stale_session(self):
        r=self.find()
        self.file.write_text(self.file.read_text()+"新的内容\n")
        with self.assertRaises(IntegrityError):
            self.ws.invoke("expand",dict(packet_id=r["packet_id"],ref="S1"))
        self.sync()
        with self.assertRaises(IntegrityError):
            self.find()
        self.assertEqual(self.open().invoke("health",{})["generation"],2)

    def test_host_timezone_does_not_change_cutoff(self):
        code='from vaks.timeline import _recorded as d;print(d("2024-09-28T16:00:00Z"),d("2024-09-29"))'
        rows=[check_output([sys.executable,"-B","-c",code],env=dict(os.environ,TZ=tz))
              for tz in ("Asia/Shanghai","America/New_York","UTC")]
        self.assertEqual(rows[0],rows[1])
        self.assertEqual(rows[1],rows[2])
        self.assertEqual(_recorded("2024-09-28T16:00:00Z"),_recorded("2024-09-29"))

