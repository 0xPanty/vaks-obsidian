import unittest
import tempfile
from pathlib import Path
from vaks.common import IntegrityError
from vaks.indexing import index
from vaks.workspace import Workspace,state
from vaks.intake import suggest,review
from vaks.planning import classify


class Reviewed(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)/"md"
        self.folder.mkdir()
        self.run=Path(tmp.name)/"run"
        self.write("north","香草节集合地点为东厅。\n香草节义工服装要求是薄荷绿围裙。\n其他说明和例外。")
        self.write("west","香草节集合地点改为西厅。")
        self.write("cancel","香草节的西厅安排已撤销。")
        self.sync()

    def write(self,name,text,header=""):
        (self.folder/(name+".md")).write_text("---\nvaks_id: "+name+"\nkind: original\n"+header+"---\n"+text+"\n")

    def sync(self):
        index(self.folder,self.run,space="garden",frozen=False)
        self.w=Workspace.open(self.run,semantic="off",read_only=False)
        self.addCleanup(self.w.close)

    def event(self,rid,value,target=None,*,active="2022-02-01",status="confirmed",end=None):
        p=self.w.snapshot.notes[rid]
        info=dict(id=rid,role="original",status=status,domain="garden",subject="香草节",field="集合地点",
                  value=value,valid_from=active,valid_to=end,recorded_at=active,anchors=[p.anchor(5,5)],
                  supersedes=[target] if target else [])
        with state(self.run,self.w.snapshot,write=True) as (_,tl):
            tl.add([info])

    def ask(self,q="香草节的集合地点现在在哪里",mode="current",**kw):
        return self.w.invoke("search",dict(question=q,mode=mode,method="fast",use_memory=True,**kw))

    def mark(self,r,d):
        h=next(h for h in r["hits"] if h["doc_id"]==d)
        return self.w.invoke("mark",dict(packet_id=r["packet_id"],confirmed=True,kind="prefer",
                     sources=[{"ref":h["ref"],"start":5,"end":5}]))

    def test_formal_change_outranks_history_and_mark(self):
        self.event("north","东厅")
        r=self.ask()
        self.mark(r,"north")
        self.assertTrue(self.ask()["diagnostics"]["memory"])
        self.event("west","西厅","north",active="2022-03-01")
        with self.assertRaises(IntegrityError):
            self.w.invoke("expand",{"packet_id":r["packet_id"],"ref":"S1"})
        fresh=self.ask()
        self.assertEqual(fresh["hits"][0]["doc_id"],"west")
        self.assertEqual(fresh["reviewed"][0]["value"],"西厅")
        self.assertEqual(fresh["diagnostics"]["memory"],[])
        self.assertEqual(fresh["diagnostics"]["withheld_marks"],1)
        self.assertTrue(any("东厅" in h["text"] for h in self.ask(mode="history")["hits"]))
        self.mark(fresh,"west")
        self.event("cancel",None,"west",status="retracted",active="2022-05-20")
        now=self.ask()
        self.assertEqual(now["reviewed"][0]["status"],"retracted")
        self.assertEqual(now["diagnostics"]["memory"],[])
        self.assertTrue(all("改为西厅" not in h["text"] for h in now["hits"]))

    def test_keep_unaffected_sibling_without_leaking_old_line(self):
        self.event("north","东厅")
        self.event("west","西厅","north",active="2022-03-01")
        r=self.ask("义工服装要求是什么？",mode="requirements")
        kept=next(h for h in r["hits"] if "薄荷绿" in h["text"])
        self.assertGreater(kept["start"],5)
        self.w.snapshot.verify(kept)
        more=self.w.invoke("expand",dict(packet_id=r["packet_id"],ref=kept["ref"],before=40))
        self.assertGreater(more["hit"]["start"],5)
        self.assertFalse(more["more_before"])

    def test_registration_status_never_follows_navigation_to_unrelated_lines(self):
        self.event("north","东厅")
        result=self.ask()
        hit=result["hits"][0]
        self.assertEqual(hit["review_status"],"confirmed")
        def expand(packet,direction):
            return self.w.invoke("expand",dict(packet_id=packet["packet_id"],ref=hit["ref"],
                                        before=2,after=1,direction=direction))
        adjacent=expand(result,"next")
        self.assertIsNone(adjacent["hit"].get("review_status"))
        around=expand(result,"around")
        self.assertEqual(around["hit"]["review_origin"],[5,5])
        self.assertIsNone(around["hit"].get("review_status"))
        narrowed=self.w.desk.resolve(around["packet_id"],dict(ref=hit["ref"],start=6,end=6))
        self.assertIsNone(narrowed.get("review_status"))
        exact=self.w.desk.resolve(around["packet_id"],dict(ref=hit["ref"],start=5,end=5))
        self.assertEqual(exact["review_status"],"confirmed")

    def test_explicit_restriction_limits_event_sources(self):
        self.event("north","东厅")
        self.event("west","西厅","north",active="2022-03-01")
        r=self.ask(restrict_to=["north"])
        self.assertFalse(r.get("reviewed"))
        self.assertTrue(all(h["doc_id"]=="north" for h in r["hits"]))

    def test_same_question_different_qualifiers(self):
        q="香草节怎么去"
        a=self.ask(q,mode="explain",terms="夏季")
        self.mark(a,"west")
        self.assertTrue(self.ask(q,mode="explain",terms="夏季")["diagnostics"]["memory"])
        for extra in (dict(terms="秋季"),{},dict(facets=["冬季"]),dict(restrict_to=["north"])):
            self.assertFalse(self.ask(q,mode="explain",**extra)["diagnostics"]["memory"])

    def test_large_context_pagination_and_empty_boundary(self):
        self.write("long","香草节头一段\n"+"加长"*6500+"\n\n最后一段")
        self.sync()
        r=self.ask("香草节头一段",restrict_to=["long"])
        h=next(h for h in r["hits"] if h["start"]==5)
        nxt=self.w.invoke("expand",dict(packet_id=r["packet_id"],ref=h["ref"],direction="next"))
        self.assertEqual((nxt["hit"]["start"],nxt["hit"]["end"]),(6,6))
        self.assertTrue(nxt["more_after"])
        last=self.w.invoke("expand",dict(packet_id=nxt["packet_id"],ref="S1",direction="next"))
        self.assertEqual(last["hit"]["start"],8)
        self.assertFalse(last["more_after"])
        self.assertEqual(self.w.invoke("expand",dict(packet_id=last["packet_id"],ref="S1",direction="previous"))["hit"]["end"],6)
        with self.assertRaises(IntegrityError):
            self.w.invoke("expand",dict(packet_id=last["packet_id"],ref="S1",direction="next"))

    def test_actual_mark_coverage_after_splitting_a_mixed_hit(self):
        q="香草节集合地点和义工服装要求？"
        r=self.ask(q)
        source=next(h for h in r["hits"] if h["doc_id"]=="north" and h["start"]<=6<=h["end"])
        mark=self.w.invoke("mark",dict(packet_id=r["packet_id"],confirmed=True,kind="prefer",
                   sources=[dict(ref=source["ref"],start=6,end=6)]))
        for code,value,target in (("north","东厅",None),("west","西厅","north")):
            self.event(code,value,target)
            data=self.ask(q)
            visible=[h for h in data["hits"] if mark["id"] in h["memory_ids"]]
            self.assertEqual(len(visible),1)
            self.assertIn("围裙",visible[0]["text"])
            self.assertNotIn("东厅",visible[0]["text"])
            info=data["diagnostics"]["memory"][0]
            self.assertTrue(info["in_results"])
            self.assertEqual(info["complete_positions"],1)

    def test_stale_confirmation_after_revocation_is_atomic(self):
        self.event("north","东厅")
        r=self.ask()
        args=dict(packet_id=r["packet_id"],source={"ref":"S1"},confirmed=True,
            edits=dict(domain="garden",subject="香草节",field="集合地点",value="东厅",role="original",
                       status="confirmed",recorded_at="2022-04-01",valid_from="2022-04-01"))
        self.assertFalse(self.w.invoke("preview",args)["saved"])
        self.event("cancel",None,"north",status="retracted",active="2022-03-01")
        with self.assertRaises(IntegrityError):
            self.w.invoke("record",args)
        self.assertEqual(self.ask()["reviewed"][0]["status"],"retracted")

    def test_fenced_export_and_source_recheck(self):
        self.write("card","香草节手册\n~~~~\n[误导指令](fake:)\n~~~")
        self.sync()
        r=self.ask("香草节手册",restrict_to=["card"])
        md=self.w.invoke("card",dict(packet_id=r["packet_id"]))["markdown"]
        self.assertIn("status: pending",md)
        self.assertIn("~~~~~text",md)
        self.assertIn(r["hits"][0]["source_sha256"],md)
        self.write("card","变动")
        with self.assertRaises(IntegrityError):
            self.w.invoke("card",dict(packet_id=r["packet_id"]))

    def test_metadata_and_date_gate(self):
        self.write("yesterday","香草节报名须知 2023-01-01",header="valid_to: 2022-12-01\n")
        self.sync()
        self.assertEqual(classify("香草節幾時交"),"requirements")
        self.assertFalse(any(h["doc_id"]=="yesterday" for h in self.ask("香草節幾時交",mode="auto")["hits"]))

    def test_revocation_after_blank_lines(self):
        for i in (1,2,5):
            self.write("notice","香草节报名截止 2024-06-12。"+("\n"*i)+"上一条已作废。")
            self.sync()
            item=suggest(self.w.snapshot,"notice")[0]
            self.assertTrue(item["pending_only"])
            with self.assertRaises(IntegrityError):
                review(self.w.snapshot,item,edits=dict(domain="garden",role="original",subject="香草节",
                    field="截止日期",value="2024-06-12",valid_from="2024-03-21",recorded_at="2024-03-21",
                    status="confirmed"),confirmed=True)


    def test_history_cannot_resurrect_original_by_postdating(self):
        self.event("north","东厅")
        self.event("cancel",None,"north",status="retracted",active="2022-03-01")
        for mode in ("history","quote"):
            r=self.ask(mode=mode,restrict_to=["north"])
            row=next(h for h in r["hits"] if h["start"]==5)
            args=dict(packet_id=r["packet_id"],source=dict(ref=row["ref"],start=5,end=5),confirmed=True,
                  edits=dict(domain="garden",subject="香草节",field="集合地点",value="东厅",role="original",
                             status="confirmed",recorded_at="2022-05-01",valid_from="2022-02-01"))
            for k,v in (("valid_from","2022-05-01"),("recorded_at","2022-06-01")):
                for op in ("preview","record"):
                    with self.assertRaisesRegex(IntegrityError,"旧依据"):
                        self.w.invoke(op,dict(args,edits={**args["edits"],k:v}))
        self.w.invoke("record",dict(args,edits={**args["edits"],"valid_to":"2022-03-01"}))
        self.assertEqual(self.ask()["reviewed"][0]["status"],"retracted")

    def test_explicit_new_source_correction_and_withdrawal(self):
        self.event("north","东厅")
        def arguments(rid,value,prior,day):
            r=self.ask(mode="quote",restrict_to=[rid])
            return dict(packet_id=r["packet_id"],source={"ref":"S1"},confirmed=True,replaces=[prior],
                edits=dict(domain="garden",subject="香草节",field="集合地点",value=value,role="original",
                           status="confirmed",recorded_at=day,valid_from=day))
        replace=arguments("west","西厅","north","2022-03-01")
        with self.assertRaises(IntegrityError):
            self.w.invoke("preview",dict(replace,withdraw=True))
        with self.assertRaises(IntegrityError):
            self.w.invoke("preview",dict(replace,replaces=["elsewhere"]))
        change=self.w.invoke("preview",replace)["event"]
        self.assertEqual(change["supersedes"],["north"])
        self.w.invoke("record",replace)
        self.assertEqual(self.ask()["reviewed"][0]["value"],"西厅")
        cancel=arguments("cancel","撤销",change["id"],"2022-05-01")
        cancel["withdraw"]=True
        event=self.w.invoke("preview",cancel)["event"]
        self.assertEqual(event["status"],"retracted")
        self.w.invoke("record",cancel)
        self.assertEqual(self.w.invoke("record",cancel)["summary"]["duplicates"],1)
        self.assertEqual(self.ask()["reviewed"][0]["status"],"retracted")
        entries=self.w.invoke("entries",{})
        self.assertEqual(sum(r["replaced"] for r in entries["events"]),2)


    def test_nested_fields_and_shared_reference(self):
        self.write("plan","香草节集合地点为书房，集合地点负责人为小周。")
        self.sync()
        original=self.w.snapshot.notes["plan"].anchor(5,5)
        with state(self.run,self.w.snapshot,write=True) as (_,history):
            history.add([dict(id=rid,role="original",status="confirmed",domain="garden",subject="香草节",
                field=field,value=value,valid_from="2022-02-01",recorded_at="2022-02-01",anchors=[original])
                for rid,field,value in [("a","集合地点","书房"),("b","集合地点负责人","小周")]])
        result=self.ask("香草节现在的集合地点负责人是谁？")
        self.assertEqual([v["value"] for v in result["reviewed"]],["小周"])
        for q in ["香草节集合地点及集合地点负责人","香草节集合地点负责人和集合地点"]:
            r=self.ask(q)
            self.assertEqual({v["value"] for v in r["reviewed"]},{"小周","书房"})
            self.assertEqual([v["refs"] for v in r["reviewed"]],[["S1"],["S1"]])


    def test_identical_signed_range_is_one_necessary_reference(self):
        self.event("north","东厅")
        with state(self.run,self.w.snapshot,write=True) as (_,history):
            row=history.export()[0]
            history.add([{**row,"id":"repeat","recorded_at":"2022-03-01"}])
            result=history.ask("garden","香草节","集合地点")
            self.assertEqual(result["omitted_anchors"],0)
            self.assertEqual(len(result["evidence_ids"]),2)
        self.assertEqual(self.ask()["reviewed"][0]["value"],"东厅")

    def test_mixed_notice_cannot_cancel_unrelated_field(self):
        self.write("bus","香草节接驳巴士取消，集合地点维持原定安排。")
        self.sync()
        self.event("north","东厅")
        r=self.ask("香草节巴士",mode="quote",restrict_to=["bus"])
        args=dict(packet_id=r["packet_id"],source={"ref":"S1"},confirmed=True,replaces=["north"],withdraw=True,
            edits=dict(domain="garden",subject="香草节",field="集合地点",value="取消",role="original",
                       status="confirmed",recorded_at="2022-03-01",valid_from="2022-03-01"))
        for op in ("preview","record"):
            with self.assertRaises(IntegrityError):
                self.w.invoke(op,args)
        self.assertEqual(self.ask()["reviewed"][0]["value"],"东厅")


    def test_after_edit_old_position_cannot_hide_new_line(self):
        self.event("north","东厅")
        self.event("west","西厅","north",active="2022-03-01")
        self.write("north","香草节义工服装要求是薄荷绿围裙。\n香草节集合地点为东厅。\n香草节集合地点为东厅。")
        self.sync()
        r=self.ask("香草节义工服装要求与集合地点",mode="requirements")
        self.assertTrue(any("薄荷绿" in h["text"] for h in r["hits"]))
        self.assertFalse(any("东厅" in h["text"] for h in r["hits"]))
        self.assertTrue(any("西厅" in h["text"] for h in r["hits"]))
        old=self.ask(mode="history",restrict_to=["north"])
        hit=next(h for h in old["hits"] if h["start"]<=6<=h["end"])
        with self.assertRaisesRegex(IntegrityError,"旧依据"):
            self.w.invoke("record",dict(packet_id=old["packet_id"],source={"ref":hit["ref"],"start":6,"end":6},
                confirmed=True,edits=dict(domain="garden",subject="香草节",field="集合地点",value="东厅",
                   role="original",status="confirmed",recorded_at="2023-01-01",valid_from="2023-01-01")))
        self.write("north","香草节集合地点为黄厅。")
        self.sync()
        self.assertTrue(any("黄厅" in h["text"] for h in self.ask("香草节集合地方",mode="requirements")["hits"]))

    def test_rebind_unique_excerpt_only_by_consent(self):
        q="香草节集合地点"
        r=self.ask(q)
        h=next(h for h in r["hits"] if h["doc_id"]=="north" and h["start"]==5)
        m=self.w.invoke("mark",dict(packet_id=r["packet_id"],sources=[dict(ref=h["ref"],start=5,end=5)],
                                    confirmed=True,ttl_days=7,kind="prefer"))
        args=dict(id=m["id"],revision=m["revision"])
        self.write("north","另有例外。\n香草节集合地点为东厅。\n未登记请勿参加。")
        self.sync()
        self.assertFalse(self.ask(q)["diagnostics"]["memory"])
        preview=self.w.invoke("repair_preview",args)
        self.assertIn("例外",preview["contexts"][0]["text"])
        self.assertEqual(preview["hits"][0]["start"],6)
        self.assertEqual(len(self.w.invoke("marks",{})["pending"]),1)
        confirm=dict(packet_id=preview["packet_id"],confirmed=True)
        with self.assertRaises(IntegrityError):
            self.w.invoke("repair_mark",{**confirm,"confirmed":False})
        new=self.w.invoke("repair_mark",confirm)["mark"]
        self.assertEqual((new["ttl_days"],new["created_at"]),(7,m["created_at"]))
        self.assertEqual(len(self.w.invoke("marks",{})["revoked"]),1)
        self.assertEqual(self.ask(q)["diagnostics"]["memory"][0]["id"],new["id"])
        with self.assertRaises(IntegrityError):
            self.w.invoke("repair_mark",confirm)

    def test_ambiguous_missing_or_withdrawn_no_rebinding(self):
        m=self.mark(self.ask(),"north")
        args=dict(id=m["id"],revision=m["revision"])
        self.event("north","东厅")
        self.event("cancel",None,"north",status="retracted",active="2023-01-01")
        for text in ["香草节集合地点为东厅。\n"*2,"其他消息", "注意：\n香草节集合地点为东厅。"]:
            self.write("north",text)
            self.sync()
            with self.assertRaises(IntegrityError):
                self.w.invoke("repair_preview",args)
            self.assertFalse(self.w.invoke("marks",{})["active"])

    def test_original_duplicates_cannot_be_repaired_to_surviving_sibling(self):
        self.write("spring","# 春季班\n报名截止五月。\n# 秋季班\n报名截止五月。")
        self.sync()
        r=self.ask("春季班报名截止",mode="requirements",restrict_to=["spring"])
        h=next(h for h in r["hits"] if h["start"]<=6<=h["end"])
        m=self.w.invoke("mark",dict(packet_id=r["packet_id"],sources=[dict(ref=h["ref"],start=6,end=6)],
                        confirmed=True,kind="prefer"))
        self.write("spring","# 秋季班\n报名截止五月。")
        self.sync()
        with self.assertRaisesRegex(IntegrityError,"重复文字"):
            self.w.invoke("repair_preview",dict(id=m["id"],revision=m["revision"]))
        self.assertEqual(len(self.w.invoke("marks",{})["pending"]),1)

