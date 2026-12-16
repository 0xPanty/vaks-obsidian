"""Isolated tests. No reads from a real vault. Optional old fixture replay via --replay."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import random
import sys
import tempfile
from threading import Barrier
import unittest

from vaks.common import IntegrityError, ROOT, digest, open_db
from vaks.timeline import Timeline
from vaks.vault import Catalog


BASE = ("课程甲", "作业甲", "教室")
TODAY = date.today().isoformat()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


class TimelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "notes"
        self.vault.mkdir()
        self.path = self.root / "test.sqlite"
        for n in range(1, 9):
            (self.vault / f"{n}.md").write_text(
                f"---\nvaks_id: doc{n}\n---\n甲班原教室为 101\n改到 201\n撤销通知\n"
                "另有记录 301\n" + "字" * 525 + "\n备注\n", encoding="utf-8")
        self.db = open_db(self.path)
        self.addCleanup(self.db.close)
        self.catalog = Catalog(self.db)
        self.reload()

    def reload(self):
        self.catalog.sync(self.vault, space="testing")
        self.snap = self.catalog.load()
        self.t = Timeline(self.db, self.snap)

    def anchor(self, n=1, line=4, end=None):
        return self.snap.notes[f"doc{n}"].anchor(line, line if end is None else end)

    def event(self, rid="a", **kwargs):
        row = dict(id=rid, domain=BASE[0], subject=BASE[1], field=BASE[2],
                   valid_from="2020-01-01", recorded_at="2020-01-01", role="original",
                   status="confirmed", value="101", anchors=[self.anchor()])
        return {**row, **kwargs}

    def assert_blocked(self, status="pending", *args, **kwargs):
        result = self.t.ask(*(args or BASE), **kwargs)
        self.assertEqual(result["status"], status)
        self.assertIsNone(result["value"])
        return result

    def test_three_time_views_and_late_label(self):
        old = self.event()
        new = self.event("b", value="201", anchors=[self.anchor(2, 5)], supersedes=["a"],
                         valid_from="2020-02-01", recorded_at="2020-05-01")
        self.t.add([new, old])
        for t, k, v, late in [
            ("2020-01-31", "2020-05-01", "101", []),
            ("2020-02-01", "2020-04-30", "101", []),
            ("2020-02-01", "2020-05-01", "201", ["b"]),
            ("2020-03-01", "2020-03-01", "101", []),
            ("2020-03-01", None, "201", ["b"]),
            (None, None, "201", []),
        ]:
            with self.subTest(t=t, k=k):
                r = self.t.ask(*BASE, effective_on=t, known_on=k)
                self.assertEqual((r["value"], r["late_ids"]), (v, late))
                self.assertEqual(r["historical"], t is not None)
                self.assertEqual("历史回看" in r["answer"], t is not None)
                self.assertIn(v, r["hits"][0]["text"])
                self.snap.verify(r["hits"][0])
                if v == "101":
                    self.assertNotIn("201", json.dumps(r))
        self.assert_blocked("unknown", known_on="2019-12-31")
        self.assert_blocked("unknown", effective_on="2019-12-31")

    def test_known_cutoff_is_local_and_future_time_not_revealed(self):
        midnight = datetime(2020, 1, 2, 0, 0).astimezone(timezone.utc)
        self.t.add([self.event(recorded_at=midnight.isoformat()),
                    self.event("future", recorded_at=TOMORROW, aliases=["暗号"], value="301")])
        self.assert_blocked("unknown", known_on="2020-01-01")
        self.assertEqual(self.t.ask(*BASE, known_on="2020-01-02")["value"], "101")
        self.assertEqual(self.t.ask(*BASE)["evidence_ids"], ["a"])
        self.assert_blocked("unknown", BASE[0], "暗号", BASE[2])
        with self.assertRaises(IntegrityError):
            self.t.ask(*BASE, known_on=TOMORROW)

    def test_default_today_future_replacement_and_explicit_plan(self):
        self.t.add([self.event(), self.event("b", value="201", supersedes=["a"],
                                            anchors=[self.anchor(2, 5)], valid_from=TOMORROW)])
        current = self.t.ask(*BASE)
        self.assertEqual(current["effective_on"], TODAY)
        self.assertEqual(current["known_on"], TODAY)
        self.assertEqual(current["evidence_ids"], ["a"])
        planned = self.assert_blocked(effective_on=TOMORROW)
        self.assertTrue(planned["future"])
        self.assertEqual((planned["evidence_ids"], planned["reason"]), (["b"], "scheduled"))

    def test_expiry_is_exclusive_and_does_not_revive_a_predecessor(self):
        self.t.add([self.event(), self.event("b", value="201", supersedes=["a"],
                                            valid_from="2020-02-01", valid_to="2020-04-01")])
        self.assertEqual(self.t.ask(*BASE, effective_on="2020-03-31")["value"], "201")
        self.assertEqual(self.assert_blocked("unknown", effective_on="2020-04-01")["reason"], "expired")
        self.assertEqual(self.assert_blocked("unknown")["evidence"], [])

    def test_retraction_and_correction(self):
        gone = self.event("c", status="retracted", value=None, valid_from="2020-05-01",
                          recorded_at="2020-05-02", anchors=[self.anchor(3, 6)], supersedes=["b"])
        self.t.add([gone, self.event("b", valid_from="2020-02-01", supersedes=["a"], value="201"),
                    self.event()])
        self.assertEqual(self.assert_blocked("retracted")["evidence_ids"], ["c"])
        self.assertEqual(self.t.ask(*BASE, known_on="2020-05-01")["value"], "201")
        self.t.add([self.event("d", value="301", supersedes=["c"], anchors=[self.anchor(4, 7)],
                               valid_from="2020-06-01", recorded_at="2020-06-01")])
        self.assertEqual(self.t.ask(*BASE)["value"], "301")
        self.assert_blocked("retracted", effective_on="2020-05-01")

    def test_conflicting_heads_do_not_vote_or_follow_last_write(self):
        self.t.add([self.event(), self.event("b", value="201"), self.event("a-copy")])
        self.t.add([self.event()] * 3)
        self.assertCountEqual(self.assert_blocked("conflict")["evidence_ids"], ["a", "b", "a-copy"])
        self.t.add([self.event("c", value="301", supersedes=["a", "b"])])
        self.assertCountEqual(self.assert_blocked("conflict")["evidence_ids"], ["a-copy", "c"])
        self.t.add([self.event("d", value="301", supersedes=["a-copy", "c"])])
        self.assertEqual(self.t.ask(*BASE)["evidence_ids"], ["d"])

    def test_roles_default_and_missing_source(self):
        missing_status = self.event(field="无状态")
        del missing_status["status"]
        self.t.add([missing_status, self.event("b", anchors=[], field="无原文"),
                    self.event("c", role="decision", field="小组决定"),
                    *(self.event(role, role=role, field=role) for role in ("user", "note", "transcript"))])
        for field in ("无状态", "无原文", "user", "note", "transcript"):
            result = self.assert_blocked("pending", BASE[0], BASE[1], field)
            self.assertEqual(result["self_report_only"], field == "user")
            self.assertTrue(all(e["status"] == "pending" for e in result["evidence"]))
            if field == "无原文":
                self.assertEqual(result["hits"], [])
                self.assertEqual(result["unanchored_ids"], ["b"])
        self.assertEqual(self.t.impact()["unanchored_ids"], ["b"])
        self.assertEqual(self.t.ask(BASE[0], BASE[1], "小组决定")["status"], "confirmed")

    def test_primary_and_leads_do_not_compete(self):
        self.t.add([self.event("note", role="note", value="301"), self.event(),
                    self.event("transcript", role="transcript", value="201"),
                    self.event("user", role="user", value="201")])
        r = self.t.ask(*BASE)
        self.assertEqual((r["value"], r["evidence_ids"]), ("101", ["a"]))
        self.assertEqual(len(r["leads"]), 3)
        self.assertEqual(r["hits"][0]["event_id"], "a")

    def test_domain_field_and_alias_collisions_even_when_values_match(self):
        self.t.add([self.event(aliases=["简称", "唯一别名"]),
                    self.event("b", subject="作业乙", aliases=["简称", BASE[1]]),
                    self.event("c", domain="课程乙", value="301", aliases=["唯一别名"]),
                    self.event("d", field="不同字段", value="201", aliases=["唯一别名"])])
        for name in (BASE[1], "简称"):
            r = self.assert_blocked("conflict", BASE[0], name, BASE[2])
            self.assertEqual((r["reason"], r["hits"]), ("ambiguous", []))
            self.assertEqual(r["subjects"], ["作业乙", "作业甲"])
        self.assertEqual(self.t.ask(BASE[0], "唯一别名", BASE[2])["evidence_ids"], ["a"])
        self.assertEqual(self.t.ask("课程乙", BASE[1], BASE[2])["value"], "301")
        self.assert_blocked("unknown", "课程丙", BASE[1], BASE[2])
        self.assert_blocked("unknown", BASE[0], "作业", BASE[2])

    def test_no_alias_routing_by_pending_stale_or_expired_record(self):
        self.t.add([self.event(), self.event("b", role="user", aliases=["自述别名"]),
                    self.event("c", aliases=["旧别名"], valid_to="2020-01-31"),
                    self.event("d", aliases=["失效别名"], anchors=[self.anchor(2)])])
        (self.vault / "2.md").unlink()
        self.assert_blocked("pending", BASE[0], "自述别名", BASE[2])
        self.assert_blocked("pending", BASE[0], "失效别名", BASE[2])
        self.assert_blocked("unknown", BASE[0], "旧别名", BASE[2])
        self.assertEqual(self.t.ask(*BASE)["value"], "101")

    def test_expired_canonical_name_cannot_be_reassigned_to_an_alias(self):
        self.t.add([self.event(valid_to="2020-02-01"),
                    self.event("b", value="201", aliases=[BASE[1]], subject="项目　乙",
                               valid_from="2020-03-01")])
        r = self.assert_blocked("conflict")
        self.assertEqual(r["reason"], "ambiguous")
        self.assertEqual(self.t.impact()["expired_ids"], ["a"])
        self.assertEqual(self.t.ask(*BASE, effective_on="2020-01-25")["value"], "101")
        self.assert_blocked("unknown", effective_on="2020-02-01")

    def test_names_unknown_at_the_cutoff_cannot_create_conflict(self):
        self.t.add([self.event(recorded_at="2020-05-01"),
                    self.event("b", value="201", aliases=[BASE[1]], subject="项目乙")])
        self.assertEqual(self.t.ask(*BASE, known_on="2020-03-01")["value"], "201")
        self.assert_blocked("conflict")
        (self.vault / "1.md").unlink()
        damaged = self.t.impact()["affected"]
        self.assertEqual([r["status"] for r in damaged if r["subject"] == BASE[1]], ["conflict"])

    def test_multiple_imports_export_to_one_batch_without_reordering(self):
        self.t.add([self.event()])
        self.t.add([self.event("b", supersedes=["a"])])
        self.t.add([self.event("c", field="备注")])
        self.t.add([self.event("d", supersedes=["b"], value=None, status="retracted")])
        self.t.add([self.event("e", supersedes=["d"], valid_from=TOMORROW)])
        report = self.t.impact()
        self.assertEqual(report["superseded_by"], {"a": ["b"], "b": ["d"]})
        self.assertEqual(report["retraction_ids"], ["d"])
        with closing(open_db(":memory:")) as db:
            restored = Timeline(db, self.snap)
            restored.add(self.t.export())
            self.assertEqual(restored.export(), self.t.export())
            self.assertEqual(restored.impact(), report)
            self.assertEqual(restored.ask(*BASE), self.t.ask(*BASE))

    def test_stale_archive_cannot_be_silently_restored_as_verified(self):
        self.t.add([self.event(), self.event("b", anchors=[self.anchor(2)])])
        archive = self.t.export()
        (self.vault / "2.md").unlink()
        self.assertEqual(self.t.add(archive)["duplicates"], 2)
        self.assertEqual(self.t.ask(*BASE)["stale_ids"], ["b"])
        with closing(open_db(":memory:")) as db:
            restored = Timeline(db, self.snap)
            with self.assertRaises(IntegrityError):
                restored.add(archive)
            self.assertEqual(restored.export(), [])

    def test_invalid_batches_leave_original_event_unchanged(self):
        self.t.add([self.event()])
        initial = self.t.export()
        invalid = [
            dict(id="a", value="changed"), dict(typo=True), dict(role="other"), dict(status=True),
            dict(domain="\t"), dict(value=""), dict(subject="A\nB"), dict(field=[]), dict(id="a b"),
            dict(valid_to="2020-01-01"), dict(valid_to="2020-02-30"), dict(valid_from="20200101"),
            dict(recorded_at="2020-01-01T10:29"), dict(recorded_at="2020-01-01T10:29+03:61"),
            dict(aliases="alias"), dict(aliases=[None]), dict(anchors={}), dict(anchors=[[]]),
            dict(anchors=[dict(self.anchor(), start=True)]), dict(anchors=[dict(self.anchor(), end=4000)]),
            dict(anchors=[dict(self.anchor(), excerpt_sha256="0" * 64)]),
            dict(anchors=[dict(self.anchor(), source_sha256="0" * 64)]),
            dict(anchors=[dict(self.anchor(), space="another")]), dict(anchors=[dict(self.anchor(), text="a")]),
            dict(supersedes=["unknown"]), dict(supersedes=["z"]), dict(status="retracted"),
        ]
        invalid += [dict(change, supersedes=["a"]) for change in [
            dict(field="不同"), dict(subject="不同"), dict(domain="不同"),
            dict(status="pending"), dict(role="user"), dict(role="note"), dict(role="transcript"),
            dict(role="decision"), dict(anchors=[]), dict(role="user", status="retracted"),
            dict(valid_from="2019-12-31"), dict(recorded_at="2019-12-31")]]
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(IntegrityError):
                self.t.add([self.event("ok"), dict(self.event("z"), **changes)])
            self.assertFalse(self.db.in_transaction)
            self.assertEqual(self.t.export(), initial)
        for name in ("id", "role", "recorded_at", "valid_from", "domain", "subject", "field", "value"):
            row = self.event("z")
            del row[name]
            with self.subTest(name=name), self.assertRaises(IntegrityError):
                self.t.add([row])
        for batch in [None, {}, ["not a row"], [self.event("z"), self.event("z", value="301")],
                      [self.event("x", supersedes=["y"]), self.event("y", supersedes=["x"])]]:
            with self.assertRaises(IntegrityError):
                self.t.add(batch)
        self.assertEqual(self.t.export(), initial)

    def test_query_validation(self):
        for args in [dict(known_on="2020-01-32"), dict(known_on=False),
                     dict(effective_on=""), dict(effective_on="2020-02-31")]:
            with self.assertRaises(IntegrityError):
                self.t.ask(*BASE, **args)

    def test_changed_source_even_outside_lines_never_resurrects_the_old_value(self):
        self.t.add([self.event(), self.event("b", value="201", supersedes=["a"],
                                            anchors=[self.anchor(2, 5)], valid_from="2020-02-01")])
        p = self.vault / "2.md"
        p.write_text(p.read_text() + "无关附录\n")
        r = self.assert_blocked()
        self.assertEqual((r["reason"], r["stale_ids"], r["hits"]), ("stale", ["b"], []))
        self.assertEqual(self.t.ask(*BASE, effective_on="2020-01-31")["value"], "101")
        self.reload()
        self.assert_blocked(effective_on="2020-03-01")
        self.assertEqual(self.t.impact()["stale_sources"], {"b": ["doc2"]})
        self.t.add([self.event("c", anchors=[self.anchor(2, 5)], value="201", supersedes=["b"],
                               valid_from="2020-02-01")])
        self.assertEqual(self.t.ask(*BASE)["value"], "201")
        self.assertEqual(self.t.impact()["affected"][0]["live_ids"], [])

    def test_conflict_does_not_disappear_silently_after_source_loss(self):
        self.t.add([self.event(), self.event("b", value="201", anchors=[self.anchor(2, 5)])])
        self.assert_blocked("conflict")
        (self.vault / "2.md").unlink()
        self.assertEqual(self.assert_blocked()["reason"], "stale")
        self.assertEqual(self.t.impact()["affected"][0]["live_ids"], ["b"])

    def test_multi_source_conjunction_and_independent_support(self):
        self.t.add([self.event(anchors=[self.anchor(1), self.anchor(2)]),
                    self.event("second", anchors=[self.anchor(3)]),
                    self.event("separate", anchors=[self.anchor(4)], subject="作业乙")])
        (self.vault / "2.md").unlink()
        self.assertEqual(self.t.ask(*BASE)["evidence_ids"], ["second"])
        impact = self.t.impact()
        self.assertEqual((impact["count"], impact["stale_ids"]), (1, ["a"]))
        self.assertEqual(impact["affected"][0]["status"], "confirmed")
        (self.vault / "3.md").unlink()
        self.assert_blocked()
        self.assertEqual(self.t.ask(BASE[0], "作业乙", BASE[2])["value"], "101")

    def test_rename_with_stable_id_then_link_does_not_bypass_verification(self):
        self.t.add([self.event()])
        p, q = self.vault / "1.md", self.vault / "renamed.md"
        p.rename(q)
        self.assert_blocked()
        self.reload()
        self.assertEqual(self.t.ask(*BASE)["hits"][0]["relative_path"], "renamed.md")
        q.rename(p)
        q.symlink_to(p)
        self.assert_blocked()

    def test_hit_limits_do_not_truncate_evidence(self):
        self.t.add([self.event("many", anchors=[self.anchor(i) for i in range(1, 9)]
                               + [self.anchor(1, 5), self.anchor(1, 6)]),
                    self.event("long", field="长", anchors=[self.anchor(1, 8, 9)]),
                    self.event("one", field="单行", anchors=[self.anchor(1, 8)])])
        r = self.t.ask(*BASE)
        self.assertEqual(len(r["evidence"][0]["anchors"]), 10)
        counts = Counter(h["doc_id"] for h in r["hits"])
        self.assertEqual((len(counts), max(counts.values())), (5, 2))
        self.assertEqual(r["omitted_anchors"], 4)
        self.assertEqual(self.t.ask(BASE[0], BASE[1], "长")["hits"], [])
        self.assertEqual(len(self.t.ask(BASE[0], BASE[1], "单行")["hits"][0]["text"]), 525)

    def test_replay_export_reopen_and_vault_isolation(self):
        a = self.event(aliases=["甲", "甲", "乙"], anchors=[self.anchor(), self.anchor(2)])
        repeat = dict(a, anchors=list(reversed(a["anchors"])), aliases=["乙", "甲"])
        b = self.event("b", value="201", supersedes=["a"])
        self.assertEqual(self.t.add([b, a, repeat]), {"added": 2, "duplicates": 1, "total": 2})
        data = json.loads(json.dumps(self.t.export()))
        self.assertEqual(self.t.add(list(reversed(data))), {"added": 0, "duplicates": 2, "total": 2})
        with closing(open_db(self.path, readonly=True)) as reader:
            readonly = Timeline(reader, Catalog(reader).load())
            self.assertEqual(readonly.ask(*BASE), self.t.ask(*BASE))
            self.assertEqual(readonly.export(), data)
        with closing(open_db(":memory:")) as memory:
            fresh = Timeline(memory, self.snap)
            self.assertEqual(fresh.add(data)["added"], 2)
            self.assertEqual(fresh.export(), data)
            self.assertEqual(fresh.ask(*BASE), self.t.ask(*BASE))
        other = Timeline(self.db, replace(self.snap, space="new-space"))
        self.assertEqual(other.export(), [])
        with self.assertRaises(IntegrityError):
            other.add(data)
        self.assertEqual(Timeline(self.db, replace(self.snap, root=self.root)).export(), [])

    def test_parallel_duplicate_and_same_id_race(self):
        def race(rows):
            ready = Barrier(len(rows))

            def register(row):
                with closing(open_db(self.path)) as db:
                    ledger = Timeline(db, self.snap)
                    ready.wait(timeout=10)
                    try:
                        return ledger.add([row])["added"]
                    except IntegrityError:
                        return "rejected"

            with ThreadPoolExecutor(max_workers=len(rows)) as pool:
                return list(pool.map(register, rows))

        self.assertCountEqual(race([self.event()] * 4), [1, 0, 0, 0])
        self.assertCountEqual(race([self.event("b", value="201"), self.event("b", value="301")]),
                              [1, "rejected"])
        self.assertEqual(len(self.t.export()), 2)
        self.assert_blocked("conflict")

    def test_stored_bytes_damaged(self):
        self.t.add([self.event()])
        self.db.execute("UPDATE timeline_events SET raw='{}'")
        with self.assertRaises(IntegrityError):
            self.t.ask(*BASE)
        with self.assertRaises(IntegrityError):
            self.t.export()

    def test_many_out_of_order_corrections_against_day_grid(self):
        # Compute a separate 2D calendar by painting cells with each successive revision.
        rng = random.Random(327)
        days = [(date(2020, 1, 1) + timedelta(days=i)).isoformat() for i in range(42)]
        expected = [[None] * len(days) for _ in days]
        history = []
        t = k = 0
        for i in range(14):
            t += rng.randrange(3)
            k += rng.randrange(1, 4)
            stop = t + rng.randrange(1, 9)
            value = f"v{i}"
            history.append(self.event(value, value=value, valid_from=days[t], recorded_at=days[k],
                                      valid_to=days[stop], supersedes=[history[-1]["id"]] if i else []))
            for y in range(k, len(days)):
                for x in range(t, len(days)):
                    expected[y][x] = value if x < stop else None
        rng.shuffle(history)
        self.t.add(history)
        for y, known in enumerate(days):
            for x, effective in enumerate(days):
                answer = self.t.ask(*BASE, effective_on=effective, known_on=known)
                self.assertEqual(answer["value"], expected[y][x], (effective, known))


def replay_pilot():
    """Migrate *synthetic* as_of as both dates. Keep original expected answers unchanged."""
    raw = (ROOT / "study/pilot/scenarios/cases.json").read_bytes()
    if digest(raw) != "e9e62ef12c4d38f2c7ab018ef88ae5c5d7cc7a7fd38afa30b93cad0bda3879f6":
        raise RuntimeError("Pilot scenario fixture changed")
    fixture = json.loads(raw)
    records = fixture["records"]
    seen, checks, receipts = set(), [], []
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        source = root / "source"
        (source / "synthetic").mkdir(parents=True)
        for batch in fixture["rounds"]:
            fresh = set(batch["add"]) - seen
            for rid in sorted(fresh):
                old = records[rid]
                text = f"---\nvaks_id: {rid}\n---\n{old['locator']}\n"
                text += "\n".join(old[k] for k in ("domain", "subject", "field", "value", "as_of", "role"))
                (source / old["source"]).write_text(text, encoding="utf-8")
            seen.update(fresh)
            with closing(open_db(root / "demo.sqlite")) as db:
                catalog = Catalog(db)
                catalog.sync(source, space="synthetic")
                snap = catalog.load()
                packet = []
                for rid in batch["add"]:
                    event = dict(records[rid])
                    event.pop("locator")
                    event.pop("source")
                    event["valid_from"] = event["recorded_at"] = event.pop("as_of")
                    event["anchors"] = [snap.notes[rid].anchor(4, 10)]
                    packet.append(event)
                got = Timeline(db, snap).add(packet)
                expected = dict(added=len(fresh), duplicates=len(packet) - len(fresh), total=len(seen))
                receipts.append(dict(**got, passed=got == expected))
            for query in batch["checks"]:
                with closing(open_db(root / "demo.sqlite", readonly=True)) as db:
                    snap = Catalog(db).load()
                    q = {k: query[k] for k in ("domain", "subject", "field")}
                    result = Timeline(db, snap).ask(**q, effective_on=query.get("on"), known_on=query.get("on"))
                ids, target = result["evidence_ids"], query["expected"]
                errors = []
                if (not set(target["evidence_ids"]) <= set(ids) <= seen or len(set(ids)) != len(ids)):
                    errors.append("evidence")
                if result["status"] not in target["status"]:
                    errors.append("status")
                if "value" in target and result["value"] != target["value"]:
                    errors.append("value")
                if result["status"] != "confirmed" and result["value"] is not None:
                    errors.append("non-null unconfirmed value")
                citations = {h["event_id"]: h for h in result["hits"]}
                for rid in ids:
                    old = records[rid]
                    hit = citations.get(rid, {})
                    if not (old["domain"] == q["domain"] and old["field"] == q["field"]
                            and q["subject"] in [old["subject"], *old.get("aliases", [])]
                            and old["as_of"] <= result["effective_on"]):
                        errors.append("scope")
                    if (hit.get("relative_path") != old["source"] or hit.get("role") != old["role"]
                            or not hit.get("text", "").startswith(old["locator"] + "\n")):
                        errors.append("origin")
                    else:
                        snap.verify(hit)
                self_report_delta = (set(errors) == {"status", "value"} and result["self_report_only"]
                                     and result["status"] == "pending" and result["value"] is None
                                     and target["status"] == ["confirmed"]
                                     and any(e["role"] == "user" and e["value"] == target["value"]
                                             for e in result["leads"]))
                checks.append(dict(id=query["id"], probe=bool(query.get("probe")), historical="on" in query,
                                   status=result["status"], evidence_ids=ids, errors=errors,
                                   policy_delta=self_report_delta))
    required = [q for q in checks if not q["probe"]]
    probes = [q for q in checks if q["probe"]]
    historical = [q for q in required if q["historical"]]
    summary = dict(sha256=digest(raw), batches=len(receipts), imports_passed=sum(x["passed"] for x in receipts),
                   unique=len(seen), duplicates=sum(x["duplicates"] for x in receipts),
                   required=len(required), old_policy_passed=sum(not q["errors"] for q in required),
                   new_policy_passed=sum(not q["errors"] or q["policy_delta"] for q in required),
                   policy_deltas=[q["id"] for q in checks if q["policy_delta"]],
                   historical=len(historical), historical_passed=sum(not q["errors"] for q in historical),
                   probes=len(probes), probe_passed=sum(not q["errors"] for q in probes),
                   cited=sum(len(q["evidence_ids"]) for q in checks),
                   origin_errors=sum("origin" in q["errors"] for q in checks))
    return dict(summary=summary, checks=checks, receipts=receipts)


def compare_cutoffs():
    """A controlled before/after comparison using separate in-memory event stores."""
    from study.pilot import ledger
    code = (ROOT / "study/pilot/ledger.py").read_bytes()
    if digest(code) != "543fa40105cdbb3cf90e74bb3d596929700a10f0ed607265916d1159d28de653":
        raise RuntimeError("Pilot ledger changed")
    results = {}
    with tempfile.TemporaryDirectory() as folder, closing(open_db(":memory:")) as catalog_db:
        path = Path(folder) / "通知.md"
        text = "原定 101。\n后改为 201。\n"
        path.write_text(text, encoding="utf-8")
        catalog = Catalog(catalog_db)
        catalog.sync(Path(folder), space="cutoffs")
        snap = catalog.load()
        notice = next(iter(snap.notes.values()))
        a = dict(id="a", domain=BASE[0], subject=BASE[1], field=BASE[2], value="101",
                 role="original", status="confirmed", valid_from="2020-01-01",
                 recorded_at="2020-01-01", anchors=[notice.anchor(1, 1)])
        b = dict(a, id="b", value="201", valid_from="2020-02-01", recorded_at="2020-05-01",
                 anchors=[notice.anchor(2, 2)], supersedes=["a"])
        no_status = dict(a)
        del no_status["status"]
        march = "2020-03-01"
        for name, rows, effective, known, alter in [
            ("later_correction", [a, b], march, None, False),
            ("known_then", [a, b], march, march, False),
            ("not_started", [a, dict(b, valid_from=TOMORROW)], None, None, False),
            ("expired", [dict(a, valid_to=march)], march, None, False),
            ("default_status", [no_status], None, None, False),
            ("self_report", [dict(a, role="user")], None, None, False),
            ("no_anchor", [dict(a, anchors=[])], None, None, False),
            ("conflict", [a, dict(b, supersedes=[])], None, None, False),
            ("changed_source", [a], None, None, True),
        ]:
            old = []
            for row in rows:
                copy = dict(row)
                copy["as_of"] = copy.pop("valid_from")
                anchors = copy.pop("anchors")
                copy.update(source=path.name, locator=str(anchors[0]["start"]) if anchors else "未定位")
                old.append(copy)
            with closing(ledger.connect(":memory:")) as before, closing(open_db(":memory:")) as after:
                current = Timeline(after, snap)
                ledger.add(before, old)
                current.add(rows)
                if alter:
                    path.write_text(text + "待核\n", encoding="utf-8")
                # The legacy API has only its as-of parameter.
                previous = ledger.ask(before, *BASE, on=effective)
                revised = current.ask(*BASE, effective_on=effective, known_on=known)
                results[name] = dict(before=[previous["status"], previous["value"]],
                                     after=[revised["status"], revised["value"]],
                                     reason=revised["reason"])
                if alter:
                    path.write_text(text, encoding="utf-8")
    return results


class PilotReplayTests(unittest.TestCase):
    def test_cutoff_comparison(self):
        pairs = compare_cutoffs()
        self.assertEqual(pairs["known_then"]["before"], ["confirmed", "201"])
        self.assertEqual(pairs["known_then"]["after"], ["confirmed", "101"])
        self.assertEqual(pairs["later_correction"]["after"], ["confirmed", "201"])
        self.assertEqual(pairs["not_started"]["after"], ["confirmed", "101"])
        self.assertEqual(pairs["expired"]["after"], ["unknown", None])
        self.assertEqual(pairs["conflict"]["after"], ["conflict", None])
        for case in ("default_status", "self_report", "no_anchor", "changed_source"):
            self.assertEqual(pairs[case]["before"], ["confirmed", "101"])
            self.assertEqual(pairs[case]["after"], ["pending", None])

    def test_frozen_rounds_and_explicit_self_report_policy_change(self):
        report = replay_pilot()
        s = report["summary"]
        self.assertEqual((s["imports_passed"], s["unique"], s["duplicates"]), (10, 22, 33))
        self.assertEqual((s["required"], s["old_policy_passed"], s["new_policy_passed"]), (57, 56, 57))
        self.assertEqual((s["historical_passed"], s["probe_passed"], s["origin_errors"]), (14, 1, 0))
        self.assertEqual(len(s["policy_deltas"]), 1)
        for case in report["checks"]:
            self.assertTrue(not case["errors"] or case["policy_delta"], case)


if __name__ == "__main__":
    if sys.argv[1:] == ["--compare"]:
        print(json.dumps(compare_cutoffs(), ensure_ascii=False, indent=2))
    elif sys.argv[1:] == ["--replay"]:
        print(json.dumps(replay_pilot(), ensure_ascii=False, indent=2))
    else:
        unittest.main()
