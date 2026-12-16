import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from tools.playground import prepare,SPACE,GUIDE,QUESTIONS
from vaks.workspace import Workspace


class ChangeHints(unittest.TestCase):
    def setUp(self):
        root=TemporaryDirectory()
        self.addCleanup(root.cleanup)
        run=prepare(Path(root.name).resolve())
        self.w=Workspace.open(run,semantic="off",read_only=False)
        self.addCleanup(self.w.close)
        self.req=dict(question=QUESTIONS[0][1],method="fast",mode="auto",use_memory=True)

    def test_unconfirmed_notice_prompts_review_not_automatic_acceptance(self):
        r=self.w.invoke("search",self.req)
        msg=r["reviewed"][0]
        self.assertEqual(msg["value"],"南草坪")
        self.assertEqual(r["diagnostics"]["withheld_marks"],1)
        self.assertEqual([h["doc_id"] for h in r["hits"] if h["ref"] in msg["check_also"]],["extra"])
        self.assertTrue(any("变更线索" in w for w in r["warnings"]))
        claim=dict(item=1,text="集合地点为南草坪",status="supported",sources=[dict(ref=msg["refs"][0])])
        c=self.w.invoke("check",dict(packet_id=r["packet_id"],claims=[claim]))
        self.assertTrue(any("变更线索" in v for v in c["items"][0]["review"]))
        source=dict(ref=msg["check_also"][0])
        args=dict(packet_id=r["packet_id"],source=source,confirmed=True,withdraw=False,replaces=["change"],
                  edits=dict(subject=GUIDE["subject"],field=GUIDE["field"],value="西穹顶",domain=SPACE,
                      role="original",status="confirmed",valid_from="2025-03-01",recorded_at="2025-03-02"))
        self.w.invoke("preview",args)
        self.assertEqual(self.w.invoke("search",self.req)["reviewed"][0]["value"],"南草坪")
        self.w.invoke("record",args)
        after=self.w.invoke("search",self.req)
        self.assertEqual(after["reviewed"][0]["value"],"西穹顶")
        self.assertNotIn("check_also",after["reviewed"][0])
        short=self.w.invoke("search",dict(self.req,question=QUESTIONS[1][1]))
        self.assertEqual(short["reviewed"][0]["status"],"conflict")
        self.assertFalse(any("变更线索" in w for w in after["warnings"]))

    def test_two_dates_and_conflicting_names(self):
        for date,expected in (("known","北观星台"),("after","南草坪")):
            obj=self.w.invoke("timeline",dict(domain=SPACE,subject=GUIDE["subject"],field=GUIDE["field"],
                                  effective_on=GUIDE["before"],known_on=GUIDE[date]))
            self.assertEqual(obj["value"],expected)
        self.assertEqual(self.w.invoke("search",dict(self.req,question=QUESTIONS[1][1]))["reviewed"][0]["status"],"conflict")
        self.assertNotIn("check_also",self.w.invoke("search",dict(self.req,restrict_to=["change"]))["reviewed"][0])
        self.assertIn("志愿者可免",self.w.invoke("search",dict(self.req,question=QUESTIONS[2][1]))["hits"][0]["text"])

