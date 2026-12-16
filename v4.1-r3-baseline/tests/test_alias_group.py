"""Synthetic ledger/ordinary-search tests. No models or user notes are needed."""
import tempfile
import unittest
from pathlib import Path
from vaks.indexing import index
from vaks.search import Engine,Request
from vaks.workspace import state
from vaks.reviewed import ReviewMap


class AliasGroup(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base=Path(self.temp.name)
        root=base/"synthetic"
        root.mkdir()
        self.index=base/"catalog"
        for doc,text,domain in [
            ("night","栀子社夜班（常青 / BAY）场地为沉香馆，场地负责人是田林。","port"),
            ("day","榉木社白班（常青 / Bay）场地为青石滩，联系人为禾玉。","port"),
            ("cancel","栀子社夜班撤回原定沉香馆的场地安排。","port"),
            ("change","栀子社夜班场地改为琢园。","port"),
            ("lake","风铃社（常青 / Bay）场地是湖心亭。","lake"),
        ]:
            (root/(doc+".md")).write_text(f"---\nvaks_id: {doc}\nkind: original\ndomain: {domain}\n---\n{text}\n")
        index(root,self.index,space="port",frozen=False)
        self.engine=Engine.load(self.index,semantic="off")

    def add(self,rid,doc,subject,field,value,aliases=(),*,start="2023-01-01",end=None,domain="port",
            supersedes=(),status="confirmed",recorded=None):
        source=self.engine.snapshot.notes[doc].anchor(6,6)
        row=dict(id=rid,domain=domain,subject=subject,field=field,value=value,aliases=list(aliases),
                 status=status,role="original",valid_from=start,valid_to=end,recorded_at=recorded or start,
                 anchors=[source],supersedes=list(supersedes))
        with state(self.index,self.engine.snapshot,write=True) as (_,ledger):
            ledger.add([row])

    def query(self,text,mode="current",**opts):
        req=Request(question=text,mode=mode,**opts)
        with state(self.index,self.engine.snapshot) as (_,ledger):
            view=ReviewMap(ledger,req)
            out=self.engine.search(req)
            view.apply(out,self.engine)
            return out

    def assert_ambiguous(self,out,fields):
        answers=out["reviewed"]
        self.assertEqual(sorted(r["field"] for r in answers),sorted(fields))
        for r in answers:
            self.assertEqual((r["status"],r["reason"],r["value"],r["refs"]),("conflict","ambiguous",None,[]))
            self.assertIn("完整名称",r["answer"])
        self.assertTrue(any("完整名称" in w for w in out["warnings"]))

    def assert_values(self,out,values):
        self.assertEqual(sorted((x["status"],x["value"]) for x in out["reviewed"]),
                         sorted(("confirmed",v) for v in values))

    def pair(self):
        self.add("a","night","栀子社夜班","场地","沉香馆",["常青","BAY"])
        self.add("b","day","榉木社白班","场地","青石滩",["常青","Bay"])

    def test_case_width_and_exact_collision(self):
        self.pair()
        for label in ("BAY","Bay","bay","ＢＡＹ","常青"):
            with self.subTest(label=label):
                out=self.query(label+"的场地？")
                self.assert_ambiguous(out,["场地"])
                self.assertFalse({"night","day"}.intersection(r["doc_id"] for r in out["hits"]))
        self.assert_values(self.query("栀子社夜班与榉木社白班的场地？"),["沉香馆","青石滩"])

    def test_disjoint_fields_are_not_a_composite_subject(self):
        self.add("a","night","栀子社夜班","场地","沉香馆",["常青","BAY"])
        self.add("b","day","榉木社白班","联系人","禾玉",["常青","Bay"])
        for label in ("常青","bay"):
            for mode in ("current","auto","requirements"):
                self.assert_ambiguous(self.query(label+"的场地和联系人是什么？",mode),["场地","联系人"])
            self.assert_ambiguous(self.query(label+"的联系人？"),["联系人"])
        self.assert_values(self.query("栀子社夜班的场地和榉木社白班的联系人？"),["沉香馆","禾玉"])

    def test_retracted_original_alias_cannot_switch_to_another_owner(self):
        self.pair()
        self.add("z","cancel","栀子社夜班","场地",None,start="2023-05-01",status="retracted",supersedes=["a"])
        for label in ("常青","bay"):
            self.assert_ambiguous(self.query(label+"的场地？"),["场地"])
        self.assert_values(self.query("榉木社白班场地"),["青石滩"])
        self.assertEqual(self.query("栀子社夜班场地")["reviewed"][0]["status"],"retracted")
        for mode in ("history","quote"):
            out=self.query("常青的场地",mode)
            self.assertFalse(out.get("reviewed"))
            self.assertTrue(any("沉香馆" in h["text"] and h["doc_id"]=="night" for h in out["hits"]))
        with state(self.index,self.engine.snapshot) as (_,ledger):
            past=ledger.ask("port","栀子社夜班","场地",effective_on="2023-04-30")
            current=ledger.ask("port","栀子社夜班","场地",effective_on="2023-05-01")
            self.assertEqual((past["value"],current["status"]),("沉香馆","retracted"))

    def test_retraction_after_correction_protects_ancestors(self):
        self.pair()
        self.add("c","change","栀子社夜班","场地","琢园",start="2023-03-01",supersedes=["a"])
        self.add("z","cancel","栀子社夜班","场地",None,start="2023-05-01",status="retracted",supersedes=["c"])
        self.assert_ambiguous(self.query("常青的场地？"),["场地"])

    def test_temporal_boundaries_and_unconfirmed(self):
        self.add("a","night","栀子社夜班","场地","沉香馆",["常青"])
        self.add("b","day","榉木社白班","场地","青石滩",["常青"],end="2023-05-01")
        self.add("c","day","榉木社白班","场地","青石滩",["常青"],start="2099-01-01",recorded="2023-01-01")
        self.add("d","day","榉木社白班","场地","青石滩",["常青"],recorded="2099-01-01")
        self.add("e","day","榉木社白班","联系人","禾玉",["常青"],status="pending")
        self.assert_values(self.query("常青的场地？"),["沉香馆"])
        with state(self.index,self.engine.snapshot) as (_,ledger):
            for day,expected in (("2023-04-30","conflict"),("2023-05-01","confirmed")):
                self.assertEqual(ledger.ask("port","常青","场地",effective_on=day)["status"],expected)

    def test_scope_and_restricted_documents(self):
        self.pair()
        self.add("l","lake","风铃社","场地","湖心亭",["常青","Bay"],domain="lake")
        self.assert_values(self.query("常青的场地？",domain="lake"),["湖心亭"])
        self.assert_ambiguous(self.query("常青的场地？",domain="port"),["场地"])
        out=self.query("bay 的场地？",restrict_to=["night"])
        self.assertFalse(any(x["status"]=="confirmed" for x in out.get("reviewed",[])))
        self.assertTrue(all(x["doc_id"]=="night" for x in out["hits"]))
        self.assertTrue(any("完整名称" in w for w in out["warnings"]))

    def test_shared_line_and_nested_field(self):
        self.add("a","night","栀子社夜班","场地","沉香馆",["常青","BAY"])
        self.add("b","night","栀子社夜班","场地负责人","田林",["常青","BAY"])
        out=self.query("常青的场地和场地负责人")
        self.assert_values(out,["沉香馆","田林"])
        self.assertEqual([r["refs"] for r in out["reviewed"]],[["S1"],["S1"]])
        self.assert_values(self.query("常青的场地负责人"),["田林"])

    def test_nested_full_name_does_not_match_substring_alias(self):
        self.add("a","night","栀子社夜班","场地","沉香馆",["栀子"])
        self.add("b","day","榉木社白班","场地","青石滩",["栀子"])
        self.assert_values(self.query("栀子社夜班场地"),["沉香馆"])
        out=self.query("栀子和栀子社夜班的场地")
        self.assertEqual({x["subject"]:x["status"] for x in out["reviewed"]},
                         {"栀子":"conflict","栀子社夜班":"confirmed"})

    def test_expired_withdrawal_does_not_claim_a_name(self):
        self.pair()
        self.add("z","cancel","栀子社夜班","场地",None,start="2023-05-01",end="2023-06-01",
                 status="retracted",supersedes=["a"])
        self.assert_values(self.query("常青的场地"),["青石滩"])

    def test_case_variants_same_owner_distinct_fields(self):
        self.add("a","night","栀子社夜班","场地","沉香馆",["BAY"])
        self.add("b","night","栀子社夜班","场地负责人","田林",["Bay"])
        out=self.query("bay 的场地和场地负责人")
        self.assert_values(out,["沉香馆","田林"])
        self.assertFalse(any("完整名称" in w for w in out["warnings"]))

    def test_ambiguous_short_name_without_exact_field_is_flagged(self):
        self.pair()
        out=self.query("常青是在哪里集合？")
        self.assertFalse(out.get("reviewed"))
        self.assertTrue(any("完整名称" in w for w in out["warnings"]))


    def test_explicitly_selected_files_do_not_settle_a_name_conflict(self):
        self.pair()
        for ids in (["day","night"],["night"]):
            r=self.query("常青场地",restrict_to=ids)
            self.assert_ambiguous(r,["场地"])
            self.assertFalse({"day","night"}.intersection(h["doc_id"] for h in r["hits"]))

    def test_parenthesis_is_not_another_project(self):
        self.add("a","night","栀子社夜班","场地","沉香馆",["常青","BAY"])
        self.add("b","day","榉木社白班","联系人","禾玉",["常青","Bay"])
        self.assert_values(self.query("栀子社夜班（ＢＡＹ）的场地？"),["沉香馆"])
        self.assert_values(self.query("榉木社白班 (常青) 的联系人？"),["禾玉"])
        r=self.query("栀子社夜班（BAY）的联系人？")
        self.assertFalse(any(a["status"]=="confirmed" for a in r.get("reviewed",[])))
        self.assertTrue(any("未登记" in w for w in r["warnings"]))
        self.assertFalse(any(h["doc_id"]=="day" for h in r["hits"]))
        r=self.query("栀子社夜班（BAY）的场地和 BAY 的联系人？")
        self.assertTrue(any(a["status"]=="conflict" for a in r["reviewed"]))

    def test_contradictory_parenthesis_does_not_confirm_either(self):
        self.add("a","night","栀子社夜班","场地","沉香馆",["Night Class"])
        self.add("b","day","榉木社白班","场地","青石滩",["Day Class"])
        r=self.query("栀子社夜班（Day Class）的场地？")
        self.assertFalse(any(a["status"]=="confirmed" for a in r.get("reviewed",[])))
        self.assertTrue(any("括号" in w for w in r["warnings"]))


    def test_confirming_one_field_never_entitles_the_whole_line(self):
        from vaks.workspace import Workspace
        self.add("a","night","栀子社夜班","场地","沉香馆",["常青"])
        self.add("b","night","栀子社夜班","场地负责人","田林",["常青"])
        self.add("z","cancel","栀子社夜班","场地",None,start="2023-05-01",status="retracted",supersedes=["a"])
        with Workspace.open(self.index,semantic="off") as w:
            r=w.invoke("search",dict(question="栀子社夜班的场地负责人",method="fast",mode="current"))
            self.assert_values(r,["田林"])
            pid,ref=r["packet_id"],r["reviewed"][0]["refs"][0]
            claim=dict(item=1,status="supported",text="场地为沉香馆",sources=[dict(ref=ref)])
            check=w.invoke("check",dict(packet_id=pid,claims=[claim]))
            self.assertNotEqual(check["citation_status"],"positions_checked")
            self.assertTrue(any("同一" in note for note in check["items"][0]["review"]))
            self.assertTrue(any("同一" in msg for msg in r["warnings"]))
            more=w.invoke("expand",dict(packet_id=pid,ref=ref))
            check=w.invoke("check",dict(packet_id=more["packet_id"],claims=[claim]))
            self.assertTrue(any("同一" in note for note in check["items"][0]["review"]))

    def test_explicit_scope_cannot_use_memory_to_break_a_tie(self):
        from vaks.workspace import Workspace
        with Workspace.open(self.index,semantic="off",read_only=False) as w:
            req=dict(question="常青的场地？",method="fast",mode="current",
                     restrict_to=["day","night"],use_memory=True)
            before=w.invoke("search",req)
            hit=next(h for h in before["hits"] if h["doc_id"]=="day")
            w.invoke("mark",dict(packet_id=before["packet_id"],confirmed=True,kind="prefer",
                                  sources=[dict(ref=hit["ref"])]))
            self.assertTrue(w.invoke("search",req)["diagnostics"]["memory"])
            self.pair()
            after=w.invoke("search",req)
            self.assert_ambiguous(after,["场地"])
            self.assertFalse(after["diagnostics"]["memory"])
            self.assertEqual(after["diagnostics"]["withheld_marks"],1)

if __name__=="__main__":
    unittest.main()
