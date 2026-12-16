import tempfile
import unittest
from pathlib import Path
from vaks.common import IntegrityError,open_db
from vaks.vault import Catalog
from vaks.evidence import EvidenceDesk,numeric_literals


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.file=root/"正式通知.md"
        self.file.write_text("---\nvaks_id: test\ndomain: [报名, 教务]\n---\n4 月 1 日\n原件缺失，待核\n增长率 −5%\n名额 1,2\n记作 12 萬\n同上\n")
        db=open_db(":memory:")
        self.addCleanup(db.close)
        catalog=Catalog(db)
        catalog.sync(root,space="练习")
        self.snap=catalog.load()
        self.note=self.snap.notes["test"]
        self.now=12.
        self.desk=EvidenceDesk(self.snap,capacity=2,ttl=5,clock=lambda:self.now)
        self.result={"snapshot":self.snap.fingerprint,"space":"练习","mode":"explain","requested_mode":"explain",
                     "plan":{"domain":"报名","checklist":["这次安排"]},
                     "hits":[self.note.hit(5,9,ref="S1"),self.note.hit(10,10,ref="S2")]}
        self.pid=self.issue()

    def issue(self):
        return self.desk.issue("这次安排",self.result)["packet_id"]

    def claim(self,text,**kw):
        c={"item":1,"status":"supported","text":text,"sources":[{"ref":"S1"}]}
        return self.desk.check(self.pid,[dict(c,**kw)])

    def test_packet_independent_of_caller(self):
        self.result["hits"][0]["text"]="改动"
        self.assertIn("缺失",self.desk.resolve(self.pid,{"ref":"S1"})["text"])
        with self.assertRaises(IntegrityError):
            self.issue()
        self.result["hits"][0]=self.note.hit(5,9,ref="S1")
        self.result["hits"][1]["ref"]="S1"
        with self.assertRaises(IntegrityError):
            self.issue()

    def test_context_flag_cannot_disappear(self):
        answer=self.claim("4 月 1 日",sources=[{"ref":"S1","start":5,"end":5}])
        self.assertEqual("review",answer["citation_status"])
        self.assertTrue(any("上下文" in s for s in answer["items"][0]["review"]))
        self.assertFalse(answer["semantic_verified"])

    def test_preserve_sign_grouping_and_units(self):
        self.assertEqual(numeric_literals("1,2"),{"1","2"})
        self.assertEqual(numeric_literals("1,234,567.00、HK$ 12萬"),{"1234567.00","12万"})
        self.assertEqual(numeric_literals("2024-05-01 至 6-9 日"),{"2024","05","01","6","9"})
        self.assertEqual(numeric_literals("－5％，−5% 和 +5%"),{"-5%","+5%"})
        for text,num in (("增长率 +5%","+5%"),("名额 12","12"),("预算 12 亿","12亿")):
            self.assertTrue(any(num in s for s in self.claim(text)["items"][0]["review"]))

    def test_expansion_is_separate(self):
        more=self.desk.read(self.pid,"S1",before=40,after=40)
        self.assertEqual((more["hit"]["start"],more["hit"]["end"]),(5,10))
        self.assertNotIn("vaks_id",more["hit"]["text"])
        self.assertNotEqual(more["packet_id"],self.pid)
        for row in ({"ref":"S3"},{"ref":"S1","end":10},{"ref":"S2","start":6},
                    {"ref":"S1","quote":"增长率 5%"},{"ref":"S1","text":"原件已核"}):
            with self.assertRaises(IntegrityError):
                self.desk.resolve(self.pid,row)
        h=self.desk.resolve(more["packet_id"],{"ref":"S1","start":10,"end":10,"quote":"同上"})
        self.assertEqual(h["text"],"同上")

    def test_different_domain_or_yaml_not_allowed(self):
        self.result["plan"]["domain"]="教务"
        self.issue()
        self.result["plan"]["domain"]="务"
        with self.assertRaises(IntegrityError):
            self.issue()
        self.result["plan"]["domain"]="教务"
        self.result["hits"]=[self.note.hit(1,5,ref="S1")]
        with self.assertRaises(IntegrityError):
            self.issue()

    def test_stale_expired_and_eviction(self):
        self.issue()
        self.issue()
        with self.assertRaises(IntegrityError):
            self.desk.get(self.pid)
        p=self.issue()
        self.now+=5
        with self.assertRaises(IntegrityError):
            self.desk.get(p)
        p=self.issue()
        self.file.write_text("改了")
        with self.assertRaises(IntegrityError):
            self.desk.read(p,"S1")

    def test_missing_contradiction_and_limit(self):
        self.assertEqual(self.desk.check(self.pid,[])["missing_items"],[1])
        for attrs in (dict(sources=[]),dict(status="missing",limit=None),dict(status="partial",limit=[]),
                      dict(status="conflict",limit="有冲突"),dict(text="“原件已核实”")):
            c={"text":"情况不明",**attrs}
            self.assertEqual(self.claim(**c)["citation_status"],"incomplete")
        m=self.claim("无法确认",status="missing",limit="没有回执",sources=[])
        self.assertEqual(m["citation_status"],"positions_checked")
        self.assertFalse(m["semantic_verified"])

    def test_signed_position_does_not_certify_truth(self):
        m=self.claim("不相干的话",sources=[{"ref":"S2"}])
        self.assertFalse(m["semantic_verified"])
        self.assertEqual(m["citation_status"],"positions_checked")

