"""Public workspace regressions against isolated synthetic notices only."""
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from vaks.common import IntegrityError, open_db
from vaks.date_scope import parse_scope
from vaks.indexing import index
from vaks.timeline import Timeline
from vaks.workspace import Workspace, state


KEY = dict(domain="园艺", subject="花展", field="集合地点")
JAN, FEB, MAR, APR, MAY = (f"2024-{m:02d}-01" for m in range(1, 6))


class History22(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.run = root / "run"
        folder = root / "notes"
        folder.mkdir()
        for doc,text in {
            "old":"花展集合地点为东厅。花展义工服装要求是薄荷绿围裙。\n后附花展集合地点的其他说明。",
            "copy":"花展集合地点为东厅。花展义工服装要求是薄荷绿围裙。\n后附花展集合地点的其他说明。",
            "next":"花展集合地点改为西厅。\n更晚的通知提到南厅。",
            "final":"花展集合地点改为南厅。",
            "end":"花展集合地点安排已撤销。",
        }.items():
            (folder / (doc + ".md")).write_text(f"---\nvaks_id: {doc}\nkind: original\n---\n{text}\n")
        index(folder, self.run, space=KEY["domain"], frozen=False, semantic=False)
        self.reopen()

    def reopen(self):
        if hasattr(self,"w"):
            self.w.close()
        self.w = Workspace.open(self.run, semantic="off", read_only=False)
        self.addCleanup(self.w.close)

    def ask(self, q, mode="auto", **kw):
        return self.w.invoke("search", dict(question=q, mode=mode, method="fast", **kw))

    def args(self, doc="old", value="东厅", start=JAN, recorded=JAN, targets=()):
        p = self.ask("花展集合地点", "quote", restrict_to=[doc])
        h = next(h for h in p["hits"] if h["start"]<=5<=h["end"])
        return dict(packet_id=p["packet_id"], source=dict(ref=h["ref"],start=5,end=5),
                    edits=dict(**KEY, role="original", status="confirmed", value=value,
                               valid_from=start, recorded_at=recorded),
                    replaces=list(targets), withdraw=doc=="end", confirmed=True)

    def save(self,*args,**kw):
        return self.w.invoke("record",self.args(*args,**kw))["event"]["id"]

    def ledger(self, **kw):
        return self.w.invoke("timeline", dict(**KEY,**kw))

    def chain(self):
        a = self.save()
        b = self.save("next","西厅",FEB,FEB,[a])
        self.save("final","南厅",MAR,MAY,[b])
        self.reopen()

    def twins(self):
        return self.save(), self.save(recorded="2024-01-02")

    def test_withdraw_first_preserves_log_and_history(self):
        a,b = self.twins()
        args = self.args("end","撤销",FEB,MAR,[a])
        self.assertEqual(self.w.invoke("preview",args)["linked_targets"],[b])
        self.assertEqual(self.ledger()["evidence_ids"],[a,b])
        c = self.w.invoke("record",args)["event"]
        self.assertEqual(c["supersedes"],[a])
        self.reopen()
        self.assertEqual(self.ledger()["status"],"retracted")
        self.assertEqual(self.ledger(known_on=JAN)["evidence_ids"],[a])
        self.assertEqual(self.ledger(known_on=FEB)["evidence_ids"],[a,b])
        self.assertEqual(self.ledger(effective_on=JAN)["evidence_ids"],[a,b])
        self.assertEqual(self.ledger(effective_on=FEB,known_on=MAR)["status"],"retracted")
        self.assertEqual(self.ask("花展现在的集合地点？")["reviewed"][0]["status"],"retracted")
        entries = self.w.invoke("entries",{})["events"]
        self.assertEqual([e["replaced"] for e in entries],[True,True,False])
        self.assertEqual(self.w.invoke("impact",{})["superseded_by"],{a:[c["id"]],b:[c["id"]]})
        with state(self.run,self.w.snapshot) as (_,tl), closing(open_db(":memory:")) as db:
            replay = Timeline(db,self.w.snapshot)
            replay.add(tl.export())
            self.assertEqual(replay.export(),tl.export())
            self.assertEqual(replay.ask(**KEY),self.ledger())
        for op in ("preview","record"):
            with self.assertRaises(IntegrityError):
                self.w.invoke(op,self.args("next","西厅",APR,APR,[b]))

    def test_change_second_then_withdraw_change(self):
        a,b = self.twins()
        args = self.args("next","西厅",FEB,FEB,[b])
        self.assertEqual(self.w.invoke("preview",args)["linked_targets"],[a])
        c = self.w.invoke("record",args)["event"]["id"]
        self.reopen()
        self.assertEqual(self.ledger()["evidence_ids"],[c])
        self.assertEqual(self.ledger()["value"],"西厅")
        self.assertEqual(self.ask("花展集合地点？")["reviewed"][0]["value"],"西厅")
        self.save("end","撤销",MAR,MAR,[c])
        self.assertEqual(self.ledger()["status"],"retracted")

    def test_same_text_in_another_document_is_independent(self):
        a,b = self.twins()
        d = self.save(doc="copy",recorded="2024-01-03")
        args = self.args("end","撤销",FEB,FEB,[b])
        self.assertEqual(self.w.invoke("preview",args)["linked_targets"],[a])
        self.w.invoke("record",args)
        self.reopen()
        self.assertEqual(self.ledger()["evidence_ids"],[d])
        self.assertEqual(self.ledger()["hits"][0]["doc_id"],"copy")

    def test_other_window_period_or_evidence_set_is_independent(self):
        a,b = self.twins()
        with state(self.run,self.w.snapshot,write=True) as (_,tl):
            base = tl.export()[0]
            other = self.w.snapshot.notes["copy"].anchor(5,5)
            different = [
                dict(base,id="period",valid_to="2039-01-01",recorded_at=FEB),
                dict(base,id="set",anchors=base["anchors"]+[other],recorded_at=FEB),
                dict(base,id="range",anchors=[self.w.snapshot.notes["old"].anchor(5,6)],recorded_at=FEB)]
            tl.add(different)
        args = self.args("end","撤销",MAR,MAR,[a])
        self.assertEqual(self.w.invoke("preview",args)["linked_targets"],[b])
        self.w.invoke("record",args)
        self.assertEqual(self.ledger()["evidence_ids"],["period","set","range"])

    def test_ordinary_search_routes_one_date_and_two_time_axes(self):
        self.chain()
        for q,effective,known,value in [
            ("2024 年 1 月 15 日花展集合地点在哪里？","2024-01-15",None,"东厅"),
            ("截至2024年4月1日当时已知的花展集合地点在哪里？",APR,APR,"西厅"),
            ("截至 2024/04/01 登记，花展集合地点在 2024-03-15 是哪里？","2024-03-15",APR,"西厅"),
            ("花展集合地点，适用日2024-03-15，登记截至2024-05-01","2024-03-15",MAY,"南厅"),
            ("2024年三月十五日花展集合地点是什么？","2024-03-15",None,"南厅"),
            ("花展集合地点在2024年3月15日，当时已知的是哪里？","2024-03-15","2024-03-15","西厅"),
            ("花展集合地点 effective_on=2024-03-15 known_on=2024-04-01","2024-03-15",APR,"西厅"),
            ("以2024年3月15日为适用日，2024年4月1日登记截止，花展集合地点？","2024-03-15",APR,"西厅"),
        ]:
            with self.subTest(q=q):
                p = self.ask(q)
                row = p["reviewed"][0]
                oracle = self.ledger(effective_on=effective,known_on=known)
                self.assertEqual(row["value"],value)
                self.assertEqual((row["effective_on"],row["known_on"]),(effective,oracle["known_on"]))
                self.assertEqual(row["answer"],oracle["answer"])
                self.assertEqual([h["text"] for h in p["hits"]],[h["text"] for h in oracle["hits"]])
                self.assertEqual(p["diagnostics"]["date_scope"]["effective_on"],effective)
                self.assertIn(effective,p["notice"])

    def test_explicit_registration_through_a_day_includes_that_day_only(self):
        self.chain()
        for intro in ("已登记至2024年4月1日", "只看录入到2024年4月1日的材料",
                      "根据登记日期不晚于 2024-04-01 的资料", "按2024年4月1日已经登记的内容",
                      "以2024年4月1日为登记截止日", "記錄至2024年4月1日",
                      "recorded through 2024-04-01"):
            with self.subTest(intro=intro):
                r=self.ask(intro+"，花展现在的集合地点在哪里？")
                row=r["reviewed"][0]
                self.assertEqual((row["effective_on"],row["known_on"],row["value"]),(APR,APR,"西厅"))
                self.assertEqual([h["doc_id"] for h in r["hits"]],["next"])
        q="截至登记日2024年5月1日，花展2024年3月15日的集合地点？"
        self.assertEqual(self.ask(q)["reviewed"][0]["value"],"南厅")

    def test_open_registration_boundaries_request_clarification(self):
        self.chain()
        for intro in ("根据2024年4月1日前的登记","按2024-04-01前已登记的资料",
                      "根据2024年4月1日之后的登记", "按2024年4月1日后的登记",
                      "只用登记早于2024年4月1日的材料","只看2024年4月1日以后登记的记录",
                      "records before 2024-04-01"):
            with self.subTest(intro=intro):
                r=self.ask(intro+"，花展当前的集合地点是什么？")
                self.assertFalse(r.get("reviewed"))
                self.assertTrue(any("截止日" in w for w in r["warnings"]))

    def test_cutoff_never_falls_back_to_later_registration_or_neighbour(self):
        self.chain()
        p = self.ask("截至 2024-04-01 已知的花展集合地点？")
        h = p["hits"][0]
        nxt = self.w.invoke("expand",dict(packet_id=p["packet_id"],ref=h["ref"]))
        self.assertNotIn("南厅",nxt["hit"]["text"])
        self.assertFalse(nxt["more_after"])
        for q,kw in [
                ("截至2023-01-01当时已知的花展集合地点？",{}),
                ("截至2024-04-01已知的花展集合地点？",dict(restrict_to=["final"]))]:
            p = self.ask(q,**kw)
            self.assertFalse(p["hits"])
            if kw:
                self.assertFalse(p.get("reviewed"))
            else:
                row = p["reviewed"][0]
                self.assertEqual((row["status"],row["value"],row["refs"]),("unknown",None,[]))
                self.assertEqual((row["effective_on"],row["known_on"]),("2023-01-01","2023-01-01"))
            self.assertTrue(p["warnings"])

    def test_dates_are_not_guessed_or_applied_to_comparisons_and_quotes(self):
        self.chain()
        for q in ["2024年花展集合地点？","2024年1月15日和今天的花展集合地点？",
                  "2024年1月15日和2024年3月1日花展集合地点？","花展集合地点2024-02-30？",
                  "花展集合地点2024年2月和2024年3月？","花展集合地点，登记截至2099年1月1日",
                  "花展集合地点在2024-01-01前后如何变化？","2024-01-01的通知里花展集合地点原话？",
                  "花展集合地点在 2024 年 2 月 2 日之前在哪里？",
                  "截至2024年3月15日 10:00 当时已知的花展集合地点？"]:
            with self.subTest(q=q):
                p = self.ask(q)
                self.assertFalse(p.get("reviewed"))
                self.assertNotIn("date_scope",p["diagnostics"])
        for mode in ("history","quote"):
            p = self.ask("2024年1月15日花展集合地点？", mode)
            self.assertFalse(p.get("reviewed"))
            self.assertGreater(len(p["hits"]),1)
        for q in ("项目6103的花展集合地点？","花展集合地点？申请编号 20240101","花展集合地点，12.5 元"):
            self.assertIsNone(parse_scope(q,MAY))
            self.assertEqual(self.ask(q)["reviewed"][0]["value"],"南厅")

    def test_date_of_independent_document_is_not_the_requested_effective_day(self):
        self.chain()
        for q in ("收据上的日期是2024年1月15日。花展集合地点目前在哪里？",
                  "旧单据上写着2024-02-03，花展现在的集合地点呢？",
                  "花展现在的集合地点在哪里？我手里那本手册写的是2024-01-07。",
                  "资料在2024-01-15那一批里。请问花展当前的集合地点？",
                  "旧表封面写着2024-01-15那批的编号 花展现在的集合地点是什么？",
                  "这张入场券是2024-01-15那张但花展当前的集合地点呢？",
                  "花展目前的集合地点在哪里（手册上印着2024-01-15）？",
                  "凭证印着2024-01-15，花展目前适用的集合地点在哪里？"):
            with self.subTest(q=q):
                p = self.ask(q)
                self.assertEqual(p["reviewed"][0]["value"],"南厅")
                self.assertNotIn("date_scope",p["diagnostics"])
        ambiguous = self.ask("2024-01-15那一批花展现在的集合地点是什么？")
        self.assertFalse(ambiguous.get("reviewed"))
        self.assertTrue(ambiguous["warnings"])
        q = "按2024-02-15生效的记录查，花展现在的集合地点是什么？"
        self.assertEqual(self.ask(q)["reviewed"][0]["value"],"西厅")

    def test_current_preference_does_not_override_a_past_cutoff(self):
        q = "截至2024-04-01当时已知的花展集合地点？"
        p = self.ask(q)
        source = next(h for h in p["hits"] if h["doc_id"]=="final")
        self.w.invoke("mark",dict(packet_id=p["packet_id"],confirmed=True,kind="prefer",
                      sources=[dict(ref=source["ref"])]))
        self.assertTrue(self.ask(q,use_memory=True)["diagnostics"]["memory"])
        self.chain()
        p = self.ask(q,use_memory=True,supplement=True)
        self.assertEqual(p["diagnostics"]["supplement"]["added"],0)
        self.assertEqual(p["reviewed"][0]["value"],"西厅")
        self.assertEqual(p["diagnostics"]["memory"],[])
        self.assertEqual([h["doc_id"] for h in p["hits"]],["next"])

    def test_mixed_line_is_a_pending_lead_even_after_expansion(self):
        a = self.save()
        self.save("next","西厅",FEB,FEB,[a])
        self.reopen()
        p = self.ask("义工服装要求是什么？","requirements",restrict_to=["old"])
        hit = next(h for h in p["hits"] if "围裙" in h["text"])
        self.assertEqual(hit["review_status"],"pending")
        self.assertEqual(hit["mixed_fields"],["集合地点"])
        self.assertIn([5,5],hit["review_barriers"])
        self.assertTrue(any("仅供" in s for s in p["warnings"]))
        self.w.snapshot.verify(hit)
        expanded = self.w.invoke("expand",dict(packet_id=p["packet_id"],ref=hit["ref"]))
        for packet in (p,expanded):
            claim=dict(item=1,text="花展在东厅集合。",status="supported",
                       sources=[dict(ref=hit["ref"],start=5,end=5)])
            r=self.w.invoke("check",dict(packet_id=packet["packet_id"],claims=[claim]))
            self.assertTrue(r["items"][0]["errors"])
        current = self.ask("花展现在的集合地点是什么？")
        self.assertEqual(current["reviewed"][0]["value"],"西厅")
        self.assertFalse(any(h["doc_id"]=="old" and "东厅" in h["text"] for h in current["hits"]))

    def test_mixed_line_after_withdrawal_keeps_relevant_other_clause_only(self):
        a = self.save()
        self.save("end","撤销",FEB,FEB,[a])
        p = self.ask("义工服装要求是什么？", "requirements", restrict_to=["old"])
        self.assertTrue(any("薄荷绿" in h["text"] and h.get("review_status")=="pending" for h in p["hits"]))
        r = self.ask("花展集合地点在哪里？")
        self.assertEqual(r["reviewed"][0]["status"],"retracted")
        self.assertFalse(any(h["doc_id"]=="old" and "东厅" in h["text"] for h in r["hits"]))


if __name__=="__main__":
    unittest.main()
