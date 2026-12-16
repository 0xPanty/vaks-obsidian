import tempfile
import unittest
from pathlib import Path
from vaks.workspace import Workspace
from vaks.common import IntegrityError
from vaks.indexing import index
from vaks.planning import Request,query_key
from vaks.reviewed import _labels
from vaks.language import norm
from vaks.assist import LocalTerms


class Translator:
    def translate(self,text):
        return "the garden Festival registrations"


class Assist(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base=Path(tmp.name)
        self.src=base/"src"
        self.src.mkdir()
        (self.src/"read.md").write_text("春季读书会报名截止时间？\n报名详情\nGarden Festival registrations for all.")
        self.run=base/"run"
        index(self.src,self.run,space="garden",frozen=False)
        self.w=Workspace.open(self.run,read_only=False,semantic="off")
        self.addCleanup(self.w.close)
        self.w.helper=LocalTerms(Translator)

    def test_mention_span_not_global(self):
        names=["甲项目","甲项目二期"]
        self.assertEqual(_labels(names,norm("甲项目二期目前如何")),names[1:])
        for seq in (names,names[::-1]):
            self.assertEqual(_labels(names,norm("和".join(seq)+"目前的地点分别是什么")),names)
        self.assertFalse(_labels(["IT"],"itinerary"))

    def test_terms_are_queries_only_and_stay_out_of_user_scope(self):
        q="英文原文里说如何登记"
        for method,source in (("vaks","local"),("standard","off"),("fast","off"),("bilingual","local")):
            data=self.w.invoke("search",dict(question=q,method=method))
            info=data["diagnostics"]["assistance"]
            self.assertEqual(info["source"],source)
            self.assertEqual(data["query_key"],"")
            if source=="local":
                self.assertEqual(info["cached"],method=="bilingual")
                self.assertIn("Garden",data["hits"][0]["text"])
                self.assertIn("festival",info["terms"])
        r=self.w.invoke("search",dict(question=q,terms="秋季"))
        self.assertEqual(r["diagnostics"]["assistance"]["source"],"manual")
        self.assertTrue(r["query_key"])
        with self.assertRaises(ValueError):
            self.w.invoke("search",dict(question=q,automatic_terms="other"))

    def test_missing_translator_falls_back(self):
        def fail():
            raise ImportError()
        self.w.helper=LocalTerms(fail)
        r=self.w.invoke("search",dict(question="英文课件春季读书会"))
        self.assertTrue(r["hits"])
        self.assertTrue(r["warnings"])
        self.assertEqual(r["diagnostics"]["assistance"]["source"],"failed")

    def test_review_similar_mark_then_confirm(self):
        q="春季读书会报名截止时间？"
        ask=lambda text:self.w.invoke("search",dict(question=text,use_memory=True,method="fast"))
        result=ask(q)
        save=lambda r:self.w.invoke("mark",dict(packet_id=r["packet_id"],sources=[{"ref":"S1"}],
                                                kind="prefer",confirmed=True))
        mark=save(result)
        future="请问"+q
        r=ask(future)
        self.assertEqual(r["diagnostics"]["memory_state"],"suggested")
        args=dict(packet_id=r["packet_id"],id=mark["id"],revision=mark["revision"])
        with self.assertRaises(IntegrityError):
            self.w.invoke("suggestion",{**args,"id":"unknown"})
        proposed=self.w.invoke("suggestion",args)
        self.assertEqual(proposed["question"],future)
        self.assertEqual(len(self.w.invoke("marks",{})["active"]),1)
        save(proposed)
        self.assertEqual(ask(future)["diagnostics"]["memory_state"],"applied")
        self.w.invoke("revoke",dict(confirmed=True,id=mark["id"],revision=mark["revision"]))
        with self.assertRaises(IntegrityError):
            self.w.invoke("suggestion",args)
        self.assertEqual(ask(future)["diagnostics"]["memory_state"],"applied")

