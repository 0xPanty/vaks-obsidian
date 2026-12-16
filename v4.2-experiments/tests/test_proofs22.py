"""Physical evidence checks on temporary, synthetic Markdown and audio only."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
import wave

from vaks.common import open_db
from vaks.evidence import EvidenceDesk, coverage
from vaks.media_proof import MAX_WAV_BYTES, media_binding
from vaks.vault import Catalog


TABLE = (r"| 项目 | 甲 | 乙 | 丙 | 丁 | 戊 | 己 | 庚 |" "\n"
         r"|---|---|---|---|---|---|---|---|" "\n"
         r"| [[花展\|联票]] | 1/2 | 12 | 1.2% | 1 | 2 |   | 0 |" "\n"
         r"| 花展加场 | 1/2 | 14 | 1.2% | 1 | 2 |")
TEXT = ("00:00:01–00:00:04 甲：集合地点在东厅。\n"
        "00:00:03–00:00:05 乙：集合改在西厅。\n"
        "丙：先不要集合。")


class ProofTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "vault"
        self.root.mkdir()
        self.db = open_db(":memory:")
        self.addCleanup(self.db.close)
        self.catalog = Catalog(self.db)

    def setup_note(self, body, role="original"):
        (self.root / "样本.md").write_text(
            f"---\nvaks_id: test\nkind: {role}\n---\n{body}\n", encoding="utf-8")
        return self.sync()

    def sync(self):
        self.catalog.sync(self.root, space="园艺")
        self.snap = self.catalog.load()
        self.note = self.snap.notes["test"]
        self.desk = EvidenceDesk(self.snap)
        return self.issue(5,len(self.note.lines))

    def issue(self, start, end, **extra):
        self.hit = self.note.hit(start,end,ref="S1",**extra)
        packet = self.desk.issue("园艺安排", {
            "snapshot":self.snap.fingerprint, "space":"园艺", "mode":"explain",
            "plan":{"domain":"园艺", "checklist":["安排"]}, "hits":[self.hit]})
        self.pid = packet["packet_id"]
        return self.hit

    def check(self, text, start=5, end=None, expected="review"):
        claim = dict(item=1,status="supported",text=text,
                     sources=[dict(ref="S1",start=start,end=end or start)])
        result = self.desk.check(self.pid,[claim])
        self.assertFalse(result["semantic_verified"])
        self.assertEqual(result["citation_status"],expected,result)
        return result["items"][0]

    def wav(self, char=b"\x00", name="花展.wav"):
        path = self.root / name
        with wave.open(str(path),"wb") as stream:
            stream.setparams((1,1,8000,0,"NONE","NONE"))
            stream.writeframes(char*80000)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_correct_cells_are_anchored_by_row_and_header(self):
        self.assertEqual(self.setup_note(TABLE)["text"],TABLE)
        result = self.check("联票乙项为12，庚项为0。",7,expected="positions_checked")
        self.assertEqual([(r["header_line"],r["line"],r["column"],r["cell"])
                          for r in result["table_cells"]],[(5,7,3,"12"),(5,7,8,"0")])
        self.check("花展甲项为1/2，丙项为1.2%。",7,expected="positions_checked")
        self.check("花展加场乙栏是14",7,8,expected="positions_checked")

    def test_wrong_column_blank_missing_or_wrong_format_are_distinct(self):
        self.setup_note(TABLE)
        for text,line,state in [("花展丁项为12",7,"mismatch"),("花展己项为0",7,"blank"),
                                ("花展加场庚项为0",8,"missing"),("花展甲项为1",7,"mismatch"),
                                ("花展丙栏为1.2",7,"mismatch"),("花展加场乙项为14",7,"row_not_cited")]:
            with self.subTest(text=text):
                result = self.check(text,line)
                self.assertEqual(result["table_cells"][0]["status"],state)

    def test_row_confusion_and_ambiguous_header(self):
        self.setup_note(TABLE)
        self.assertEqual(self.check("联票乙项是14",7,8)["table_cells"][0]["line"],7)
        self.assertEqual(self.check("乙项为12",7,8)["table_cells"][0]["status"],"ambiguous")
        self.setup_note("项目 | 甲 | 甲\n:--|:-:|--:\n晚班 | 0 | 1")
        self.assertEqual(self.check("晚班甲为1",7)["table_cells"][0]["status"],"ambiguous")

    def test_no_header_outside_receipt_and_no_guessing(self):
        self.setup_note(TABLE)
        self.issue(7,8)
        self.assertIn("表头","".join(self.check("花展丁项为12",7)["review"]))
        full = self.desk.read(self.pid,"S1",before=2,after=0)
        self.pid = full["packet_id"]
        self.check("花展丁项为1",7,expected="positions_checked")

    def test_wiki_alias_escaped_pipe_and_unframed_table(self):
        self.setup_note("项目 | [[规则\\|应缴]] | 减免\n:--|:-:|--:\n[[甲|花市]] | 1,200 | 0")
        self.check("花市应缴为1,200",7,expected="positions_checked")
        self.assertEqual(self.check("花市应缴为0",7)["table_cells"][0]["column"],2)

    def test_visibility_state_survives_narrowing(self):
        for left,right,reason in [("<!--","-->","注释"),("%%","%%","注释"),("~~","~~","删除线"),
                                  ("~~~","~~~","代码"),("~~~~sql","~~~~","代码"),
                                  (chr(96)*3+"txt",chr(96)*3,"代码")]:
            with self.subTest(left=left):
                self.setup_note(f"{left}\n报名 179\n{right}\n报名 180")
                self.issue(6,8)
                self.assertIn(reason,"".join(self.check("报名 179",6)["review"]))
                self.check("报名 180",8,expected="positions_checked")

    def test_inline_markers_remain_verbatim(self):
        for text in ("报名 ~~179~~ 改为180","报名 %%179%%","<!--报名 179-->"):
            self.assertEqual(self.setup_note(text)["text"],text)
            self.check("报名 179")

    def test_transcript_intersections_and_unbound(self):
        hit = self.setup_note(TEXT,"transcript")
        self.assertEqual(hit["audio"]["status"],"unbound")
        self.assertFalse(hit["audio"]["audio_verified"])
        times = hit["transcript_time"]
        self.assertEqual([r["speaker"] for r in times["intervals"]],["甲","乙","丙"])
        self.assertEqual(times["overlaps"],[dict(lines=[5,6],start_ms=3000,end_ms=4000)])
        self.assertEqual(times["missing_lines"],[7])
        self.assertIn("未绑定","".join(self.check("集合",5,7)["review"]))

    def test_invalid_point_and_adjacent_intervals(self):
        hit = self.setup_note("[00:03.450 --> 00:05,600] Speaker A: abc\n"
                              "00:05.600-00:06.000 乙：abc\n"
                              "00:06.999-00:06.000 丙：abc\n00:10 丁：abc","transcript")
        times = hit["transcript_time"]
        self.assertEqual(times["overlaps"],[])
        self.assertEqual(times["intervals"][0]["start_ms"],3450)
        self.assertEqual(times["invalid_lines"],[7])
        self.assertEqual(times["missing_lines"],[8])

    def test_same_name_replacement_on_old_packet_and_after_reindex(self):
        initial = self.wav()
        hit = self.setup_note(TEXT+"\n![[花展.wav]]","transcript")
        self.assertEqual(hit["audio"]["status"],"unchanged")
        self.assertEqual(hit["audio"]["baseline_sha256"],initial)
        current = self.wav(b"\x80")
        for attempt in range(3):
            if attempt:
                self.sync()
            result = self.check("集合",5,7)
            self.assertIn("替换","".join(result["review"]))
            audio = result["sources"][0]["audio"]
            self.assertEqual(audio["status"],"changed")
            self.assertEqual(audio["current_sha256"],current)
            self.assertEqual(audio["baseline_sha256"],initial)
            self.assertFalse(audio["audio_verified"])
        (self.root/"花展.wav").unlink()
        self.assertEqual(self.check("集合",5)["sources"][0]["audio"]["status"],"missing")
        self.sync()
        self.wav()
        self.assertEqual(self.sync()["audio"]["status"],"unchanged")

    def test_exact_local_path_no_traversal_links_or_special_files(self):
        self.wav(name="../外部.wav")
        (self.root/"代替.wav").symlink_to(self.root.parent/"外部.wav")
        (self.root/"目录").symlink_to(self.root.parent,target_is_directory=True)
        os.link(self.root.parent/"外部.wav", self.root/"硬链接.wav")
        os.mkfifo(self.root/"管道.wav")
        for path in ("../外部.wav",str(self.root.parent/"外部.wav"),"代替.wav","目录/外部.wav",
                     "硬链接.wav","管道.wav","https://example.test/data.wav","%2e%2e/x.wav","C:\\a.wav"):
            with self.subTest(path=path):
                result = media_binding(self.root,"test.md",[f"![[{path}]]"],None)
                self.assertEqual(result["status"],"unsafe")
                self.assertIsNone(result.get("sha256"))
        large = self.root/"大.wav"
        with large.open("wb") as stream:
            stream.truncate(MAX_WAV_BYTES+1)
        self.assertEqual(media_binding(self.root,"test.md",["![](大.wav)"],None)["status"],"too_large")

    def test_ambiguous_or_invalid_sources(self):
        self.wav()
        hit = self.setup_note(TEXT+"\n![[花展.wav]] ![](另一个.wav)","transcript")
        self.assertEqual(hit["audio"]["status"],"ambiguous")
        (self.root/"花展.wav").write_bytes(b"Not audio")
        hit = self.setup_note(TEXT+"\n![](花展.wav)","transcript")
        self.assertEqual(hit["audio"]["status"],"invalid_wav")

    def test_invisible_anchor_retrievable_but_no_expand(self):
        self.setup_note("集合\n例外")
        anchor = self.note.anchor(6,6)
        r = coverage(self.snap,[anchor],[])[0]
        self.assertTrue(r["can_retrieve"])
        self.assertFalse(r["can_expand"])
        r = coverage(self.snap,[anchor],[self.note.hit(5,5)])[0]
        self.assertTrue(r["can_expand"])

    def test_pending_and_review_barrier_not_bypassed(self):
        self.setup_note("集合东厅。着装绿色。")
        self.issue(5,5,review_status="pending",review_barriers=[[5,5]])
        result = self.check("东厅",expected="incomplete")
        self.assertIn("待核","".join(result["errors"]))
        self.assertIn("存疑","".join(result["review"]))

    def test_time_range_in_regular_notice_is_not_a_transcript(self):
        hit = self.setup_note("入场时间 09:00–17:00。")
        self.assertNotIn("transcript_time",hit)
        self.check("入场时间 09:00–17:00。",expected="positions_checked")

    def test_narrow_transcript_reports_overlap_without_adding_new_lines(self):
        self.setup_note(TEXT,"transcript")
        result = self.check("东厅",5)
        times = result["sources"][0]["transcript_time"]
        self.assertEqual([r["line"] for r in times["intervals"]],[5])
        self.assertEqual(times["context_overlaps"][0]["lines"],[5,6])
        self.assertIn("重叠","".join(result["review"]))

    def test_do_not_bind_hidden_embed(self):
        self.wav()
        for text in ("~~![[花展.wav]]~~","%% ![[花展.wav]] %%","~~~\n![[花展.wav]]\n~~~"):
            self.assertEqual(self.setup_note(TEXT+"\n"+text,"transcript")["audio"]["status"],"unbound")

    def test_visible_headers_and_multiple_documents(self):
        self.setup_note(TABLE)
        self.check("花展「丁」栏为12",7)
        self.check("花展的丁栏金额为12",7)
        self.check("花展的乙栏金额为12",7,expected="positions_checked")
        self.check("花展辛项为12",7)
        (self.root / "第二份.md").write_text(
            "---\nvaks_id: other\n---\n项目|乙\n---|---\n夜场|23", encoding="utf-8")
        self.sync()
        other = self.snap.notes["other"]
        pid = self.desk.issue("园艺安排", {
            "snapshot":self.snap.fingerprint, "space":"园艺", "mode":"explain",
            "plan":{"domain":"园艺", "checklist":["安排"]},
            "hits":[self.hit,other.hit(4,6,ref="S2")]})["packet_id"]
        for text,expected in [("联票乙项12，夜场乙项23","positions_checked"),("联票乙项23，夜场乙项12","review")]:
            report = self.desk.check(pid,[dict(item=1,status="supported",text=text,
                                sources=[dict(ref="S1",start=7,end=7),dict(ref="S2",start=6,end=6)])])
            self.assertEqual(report["citation_status"],expected)

    def test_withdrawal_source_cannot_silently_support_old_value(self):
        for verb in ("撤回","撤銷","取消","废止","withdrawn"):
            self.setup_note(f"园艺社 {verb} 木轮柜的取件柜安排。")
            self.assertIn("撤回","".join(self.check("园艺社的取件柜是木轮柜。")["review"]))

    def test_wav_header_duration_and_boundary(self):
        self.wav()
        hit = self.setup_note("00:00:08–00:00:10 甲：集合。\n00:00:10–00:00:11 乙：离开。\n"
                              "00:00:12 丙：出发。\n![[花展.wav]]","transcript")
        self.assertEqual(hit["audio"]["duration_ms"],10000)
        self.assertEqual(hit["transcript_time"]["out_of_bounds"],[6,7])
        self.assertNotIn("超出","".join(self.check("集合",5)["review"]))
        self.assertIn("超出","".join(self.check("离开",6)["review"]))

    def test_audio_duration_refreshed_during_check(self):
        self.wav()
        self.setup_note("00:00:04–00:00:06 甲：集合。\n![[花展.wav]]","transcript")
        with wave.open(str(self.root/"花展.wav"),"wb") as stream:
            stream.setparams((1,1,8000,0,"NONE","NONE"))
            stream.writeframes(b"\x80"*32000)
        result = self.check("集合")
        self.assertEqual(result["sources"][0]["audio"]["duration_ms"],4000)
        self.assertIn("超出","".join(result["review"]))
        self.assertIn("替换","".join(result["review"]))

    def test_quantity_on_either_side_of_header(self):
        self.setup_note("场次 | 红花 | 绿叶\n---|---|---\n春季 | 23 | 8")
        for template in ("春季的绿叶有{}件。", "春季场次共{}件绿叶。", "春季档口共{} 件 绿叶。",
                         "春季绿叶共计{}件。", "春季有{}個綠葉。", "春季有{} 件的「绿叶」。"):
            for value, status in [(8,"positions_checked"), (23,"review")]:
                with self.subTest(template=template,value=value):
                    # A quoted header also requires citing the original header line.
                    result = self.check(template.format(value),5 if "「" in template else 7,7,expected=status)
                    self.assertEqual([p["column"] for p in result["table_cells"]],[3])

    def test_parallel_classifiers_cannot_exchange_numbers(self):
        self.setup_note("场次 | 红花 | 绿叶\n---|---|---\n春季 | 23 | 8\n秋季 | 8 | 23")
        for claim, status in [
                ("春季有8束绿叶，另有23盆红花。","positions_checked"),
                ("春季有23件绿叶，另有8件红花。","review"),
                ("春季有8件绿叶，另有23件红花。","positions_checked"),
                ("春季有8件绿叶，秋季红花有8件。","positions_checked"),
                ("春季有8件绿叶，秋季红花有23件。","review")]:
            with self.subTest(claim=claim):
                result = self.check(claim,7,8,expected=status)
                self.assertEqual([r["header"] for r in result["table_cells"]],["绿叶","红花"])

    def test_reverse_quantity_does_not_consume_adjacent_assertion(self):
        self.setup_note("场次 | 红花 | 红花苗 | 绿叶\n---|---|---|---\n春季 | 23 | 9 | 8")
        for claim in ("春季有9盆红花苗，红花有23盆，绿叶有8株。","春季红花23盆，绿叶8株，红花苗9盆。"):
            result = self.check(claim,7,expected="positions_checked")
            self.assertEqual({r["column"] for r in result["table_cells"]},{2,3,4})

    def test_scope_warning_bound_to_receipt_through_multiple_pages(self):
        self.setup_note("春季集合东厅。\n实际登记西厅。\n秋季集合南厅。")
        warning = "日期有歧义，请注明登记截止日。"
        result = dict(snapshot=self.snap.fingerprint,space="园艺",mode="explain",
                      plan={"domain":"园艺","checklist":["地点"]},
                      scope_warning=warning,hits=[self.note.hit(5,5,ref="S1")])
        self.pid = self.desk.issue("集合地点？",result)["packet_id"]
        result["scope_warning"] = ""
        for n, direction in [(5,None),(6,"next"),(7,"next"),(6,"previous"),(6,"around")]:
            if direction:
                expanded = self.desk.read(self.pid,"S1",direction=direction,after=1,before=1)
                self.assertIn(warning,expanded["message"])
                self.assertIn(warning,expanded["warnings"])
                self.assertEqual(expanded["scope_warning"],warning)
                self.pid = expanded["packet_id"]
            checked = self.check(self.note.excerpt(n,n),n)
            self.assertIn(warning,checked["review"])
        self.issue(5,5)
        self.check("集合东厅",5,expected="positions_checked")
