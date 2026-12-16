"""End-to-end checks for the collection page using only synthetic local notes."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from extensions.collect.app import Collector
from vaks.common import IntegrityError
from vaks.indexing import index
from vaks.workspace import Workspace


REJECTED = (ValueError, IntegrityError)


class CollectionFlow(unittest.TestCase):
    question = "花廊开放时间和亲子场例外是什么？"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.notes = Path(temp.name) / "笔记"
        self.notes.mkdir()
        self.run = Path(temp.name) / "索引"
        self.main = self.notes / "花廊.md"
        self.extra = self.notes / "亲子场.md"
        self.main.write_text("---\nvaks_id: garden\ndomain: 园艺\n---\n"
                             "# 日程\n花廊每天九点开放。\n十七点闭馆。\n咨询 Desk。\n"
                             + "".join(f"附注 {n}\n" for n in range(42)) + "次日 DESK。\n")
        self.extra.write_text("---\nvaks_id: family\n---\n# 例外\n亲子场十点开放。\n")
        (self.notes / "画展.md").write_text("---\nvaks_id: art\ndomain: 美术\n---\n画展八点开放。\n")
        self.sync()
        self.ws = self.open()
        self.c = Collector(self.ws)

    def sync(self):
        index(self.notes, self.run, space="园艺", frozen=False, semantic=False)

    def open(self, read_only=False):
        ws = Workspace.open(self.run, semantic="off", read_only=read_only)
        self.addCleanup(ws.close)
        return ws

    def search(self, doc="garden", needle="", **kw):
        args = dict(question=self.question, doc_id=doc, needle=needle)
        return self.c.invoke("search", {**args, **kw})

    @staticmethod
    def select(row, start, end):
        return dict(packet_id=row["packet_id"], ref=row["ref"], start=start, end=end)

    def pair(self):
        return [self.select(self.search(needle="九点"), 6, 7),
                self.select(self.search("family", "亲子场"), 5, 5)]

    def preview(self, sources):
        return self.c.invoke("preview", {"sources": sources})

    def unsaved(self):
        self.assertFalse((self.run / "personal.sqlite").exists())

    def test_cross_file_preview_save_reopen_and_revoke(self):
        packet = self.preview(self.pair())
        self.assertEqual(packet["question"], self.question)
        self.assertEqual([(h["ref"], h["path"], h["start"], h["end"], h["text"])
                          for h in packet["hits"]],
                         [("S1", self.main.name, 6, 7, "花廊每天九点开放。\n十七点闭馆。"),
                          ("S2", self.extra.name, 5, 5, "亲子场十点开放。")])
        self.unsaved()
        cmd = dict(packet_id=packet["packet_id"], confirmed=True)
        self.assertIs(self.c.invoke("mark", cmd)["saved"], True)
        self.ws.close()
        ws = self.open()
        item, = ws.invoke("marks", {})["active"]
        self.assertEqual((item["kind"], item["ttl_days"], item["mode"], item["domain"]),
                         ("prefer", 90, "auto", "园艺"))
        self.assertEqual(ws.invoke("entries", {})["events"], [])
        query = dict(question=self.question)
        self.assertEqual(ws.invoke("search", query)["diagnostics"]["memory"], [])
        query["use_memory"] = True
        recalled, = ws.invoke("search", query)["diagnostics"]["memory"]
        self.assertEqual(recalled["id"], item["id"])
        self.assertEqual(recalled["complete_positions"], 2)
        self.assertEqual({(x["doc_id"], x["start"], x["end"]) for x in recalled["coverage"]},
                         {("garden", 6, 7), ("family", 5, 5)})
        self.assertFalse(ws.invoke("search", dict(query, domain="美术"))["diagnostics"]["memory"])
        ws.invoke("revoke", dict(id=item["id"], revision=item["revision"], confirmed=True))
        self.assertEqual(ws.invoke("search", query)["diagnostics"]["memory"], [])

    def test_repeat_does_not_renew(self):
        def save():
            packet = self.preview(self.pair())
            self.c.invoke("mark", dict(packet_id=packet["packet_id"], confirmed=True))
            current, = self.ws.invoke("marks", {})["active"]
            return current
        self.assertEqual(save(), save())

    def test_default_domain_and_body_only(self):
        health = self.c.invoke("health", {})
        self.assertEqual(health["space"], "园艺")
        self.assertEqual({(f["doc_id"], f["first"], f["last"]) for f in health["files"]},
                         {("garden", 5, 51), ("family", 4, 5)})
        page = self.search()
        self.assertEqual((page["start"], page["end"], page["match"]), (5, 44, None))
        self.assertEqual(page["text"].split("\n"), self.main.read_text().splitlines()[4:44])
        self.assertEqual(self.search(needle="desk")["match"], 8)
        self.assertEqual(self.search(needle="DeSk", start=9)["match"], 51)
        for options in (dict(doc="art"), dict(doc="missing"), dict(needle="vaks_id"),
                        dict(start=4), dict(start=52), dict(start=True), dict(question=" ")):
            with self.subTest(options=options), self.assertRaises(REJECTED):
                self.search(**options)
        self.unsaved()

    def test_only_issued_visible_lines_of_one_question(self):
        page = self.search()
        selected = self.select(page, 6, 7)
        other = self.select(self.search("family", question="亲子场在哪里？"), 5, 5)
        rows = [self.select(page, n, n) for n in range(6, 23)]
        self.assertEqual(len(self.preview(rows[:16])["hits"]), 16)
        bad = [[], rows, [selected, selected], [selected, other], [dict(selected, ref="S2")],
               [dict(selected, start=4)], [dict(selected, end=45)], [dict(selected, end=5)],
               [dict(selected, end=7.0)], [dict(selected, packet_id="unknown")],
               [dict(selected, text="替换原文")]]
        for i, sources in enumerate(bad):
            with self.subTest(case=i), self.assertRaises(REJECTED):
                self.preview(sources)
        self.unsaved()

    def test_mark_requires_preview_and_explicit_confirmation(self):
        pair = self.pair()
        packet = self.preview(pair)
        cmd = {"packet_id": packet["packet_id"]}
        normal = self.ws.invoke("search", dict(question=self.question))
        with self.assertRaises(REJECTED):
            h = normal["hits"][0]
            self.preview([dict(packet_id=normal["packet_id"], ref=h["ref"],
                               start=h["start"], end=h["end"])])
        for options in (dict(packet_id=normal["packet_id"], confirmed=True), cmd, dict(cmd, confirmed=False), dict(cmd, confirmed=1),
                        dict(cmd, confirmed="true"), dict(cmd, confirmed=True, renew=True),
                        dict(packet_id=pair[0]["packet_id"], confirmed=True),
                        dict(packet_id="unknown", confirmed=True)):
            with self.subTest(options=options), self.assertRaises(REJECTED):
                self.c.invoke("mark", options)
        self.unsaved()

    def test_receipts_expire_and_are_session_local(self):
        pair = self.pair()
        cmd = dict(packet_id=self.preview(pair)["packet_id"], confirmed=True)
        second = Collector(self.open())
        self.ws.desk.clock = lambda: float("inf")
        for client in (second, self.c):
            with self.assertRaises(REJECTED):
                client.invoke("preview", {"sources": pair})
            with self.assertRaises(REJECTED):
                client.invoke("mark", cmd)
        self.unsaved()

    def test_changed_second_file_blocks_whole_save(self):
        pair = self.pair()
        cmd = dict(packet_id=self.preview(pair)["packet_id"], confirmed=True)
        self.extra.write_text(self.extra.read_text().replace("十点", "十一点"))
        with self.assertRaises(REJECTED):
            self.preview(pair)
        with self.assertRaises(REJECTED):
            self.c.invoke("mark", cmd)
        self.unsaved()

    def test_reindex_invalidates_receipt_for_unchanged_body(self):
        cmd = dict(packet_id=self.preview(self.pair())["packet_id"], confirmed=True)
        (self.notes / "新增.md").write_text("草坪养护通知。\n")
        self.sync()
        with self.assertRaises(REJECTED):
            self.c.invoke("mark", cmd)
        self.unsaved()

    def test_another_window_records_event_after_preview(self):
        pair = self.pair()
        cmd = dict(packet_id=self.preview(pair)["packet_id"], confirmed=True)
        ws = self.open()
        result = ws.invoke("search", dict(question="花廊每天九点开放", restrict_to=["garden"]))
        h = next(h for h in result["hits"] if h["start"] <= 6 <= h["end"])
        edits = dict(subject="花廊", field="开放时间", value="九点", role="note",
                     domain="园艺", valid_from="2023-01-01", recorded_at="2023-01-01",
                     status="pending")
        record = ws.invoke("record", dict(packet_id=result["packet_id"], confirmed=True,
                           source=dict(ref=h["ref"], start=6, end=6), edits=edits))
        self.assertTrue(record["saved"])
        with self.assertRaises(REJECTED):
            self.preview(pair)
        with self.assertRaises(REJECTED):
            self.c.invoke("mark", cmd)
        self.assertEqual(ws.invoke("marks", {})["active"], [])

    def test_expired_source_cannot_be_marked_for_current_query(self):
        (self.notes / "旧稿.md").write_text(
            "---\nvaks_id: old\nvalid_to: 2020-01-01\n---\n花廊每天八点开放。\n")
        self.sync()
        self.c = Collector(self.open())
        old = self.search("old", question="花廊现在每天几点开放？")
        with self.assertRaises(REJECTED):
            self.preview([self.select(old, 5, 5)])
        self.unsaved()

    def test_read_only_cannot_collect(self):
        self.c = Collector(self.open(read_only=True))
        packet = self.preview(self.pair())
        with self.assertRaises(REJECTED):
            self.c.invoke("mark", dict(packet_id=packet["packet_id"], confirmed=True))
        self.unsaved()


    def test_mixed_draft_not_eligible_for_priority(self):
        (self.notes/"草稿.md").write_text("---\nvaks_id: draft\nstatus: draft\n---\n花廊开放时间未定。\n")
        self.sync()
        self.c=Collector(self.open())
        mixed=self.pair()+[self.select(self.search("draft"),5,5)]
        with self.assertRaisesRegex(IntegrityError,"草稿"):
            self.preview(mixed)
        self.unsaved()

    def test_draft_kind_type_or_title_mixed_in_current_mark(self):
        for name,field in [('case-a','kind: draft'),('case-b','type: draft'),('case-c','')]:
            (self.notes/("草稿.md" if name=="case-c" else f"{name}.md")).write_text(f"---\nvaks_id: {name}\n{field}\n---\n开放时间待定。\n")
        self.sync()
        self.c=Collector(self.open())
        for name in ('case-a','case-b','case-c'):
            with self.subTest(doc=name):
                mixed=self.pair()+[self.select(self.search(name),5,5)]
                with self.assertRaisesRegex(IntegrityError,"草稿"):
                    self.preview(mixed)
        self.unsaved()

    def test_expired_duplicate_does_not_report_saved(self):
        from unittest.mock import patch
        packet=self.preview(self.pair())
        args=dict(packet_id=packet["packet_id"],confirmed=True)
        self.c.invoke("mark",args)
        old,=self.ws.invoke("marks",{})["active"]
        with patch("extensions.collect.app.now",return_value=old["created_at"]+90*86400):
            with self.assertRaisesRegex(IntegrityError,"本次未续期"):
                self.c.invoke("mark",args)
        self.assertEqual([old],self.ws.invoke("marks",{})["active"])


if __name__ == "__main__":
    unittest.main()
