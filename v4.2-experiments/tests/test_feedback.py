"""All fixtures use synthetic, disposable vaults. No user state is opened."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from vaks.common import IntegrityError, canonical, digest, open_db
from vaks.feedback import DAY, HALF_LIFE, MAX_CANDIDATES, Feedback
from vaks.vault import Catalog


class FeedbackTest(unittest.TestCase):
    cue = "春季读书会报名截止时间？"
    domain = "读书会/春季"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.folder = self.base / "notes"
        self.folder.mkdir()
        self.path = self.folder / "a.md"
        self.path.write_text("---\nvaks_id: slot\n---\n报名截至五月四日\n联系人是林先生\n"
                             + "".join(f"普通原文第{i}行\n" for i in range(100)))
        (self.folder / "b.md").write_text("---\nvaks_id: copy\n---\n报名截至五月四日\n")
        self.now = 1700000000.
        self.db = self.open("main")
        self.catalog = Catalog(self.db)
        self.catalog.sync(self.folder, space=self.domain)
        self.snapshot = self.catalog.load()
        self.f = self.service(self.db)
        self.note = self.snapshot.notes["slot"]
        self.a = self.note.anchor(4, 4)
        self.b = self.note.anchor(5, 5)

    def open(self, name, **kw):
        db = open_db(self.base / name, **kw)
        self.addCleanup(db.close)
        return db

    def service(self, db):
        return Feedback(db, self.snapshot, clock=lambda: self.now)

    def remember(self, cue=None, anchors=None, **kw):
        kw.setdefault("confirmed", True)
        return self.f.remember(self.cue if cue is None else cue,
                               [self.a] if anchors is None else anchors, domain=self.domain, **kw)

    def recall(self, q=None, **kw):
        return self.f.recall(self.cue if q is None else q, domain=self.domain, **kw)

    def test_no_implicit_or_unverified_records(self):
        self.assertEqual(self.recall(), [])
        with self.assertRaises(IntegrityError):
            self.f.remember(self.cue, [self.a], domain=self.domain)
        with self.assertRaises(IntegrityError):
            self.f.remember(self.cue, [self.a], domain="other", confirmed=True)
        for options in (dict(confirmed=False), dict(confirmed=1), dict(kind="click"),
                        dict(kind="summary"), dict(mode="*"), dict(ttl_days=True),
                        dict(ttl_days=0), dict(anchors=[]), dict(anchors=[self.a] * 17),
                        dict(cue=""), dict(cue="???"), dict(cue="a" * 1025), dict(cue="\0")):
            with self.subTest(options=options), self.assertRaises(IntegrityError):
                self.remember(**options)
        for wrong in ({"space": "other"}, {"text": "自动生成的说法"}, {"start": True},
                      {"start": 3}, {"end": 3000}, {"doc_id": "../fake"},
                      {"excerpt_sha256": "1" * 64}, {"source_sha256": "8" * 64}):
            with self.subTest(wrong=wrong), self.assertRaises(IntegrityError):
                self.remember(anchors=[self.b, {**self.a, **wrong}])
        with self.assertRaises(TypeError):
            self.remember(answer="不要记住")
        self.assertEqual(self.f.export()["records"], [])

    def test_only_positions_not_hit_text_or_model_annotations(self):
        row = self.remember(anchors=[self.note.hit(4, 4, answer="假结论", confidence=.999)])
        self.assertEqual(row["anchors"], [self.a])
        out = canonical(self.f.export())
        for piece in ("假结论", "报名截至五月四日", "confidence", "relative_path"):
            self.assertNotIn(piece, out)
        hit, = self.recall()
        self.assertEqual(set(hit), {"id", "match", "score", "kind", "anchors"})

    def test_atomic_repeated_confirmation_and_no_read_refresh(self):
        row = self.remember(anchors=[self.a, self.b, self.a])
        self.assertEqual(row["anchors"], [self.a, self.b])
        self.now += HALF_LIFE
        again = self.remember(cue="春季讀書會報名截止時間?", anchors=[self.b, self.a])
        self.assertEqual(again, row)
        before = self.db.total_changes
        for _ in range(3):
            self.assertEqual(self.recall()[0]["score"], .5)
        self.assertEqual(before, self.db.total_changes)
        self.assertEqual(len(self.f.status()["active"]), 1)
        self.assertEqual(self.recall(enabled=False), [])
        self.assertEqual(self.recall(limit=0), [])
        for limit in (-1, 4, True):
            with self.assertRaises(IntegrityError):
                self.recall(limit=limit)

    def test_scope_modes_and_sql_literals(self):
        q = self.cue + " %' OR 1=1--"
        self.remember(q, mode="current")
        for d in ("读书会/秋季", "读书会/%", "读书会/春季' OR 1=1--"):
            self.assertEqual(self.f.recall(q, domain=d, mode="current"), [])
            self.assertEqual(self.f.status(domain=d)["active"], [])
            self.assertEqual(self.f.export(domain=d)["records"], [])
        for d in ("", " ", "*", self.domain + "\n"):
            with self.assertRaises(IntegrityError):
                self.f.recall(q, domain=d)
        for m in ("auto", "history", "requirements", "quote", "explain"):
            self.assertEqual(self.recall(q, mode=m), [])
        self.assertEqual(self.recall("请问" + q, mode="current"), [])
        self.assertTrue(self.recall(q, mode="current"))
        for other in (replace(self.snapshot, space="remote"), replace(self.snapshot, root=self.base)):
            self.assertFalse(Feedback(self.db, other).status()["active"])

    def test_auto_and_override_do_not_bypass_sensitive_modes(self):
        for q in ("当时的报名日期", "报名须知的原话", "报名进度"):
            for mode in ("auto", "explain"):
                with self.subTest(question=q, mode=mode):
                    row = self.remember(q, mode=mode)
                    self.assertTrue(self.recall(q, mode=mode))
                    self.assertFalse(self.recall("请问" + q, mode=mode))
                    self.f.revoke(row["id"])

    def test_similar_fields_are_not_interchangeable(self):
        prefix = "考虑北区图书馆今年第一季度举办的春季读书会以及馆方发布的志愿者招募公告，"
        probes = [
            (self.cue, "春季读书会报名费用？"),
            (self.cue, "春季读书会报名地点？"),
            (self.cue, "秋季读书会报名截止时间？"),
            ("东校区项目报名要求", "西校区项目报名要求"),
            ("2026 年 3 月登记流程", "2027 年 3 月登记流程"),
            ("第一期活动的资料都在哪里？", "第二期活动的资料都在哪里？"),
            ("现在参加说明会怎样报名？", "当时参加说明会怎样报名？"),
            ("Which documents are required for A-19?", "Which documents are required for B-19?"),
            ("When will the registration fee be due?", "Where do I pay the registration fee?"),
            (prefix + "报名人应该在什么时间提交申请资料？", prefix + "报名人应该向谁提交申请资料？"),
            (prefix + "报名人数上限是多少？", prefix + "报名年纪上限是多少？"),
            (prefix + "参与者可以携带的物品有哪些？", prefix + "参与者不能携带的物品有哪些？"),
            (prefix + "请问分组活动的报名费用？", prefix.replace("北区", "南区") + "分组活动的报名费用？"),
            (prefix + "如何推迟面试时间？", prefix + "如何选择面试地点？"),
            ("请问入场券上的座位号", "今天晚饭吃什么？"),
        ]
        for i, (a, b) in enumerate(probes):
            with self.subTest(case=i):
                row = self.remember(a, renew=True)
                self.assertEqual(self.recall(b), [])
                self.f.revoke(row["id"])
        self.remember(renew=True)
        self.assertTrue(self.recall("请问春季读书会报名截止时间？"))
        self.assertTrue(self.recall("春季讀書會報名截止時間"))

    def test_distributed_topic_reuse_is_not_the_same_question(self):
        # Adversarial development examples. Same event, different target or participant.
        pairs = [
            ("市民艺术课程学生家长线上说明会的报名截止日是哪天？","我想请教一下，有关市民艺术课程学生家长线上说明会，这场活动报到时间是几点？"),
            ("青松公寓南区春季消防安全培训中，志愿者要带哪几种身份证明文件以便登记入场？","请查询青松公寓南区春季消防安全培训的相关安排，我是志愿者，想知道志愿者登记入场的集合日期。"),
            ("本公司职员去异地开会的交通费能否一并报销？报销时要保留哪些车票和收据交财务审批？","出差去异地开会涉及交通费报销，财务审批之后，什么时候能收到报销款？"),
            ("取回图书馆的遗失物品要不要出示借阅证？","如果借阅证遗失，向图书馆申请补发要带什么物品？"),
            ("请根据星城机器人比赛招募说明会的活动通知，介绍招募志愿者要符合哪些条件才能参加活动，能否提前退出？","我想参加星城机器人比赛招募说明会的志愿者活动，能否介绍一下比赛地点和到场后的志愿者分工？"),
            ("东区文化中心合唱团有晚间排练课，请问晚间排练课的学费要付多少钱，能否分期付款？","东区文化中心合唱团晚间排练课的学费我已经交给老师了，临时有事要退学，退款手续是什么？"),
            ("在海洋展览馆进行水质调查的实习生，每次在场馆调查期间要完成哪些记录，最后由主管怎样审批？","水质调查的实习生如果在海洋展览馆调查期间意外受伤，要完成哪些记录，提交给哪个部门？"),
            ("我想了解一下冬季羽毛球训练营，计划报名周六下午的初级课程，训练营的课程学费有没有优惠？","冬季羽毛球训练营的初级课程上午和下午分别有什么安排？我听说周日上午有优惠，想知道改到周日上午会便宜多少。"),
            ("社区书店的积分兑换活动需要实名登记，登记时是不是必须使用本人的电话号码才能完成积分兑换？","在社区书店积分兑换活动中实名登记的电话号码已经停用了，我应该怎么修改积分兑换活动中登记的电话号码？"),
            ("如果我把孩子从预约参加的少儿美术班转到成人美术班，之前买的教材能不能继续使用？","之前买的教材从少儿美术班转到成人美术班还能使用吗？我只想知道成人美术班最低报名年龄是多少？"),
            ("王明参加的河流保护计划样本采集小组里，具体是谁负责样本冷藏及运送到学校实验室的交接工作？","想查询王明参加的河流保护计划样本采集小组经费安排，其中样本冷藏以及运送到学校实验室要由谁支付费用？"),
            ("大学工程训练营活动说明册上说参与培训的家长要在进场时出示预约凭证，那凭证没带可以补办吗？","大学工程训练营活动的说明册里提到家长进场时要出示预约凭证，那学生参加训练营时也要出示凭证吗？")
        ]
        for i, (a, b) in enumerate(pairs):
            with self.subTest(case=i):
                row = self.remember(a, renew=True)
                self.assertEqual(self.recall(b), [])
                self.f.revoke(row["id"])

    def test_reworded_multiclause_question(self):
        a = "给少年宫报名机器人编程课程的材料要准备什么，周末上课时，孩子怎样领取借来的设备，家长能不能在教室旁听？"
        b = "少年宫的机器人编程课程，报名要交哪些材料？周末孩子上课领用设备怎么操作，家长可否旁听？"
        row = self.remember(a)
        hit, = self.recall(b)
        self.assertEqual(hit["id"], row["id"])
        self.assertTrue(0 < hit["score"] < 1)
        self.assertEqual(self.recall("!" * 10), [])

    def test_source_domain_must_match_when_declared(self):
        body = "---\nvaks_id: private\ndomain: " + self.domain + "\n---\n登记手册"
        (self.folder / "private.md").write_text(body)
        self.catalog.sync(self.folder, space=self.domain)
        self.snapshot = self.catalog.load()
        self.f = self.service(self.db)
        pos = self.snapshot.notes["private"].anchor(5, 5)
        with self.assertRaises(IntegrityError):
            self.f.remember(self.cue, [pos], domain="别的项目", confirmed=True)
        self.remember(anchors=[pos])
        self.assertTrue(self.recall())

    def test_ambiguous_and_exact(self):
        self.remember("请问" + self.cue)
        exact = self.remember("告诉我" + self.cue, [self.b])
        self.assertEqual(self.recall(), [])
        self.assertEqual(self.recall("告诉我" + self.cue)[0]["id"], exact["id"])

    def test_negative_shadow_revoke_reopen_and_renew(self):
        positive = self.remember()
        negative = self.remember(kind="avoid")
        self.assertEqual([s["kind"] for s in self.recall()], ["avoid"])
        tomb = self.f.revoke(negative["id"])
        self.assertNotIn("cue", tomb)
        self.assertNotIn("anchors", tomb)
        self.assertEqual(tomb, self.f.revoke(negative["id"]))
        self.db.close()
        self.f = self.service(self.open("main"))
        self.assertEqual(self.recall()[0]["id"], positive["id"])
        self.assertEqual(self.f.status()["revoked"], [tomb])
        with self.assertRaises(IntegrityError):
            self.remember(kind="avoid")
        self.now += 1
        renewed = self.remember(kind="avoid", renew=True)
        self.assertEqual(self.recall()[0]["id"], renewed["id"])
        self.assertEqual(self.f.status()["revoked"], [])

    def test_overlap_and_duplicate_content_cannot_vote_twice(self):
        self.remember(anchors=[self.note.anchor(4, 5)])
        copy = self.snapshot.notes["copy"].anchor(4, 4)
        self.remember(anchors=[self.a, copy], kind="avoid")
        result = self.recall()
        self.assertEqual([(x["kind"], x["anchors"]) for x in result], [("avoid", [self.a])])

    def test_expiry_and_clock_skew(self):
        self.remember(ttl_days=1)
        self.now -= 1
        self.assertEqual(self.recall(), [])
        self.now += DAY
        self.assertTrue(self.recall())
        self.now += 1
        self.assertEqual(self.recall(), [])
        self.assertEqual(len(self.f.status()["pending"]), 1)
        self.remember(ttl_days=1, renew=True)
        self.assertEqual(self.recall()[0]["score"], 1.)

    def test_changed_or_removed_file_invalidates_the_whole_group(self):
        self.remember(anchors=[self.a, self.snapshot.notes["copy"].anchor(4, 4)])
        self.path.write_text(self.path.read_text() + "改在引用范围以外\n")
        self.assertEqual(self.recall(), [])
        self.assertEqual(len(self.f.status()["pending"]), 1)
        with self.assertRaises(IntegrityError):
            self.remember()
        self.catalog.sync(self.folder, space=self.domain)
        self.snapshot = self.catalog.load()
        self.f = self.service(self.db)
        self.assertEqual(self.recall(), [])
        self.remember(anchors=[self.snapshot.notes["slot"].anchor(4, 4)])
        self.assertTrue(self.recall())
        self.path.unlink()
        self.assertEqual(self.recall(), [])

    def test_move_keeps_verified_id_after_sync(self):
        self.remember()
        self.path.rename(self.folder / "moved.md")
        self.assertFalse(self.recall())
        self.catalog.sync(self.folder, space=self.domain)
        self.snapshot = self.catalog.load()
        self.f = self.service(self.db)
        self.assertEqual(self.recall()[0]["anchors"], [self.a])

    def test_backup_restore_rejects_partial_tampering(self):
        self.remember()
        neg = self.remember(kind="avoid")
        old = self.f.export()
        self.f.revoke(neg["id"])
        with self.assertRaises(IntegrityError):
            self.f.restore(old)
        backup = self.f.export()
        restored = self.service(self.open("backup"))
        bad = deepcopy(backup)
        bad["records"][-1]["answer"] = "恶意混入"
        with self.assertRaises(IntegrityError):
            restored.restore(bad)
        bad["sha256"] = digest(canonical({k: v for k, v in bad.items() if k != "sha256"}))
        with self.assertRaises(IntegrityError):
            restored.restore(bad)
        self.assertEqual(restored.export()["records"], [])
        with self.assertRaises(IntegrityError):
            Feedback(self.open("other"), replace(self.snapshot, space="other")).restore(backup)
        self.assertEqual(restored.restore(backup)["restored"], 2)
        self.assertEqual(restored.restore(backup)["restored"], 0)
        self.assertEqual(restored.export(), backup)
        self.assertEqual(restored.recall(self.cue, domain=self.domain), self.recall())
        self.path.unlink()
        stale = self.service(self.open("stale"))
        stale.restore(backup)
        self.assertEqual(len(stale.status()["pending"]), 1)
        self.assertFalse(stale.recall(self.cue, domain=self.domain))

    def test_candidate_limit_and_exact_overflow_abstention(self):
        for i in range(MAX_CANDIDATES):
            self.remember(anchors=[self.note.anchor(i + 6, i + 6)])
        self.assertEqual(len(self.recall()), 3)
        self.assertEqual(len(self.recall(limit=1)), 1)
        self.remember(kind="avoid")
        self.assertEqual(self.recall(), [])

    def test_concurrent_repeats_are_idempotent_and_readonly_is_supported(self):
        def save(_):
            db = open_db(self.base / "main")
            try:
                return self.service(db).remember(self.cue, [self.a], domain=self.domain, confirmed=True)["id"]
            finally:
                db.close()
        with ThreadPoolExecutor(3) as pool:
            keys = set(pool.map(save, range(6)))
        self.assertEqual(len(keys), 1)
        view = self.service(self.open("main", readonly=True))
        self.assertEqual(view.recall(self.cue, domain=self.domain), self.recall())
        self.assertEqual(len(view.status()["active"]), 1)



def replay():
    """Optional development replay. The service never opens prompts or score files."""
    import statistics
    import time
    from vaks.common import DEFAULT_DATA, ROOT, read_json

    prompts = ROOT / "study/pilot/prompts"
    past = read_json(prompts / "past.json")
    repeat = read_json(prompts / "repeat.json")
    expected = {x["id"]: x["anchors"] for x in past}
    assert len(past) == len(repeat) == len(expected) == 12
    assert {x["id"] for x in repeat} == set(expected)
    domain = "PPRG-test"
    with tempfile.TemporaryDirectory() as d:
        location = Path(d) / "feedback.sqlite"
        catalog = open_db(Path(d) / "snapshot.sqlite")
        try:
            source = Catalog(catalog)
            source.sync(DEFAULT_DATA, space=domain, frozen=True)
            snapshot = source.load()
        finally:
            catalog.close()
        db = open_db(location)
        start = 1800000000.
        try:
            f = Feedback(db, snapshot, clock=lambda: start)
            assert not any(f.recall(x["question"], domain=domain) for x in repeat)
            records = {x["id"]: f.remember(x["cue"], x["anchors"], domain=domain, confirmed=True)["id"]
                       for x in past}
            backup = f.export()
        finally:
            db.close()
        db = open_db(location)
        try:
            f = Feedback(db, snapshot, clock=lambda: start)
            exact, rewrites, wrong = [], [], []
            for x in past:
                result, = f.recall(x["cue"], domain=domain)
                if result["id"] == records[x["id"]] and result["anchors"] == x["anchors"]:
                    exact.append(x["id"])
            for x in repeat:
                k, text = x["id"], x["question"]
                result = f.recall(text, domain=domain, mode=x["mode"])
                if (len(result) == 1 and result[0]["id"] == records[k]
                        and result[0]["anchors"] == expected[k]):
                    rewrites.append(k)
                elif result:
                    wrong.append(k)
                assert f.recall(text, domain="other") == []
                assert f.recall(text, domain=domain, enabled=False) == []
            times = []
            for _ in range(5):
                for x in repeat:
                    t = time.perf_counter()
                    f.recall(x["question"], domain=domain, mode=x["mode"])
                    times.append(1000 * (time.perf_counter() - t))
            assert f.export() == backup
        finally:
            db.close()
        # Ask again after withdrawal of the correct mark, preserving every other mark.
        spill = []
        for x in repeat:
            db = open_db(":memory:")
            try:
                f = Feedback(db, snapshot, clock=lambda: start)
                f.restore(backup)
                f.revoke(records[x["id"]])
                if f.recall(x["question"], domain=domain, mode=x["mode"]):
                    spill.append(x["id"])
            finally:
                db.close()
        return dict(notes=len(snapshot.notes), exact=len(exact), rewrites=len(rewrites),
                    abstained=sorted(set(expected) - set(rewrites) - set(wrong)),
                    wrong=wrong, spill_after_revoke=spill, file_bytes=location.stat().st_size,
                    anchors=sum(map(len, expected.values())), matched_anchors=sum(
                        len(expected[k]) for k in rewrites),
                    warm_ms_p50=round(statistics.median(times), 2),
                    warm_ms_p95=round(sorted(times)[56], 2))


if __name__ == "__main__":
    unittest.main()
