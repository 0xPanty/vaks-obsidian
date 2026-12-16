"""Offline checks for the optional first-document view and its evidence boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from vaks.common import IntegrityError
from vaks.indexing import index
from vaks.mcp import Bridge, SCHEMAS
from vaks.workspace import Workspace


class BriefSearch(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        notes=Path(tmp.name)/"原件"
        self.run=Path(tmp.name)/"索引"
        notes.mkdir()
        self.places={"hall_a":"东厅","hall_b":"西厅","hall_c":"北厅"}
        for name,place in self.places.items():
            (notes/f"花廊{name}.md").write_text(
                f"---\nvaks_id: {name}\nkind: original\n---\n花廊集合地点在{place}。\n"
                +"不相关。"*150+f"\n花廊集合点为{place}。\n")
        index(notes,self.run,space="园艺",frozen=False,semantic=False)
        self.ws=Workspace.open(self.run,read_only=False,semantic="off")
        self.addCleanup(self.ws.close)
        self.query=dict(question="花廊集合地点",terms="花廊",facets=["花廊",*self.places.values()])

    def search(self,**args):
        return self.ws.invoke("search",dict(self.query,**args))

    def record(self,out,h):
        edits=dict(domain="园艺",subject="花廊",field="集合地点",role="original",
                   value=self.places[h["doc_id"]],valid_from="2024-04-01",
                   recorded_at="2024-04-05",status="confirmed")
        return self.ws.invoke("record",dict(packet_id=out["packet_id"],source=dict(ref=h["ref"]),
                                            edits=edits,confirmed=True))

    def test_ranked_projection_reissues_visible_checklist_only(self):
        full=self.search()
        brief=self.search(brief=True)
        self.assertEqual(len(full["hits"]),6)
        self.assertTrue(brief["brief_applied"])
        self.assertIn("去掉 brief",brief["brief_notice"])
        self.assertEqual(brief["hits"],full["hits"][:2])
        self.assertEqual(brief["next_documents"],[
            {k:h[k] for k in ("doc_id","relative_path","title")} for h in full["hits"][2::2]])
        saved=self.ws.desk.get(brief["packet_id"])
        self.assertEqual(saved["hits"],brief["hits"])
        self.assertEqual(saved["checklist"],brief["checklist"])
        self.assertEqual([x["request"] for x in saved["checklist"]],self.query["facets"])
        self.assertEqual(sum(not x["candidate_refs"] for x in saved["checklist"]),2)
        self.assertEqual({r for x in saved["checklist"] for r in x["candidate_refs"]},{"S1","S2"})
        self.assertEqual(self.search(brief=False)["packet_sha256"],full["packet_sha256"])
        self.assertNotEqual(brief["packet_sha256"],full["packet_sha256"])

    def test_hidden_ref_cannot_expand_check_mark_or_record(self):
        full=self.search()
        brief=self.search(brief=True)
        hidden=full["hits"][2]
        source=dict(ref=hidden["ref"])
        claim=dict(item=1,text="花廊",status="supported",sources=[source])
        for op,args in (("expand",source),("check",dict(claims=[claim])),
                        ("mark",dict(sources=[source],kind="prefer",confirmed=True))):
            with self.subTest(op=op),self.assertRaises(IntegrityError):
                self.ws.invoke(op,dict(packet_id=brief["packet_id"],**args))
        with self.assertRaises(IntegrityError):
            self.record(brief,hidden)
        self.assertFalse((self.run/"personal.sqlite").exists())
        self.assertTrue(self.record(full,hidden)["saved"])

    def test_explicit_change_question_must_not_hide_other_files(self):
        for phrase in ("有更正吗？","有例外吗？","哪些是例外？","延期了吗？","是否順延？",
                       "如有例外请列出","any exceptions?","has it been postponed?"):
            with self.subTest(phrase=phrase):
                out=self.search(brief=True,question="花廊集合地点 "+phrase)
                self.assertFalse(out["brief_applied"])
                self.assertIn("变更",out["brief_notice"])
                self.assertGreater(len({h["doc_id"] for h in out["hits"]}),1)

    def test_keep_all_for_history_registration_and_conflict(self):
        def retained(**args):
            result=self.search(brief=True,**args)
            self.assertFalse(result["brief_applied"])
            self.assertEqual(result["next_documents"],[])
            self.assertEqual(result["hits"],self.search(**args)["hits"])
            return result
        retained(mode="history")
        brief=self.search(brief=True)
        self.record(brief,brief["hits"][0])
        current=retained()
        self.assertEqual(current["reviewed"][0]["status"],"confirmed")
        other=next(h for h in current["hits"] if h["doc_id"]!=brief["hits"][0]["doc_id"] and h["start"]==5)
        self.record(current,other)
        self.assertEqual(retained()["reviewed"][0]["status"],"conflict")

    def test_preserve_personal_mark_coverage(self):
        full=self.search()
        self.ws.invoke("mark",dict(packet_id=full["packet_id"],confirmed=True,kind="prefer",
                                   sources=[dict(ref=h["ref"]) for h in full["hits"][::2]]))
        self.assertTrue(self.search(brief=True)["brief_applied"])
        result=self.search(brief=True,use_memory=True)
        self.assertFalse(result["brief_applied"])
        self.assertEqual(result["diagnostics"]["memory"][0]["complete_positions"],3)
        self.assertEqual(result["hits"],self.search(use_memory=True)["hits"])

    def test_keep_all_for_expired_sources_and_bm25_comparison(self):
        # Exercise the comparison branch without opening the real benchmark.
        ordinary=self.search()
        with patch.object(self.ws,"_baseline",return_value=ordinary.copy()):
            result=self.search(method="bm25",brief=True)
        self.assertFalse(result["brief_applied"])
        self.assertEqual(result["hits"],ordinary["hits"])
        notes=self.ws.snapshot.root
        old=notes/"花廊hall_a.md"
        old.write_text(old.read_text().replace("kind: original","valid_to: 2020-01-01"))
        index(notes,self.run,space="园艺",frozen=False,semantic=False)
        with Workspace.open(self.run,semantic="off") as workspace:
            result=workspace.invoke("search",dict(self.query,brief=True,mode="quote"))
        self.assertTrue(any(h["validity"]=="expired" for h in result["hits"]))
        self.assertFalse(result["brief_applied"])
        self.assertEqual(result["next_documents"],[])

    def test_scope_and_mcp_boolean(self):
        for selected in (["hall_a"],["absent"]):
            result=self.search(brief=True,restrict_to=selected)
            self.assertFalse(result["brief_applied"])
            self.assertEqual(result["next_documents"],[])
        self.assertFalse(SCHEMAS["search"]["properties"]["brief"]["default"])
        bridge=Bridge(self.run,opener=lambda **kw:Workspace.open(semantic="off",**kw))
        self.addCleanup(bridge.close)
        for invalid in (0,1,"true",None):
            with self.assertRaises(ValueError):
                self.search(brief=invalid)
            self.assertTrue(bridge._call("search",dict(self.query,brief=invalid))["isError"])
        response=bridge._call("search",dict(self.query,brief=True))
        self.assertTrue(response["structuredContent"]["brief_applied"])
