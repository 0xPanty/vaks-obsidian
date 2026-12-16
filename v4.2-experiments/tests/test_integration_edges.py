"""Synthetic counterexamples crossing API boundaries."""
import unittest, tempfile
from pathlib import Path
from vaks.common import open_db, IntegrityError
from vaks.vault import Catalog
from vaks.anchoring import packed_ranges, covers
from vaks.evidence import ranges_outside, coverage
from vaks.selection import LineIndex
from vaks.timeline import Timeline


class Edges(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.db=open_db(":memory:")
        self.addCleanup(self.db.close)
        self.catalog=Catalog(self.db)

    def setup_note(self,text):
        (self.path/"example.md").write_text(text)
        self.catalog.sync(self.path,space="testing")
        self.snap=self.catalog.load()
        self.note=next(iter(self.snap.notes.values()))
        self.timeline=Timeline(self.db,self.snap)

    def event(self,domain="园艺"):
        return dict(id="notice",domain=domain,subject="花卉课",field="地点",
                    value="青竹厅",role="original",status="confirmed",valid_from="2024-04-01",
                    recorded_at="2024-04-02",anchors=[self.note.anchor(len(self.note.lines),len(self.note.lines))])

    def test_no_extra_weight_for_omitting_a_qualifier(self):
        self.setup_note("计划向参赛团队发放奖品。\n但实习组除外。\n每组可领三份。")
        idx=LineIndex(self.note)
        old=[(0,1,1.),(2,3,1.)]
        marks=[(0,1,1.),(0,3,1.),(2,3,1.)]
        packed=packed_ranges(self.note,idx.start,old+[(0,3,1.)],old,marks)
        self.assertTrue(covers([(a,b) for a,b,v in packed],0,3),packed)

    def test_no_blank_piece(self):
        self.setup_note("a"*520+"\n\n")
        a=[(0,1,1.)]
        out=packed_ranges(self.note,LineIndex(self.note).start,a,a,[(0,2,1.)])
        for i,j,_ in out:
            self.note.hit(i+1,j)

    def test_never_include_yaml(self):
        self.setup_note("---\nvaks_id: abc\n---\n报名资格")
        a=[(3,4,1.)]
        out=packed_ranges(self.note,LineIndex(self.note).start,a,a,a)
        self.assertTrue(all(i>=3 for i,j,w in out))

    def test_multi_domain(self):
        from vaks.planning import DocSignals, Request, make_plan
        self.setup_note("---\ndomain: [园艺, 食品]\n---\n花卉课在青竹厅。")
        d=DocSignals.from_note(self.note,"testing")
        self.assertTrue(d.eligible(make_plan(Request("青竹厅",domain="食品"),"testing")))
        self.assertFalse(d.eligible(make_plan(Request("青竹厅",domain="品"),"testing")))
        self.timeline.add([self.event("食品")])
        with self.assertRaises(IntegrityError):
            self.timeline.add([dict(self.event("品"),id="wrong")])

    def test_missed_middle_is_partial(self):
        self.setup_note("A\n除外\nC")
        self.assertEqual([[2,2]],ranges_outside(1,3,[(1,1),(3,3)]))
        seen=coverage(self.snap,[self.note.anchor(1,3)],[self.note.hit(1,1),self.note.hit(3,3)])
        self.assertEqual((seen[0]["source"],seen[0]["shown"],seen[0]["missing_lines"]),("intact","partial",[[2,2]]))

    def test_no_conflicting_domain(self):
        self.setup_note("---\ndomain: 园艺\n---\n花卉课在青竹厅。")
        with self.assertRaises(IntegrityError):
            self.timeline.add([self.event("食品")])
        self.assertEqual(self.timeline.export(),[])

    def test_respect_source_end_when_event_has_none(self):
        self.setup_note("---\ndomain: 园艺\nvalid_to: 2024-05-01\n---\n花卉课在青竹厅。")
        self.timeline.add([self.event()])
        ask=lambda d:self.timeline.ask("园艺","花卉课","地点",effective_on=d,known_on="2024-06-01")
        self.assertEqual(ask("2024-04-30")["value"],"青竹厅")
        self.assertIsNone(ask("2024-05-01")["value"])
        self.assertNotEqual(ask("2024-05-01")["status"],"confirmed")
        self.assertTrue(self.timeline.impact()["count"]>0)

    def test_metadata_draft_cannot_be_proof(self):
        self.setup_note("---\nstatus: draft\n---\n花卉课在青竹厅。")
        try:
            self.timeline.add([self.event()])
        except IntegrityError:
            return
        self.assertNotEqual(self.timeline.ask("园艺","花卉课","地点")["status"],"confirmed")

    def test_cannot_install_supersession_with_invalid_proof(self):
        self.setup_note("---\nvalid_to: 2024-03-01\n---\n花卉课在青竹厅。")
        with self.assertRaises(IntegrityError):
            self.timeline.add([self.event()])

    def test_parallel_revoke_must_check_revision(self):
        from vaks.feedback import Feedback
        self.setup_note("正式规则\n例外")
        one,two=[Feedback(self.db,self.snap,clock=lambda:145.) for _ in range(2)]
        args=("园艺竞赛活动奖品规定",[self.note.anchor(1,2)])
        kw=dict(confirmed=True,domain="testing")
        old=one.remember(*args, **kw)
        one.revoke(old["id"])
        new=two.remember(*args,renew=True,**kw)
        self.assertGreater(new["revision"],old["revision"])
        with self.assertRaises(IntegrityError):
            one.revoke(old["id"])
        with self.assertRaises(IntegrityError):
            two.revoke(old["id"],expected_revision=old["revision"])
        self.assertEqual(one.status()["active"],[new])
        self.assertIn("revoked_at",one.revoke(new["id"],expected_revision=new["revision"]))

    def test_suppressed_position_remains_in_denominator(self):
        from vaks.feedback import Feedback
        from vaks.blocks import collect
        from vaks.lexical import build
        from vaks.search import Engine,Tuning
        from vaks.planning import Request
        self.setup_note("园艺大赛奖品发放三份。\n"+"不参加人员例外"*200+"\n限首场。")
        f=Feedback(self.db,self.snap)
        q="园艺大赛奖品发放有哪些限制"
        kw=dict(domain="testing",confirmed=True)
        a,b=self.note.anchor(1,1),self.note.anchor(3,3)
        f.remember(q,[a,b],**kw)
        f.remember(q,[b],kind="avoid",**kw)
        passages=collect(self.snap)
        engine=Engine(self.snap,passages,build(self.snap,passages))
        out=engine.search(Request(q),feedback=f,options=Tuning(alpha=0))
        p=next(x for x in out["diagnostics"]["memory"] if x["kind"]=="prefer")
        self.assertEqual((p["positions"],p["retained_positions"],p["excluded_count"]),(2,1,1))
        self.assertEqual(p["excluded_coverage"][0]["start"],3)
        self.assertTrue(any("降权" in m for m in out["warnings"]))

    def test_expired_votes_cannot_hide_a_live_avoid(self):
        from vaks.feedback import Feedback
        self.setup_note("园艺活动\n"+"\n".join("测试标记"+str(i) for i in range(50)))
        now=[100.]
        f=Feedback(self.db,self.snap,clock=lambda:now[0])
        q="园艺竞赛活动有哪些参与名额"
        kw=dict(confirmed=True,domain="testing")
        for i in range(2,51):
            f.remember(q,[self.note.anchor(i,i)],ttl_days=1,**kw)
        now[0]+=86400
        for kind in ["prefer","avoid"]:
            f.remember(q,[self.note.anchor(1,1)],kind=kind,**kw)
        for text in (q,"请问"+q):
            self.assertEqual([r["kind"] for r in f.recall(text,domain="testing")],["avoid"])

    def test_legacy_repeat_import_and_revoke_guard(self):
        from vaks.feedback import Feedback
        from vaks.common import digest,canonical
        self.setup_note("园艺大赛")
        old=Feedback(self.db,self.snap)
        row=old.remember("园艺大赛时间",[self.note.anchor(1,1)],domain="testing",confirmed=True)
        del row["revision"]
        data=dict(schema="feedback.1",space="testing",records=[row])
        backup=dict(data,sha256=digest(canonical(data)))
        db=open_db(":memory:")
        self.addCleanup(db.close)
        fresh=Feedback(db,self.snap)
        self.assertEqual(fresh.restore(backup)["restored"],1)
        self.assertEqual(fresh.restore(backup)["restored"],0)
        with self.assertRaises(IntegrityError):
            fresh.revoke(row["id"])
        fresh.revoke(row["id"],expected_revision=1)
        with self.assertRaises(IntegrityError):
            fresh.restore(backup)

    def test_missing_source_is_not_still_readable(self):
        self.setup_note("a\nb\nc")
        (self.path/"example.md").unlink()
        report=coverage(self.snap,[self.note.anchor(1,3)],[])
        self.assertFalse(report[0]["can_expand"])


if __name__=="__main__":
    unittest.main()

