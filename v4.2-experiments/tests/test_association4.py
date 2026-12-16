"""Temporary invented notes only. No answers or references from evaluation sets."""
import json
from pathlib import Path
import tempfile
import unittest

from vaks.association import discover
from vaks.indexing import index
from vaks.learning import sources
from vaks.workspace import Workspace, state


class Arrival(unittest.TestCase):
    def setup_notes(self, docs):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "notes"
        self.run = Path(tmp.name) / "run"
        self.folder.mkdir()
        for key, data in docs.items():
            header, text = data if isinstance(data, tuple) else ("", data)
            (self.folder / (key + ".md")).write_text(
                f"---\nvaks_id: {key}\n{header}\n---\n{text}\n")
        index(self.folder, self.run, frozen=False, semantic=False, space="garden")
        self.ws = Workspace.open(self.run, semantic="off")
        self.addCleanup(self.ws.close)

    def check(self, changed=None, cap=1600):
        result = discover(self.ws, "garden", changed or ["seed"], max_chars=cap)
        self.assertEqual(result, json.loads(json.dumps(result)))
        metrics = result["metrics"]
        self.assertEqual(metrics["model_calls"], 0)
        seen = set()
        chars = 0
        for item in result["proposals"]:
            self.assertTrue(item["question"].endswith("？"))
            self.assertNotIn(item["trigger"]["doc_id"], seen)
            seen.add(item["trigger"]["doc_id"])
            anchors = [item["trigger"], *item["related"]]
            self.assertEqual(len(anchors), len({a["doc_id"] for a in anchors}))
            self.assertIn(len(anchors), (2, 3))
            snap = self.ws.snapshot
            self.assertEqual(sources(snap, "garden", anchors), sorted(anchors, key=lambda a: a["doc_id"]))
            size = sum(len(snap.notes[a["doc_id"]].excerpt(a["start"],a["end"])) for a in anchors)
            self.assertLessEqual(size, cap)
            chars += size
        self.assertEqual(metrics["chars"], chars)
        self.assertEqual(metrics["proposals"], len(seen))
        return result

    def test_bridge_two_topics_and_same_batch(self):
        self.setup_notes({"seed":"水晶花圃夜间开放与夜蛾迁徙相遇。",
                          "open":"水晶花圃夜间开放限周五。",
                          "moth":"夜蛾迁徙期间仅限琥珀灯。",
                          "other":"山地自行车比赛改道至南桥。"})
        result = self.check(["seed","seed","open","missing"])
        p = result["proposals"][0]
        self.assertEqual({a["doc_id"] for a in p["related"]}, {"open","moth"})
        self.assertIn("possible_exception", p["signals"])
        self.assertGreater(result["metrics"]["postings_visited"], 0)
        self.assertEqual(result["metrics"]["score_rows"], result["metrics"]["bm25_queries"] * self.ws.engine.lexical.n)
        self.assertFalse((self.run / "personal.sqlite").exists())

    def test_directed_links_heading_block_and_hidden_lines(self):
        self.setup_notes({"seed":"更正见 [[rules#北区]] 和 [补录](fine.md#%5Ethird)",
                          "rules":"南区\n## 北区\n只限紫色会员。\n## 西区\n厨具不外借。",
                          "fine":"外出请带伞。\n游园凭证须交回。 ^third"})
        p = self.check()["proposals"][0]
        self.assertEqual({(a["doc_id"],a["start"],a["end"]) for a in p["related"]},
                         {("rules",6,7),("fine",6,6)})
        self.assertIn("possible_correction", p["signals"])
        self.assertIn("explicit_link", p["signals"])

    def test_exclusions_and_comments(self):
        docs = {"private":("domain: [work, spare]", "紫杉峡谷开放。"),
                "retired":("valid_to: 2021-01-01","紫杉峡谷往南通行。"),
                "pending":("kind: draft","紫杉峡谷售票站。"),
                "draft":("status: draft","紫杉峡谷封闭。"),
                "old":("status: retracted","紫杉峡谷集合。"),
                "fenced":"```md\n紫杉峡谷通行。\n```",
                "inline":"紫杉峡谷`通行`。",
                "comments":"%%\n紫杉峡谷开放。\n%%\n<!-- 紫杉峡谷补录 -->",
                "struck":"~~紫杉峡谷开放。~~",
                "hidden":"扶梯未开通。"}
        docs["seed"] = "紫杉峡谷公告。\n" + " ".join("[["+d+"]]" for d in docs if d != "hidden") + "\n%%[[hidden]]%%"
        self.setup_notes(docs)
        self.assertEqual(self.check()["proposals"], [])

    def test_same_source_and_identical_body(self):
        self.setup_notes({"seed":"丁香集市停车登记手续。[[map]] [[mirror]] [[copy]]",
                          "map":("source_id: [r7, r8]", "丁香集市停车位在后门。"),
                          "mirror":("source_id: r7","丁香集市停车位在南桥。"),
                          "copy":("source_id: []","丁香集市停车位在后门。")})
        p = self.check()["proposals"][0]
        self.assertEqual(len(p["related"]), 1)

    def test_unrelated_or_just_number(self):
        self.setup_notes({"seed":"2025-08-03 磁场逆转，5553。",
                          "a":"2025-08-03 古典戏剧，5553。",
                          "b":"2025-08-03 例外名单，5553。"})
        self.assertFalse(self.check()["proposals"])

    def test_english_chinese(self):
        self.setup_notes({"seed":"珊瑚屋保费生效与缴付费用。",
                          "a":"Premium effective dates for coral housing.",
                          "b":"Puppy meal and nursery hours."})
        self.assertIn("glossary_clue", self.check()["proposals"][0]["signals"])
        self.assertIn("glossary_clue", self.check(["a"])["proposals"][0]["signals"])

    def test_cap_and_stale(self):
        self.setup_notes({"seed":"指南[[lot]]", "lot":"屋顶小径集合。"})
        size = len("指南[[lot]]屋顶小径集合。")
        self.assertEqual(self.check(cap=size)["metrics"]["chars"], size)
        self.assertFalse(self.check(cap=size-1)["proposals"])
        (self.folder / "lot.md").write_text("改版")
        self.assertFalse(self.check()["proposals"])

    def test_withdrawn_line_not_recalled_and_valid_sibling_survives(self):
        self.setup_notes({"seed":"地锦小组集合地点和着装规定。", "rules":"地锦小组集合地点在码头。\n地锦小组着装为红色。",
                          "cancel":"地锦小组集合地点已撤回。"})
        with state(self.run, self.ws.snapshot, write=True) as (_, tl):
            for d, status, value, day in [("rules","confirmed","码头","2021-01-01"),
                                           ("cancel","retracted",None,"2021-02-01")]:
                n = self.ws.snapshot.notes[d]
                tl.add([dict(id=d, role="original", domain="garden", subject="地锦小组",
                             field="集合地点", value=value, valid_from=day, recorded_at=day,
                             status=status, valid_to=None, anchors=[n.anchor(5,5)],
                             supersedes=[] if d=="rules" else ["rules"])])
        p = self.check()["proposals"][0]
        self.assertEqual([(a["doc_id"],a["start"]) for a in p["related"]], [("rules",6)])

    def test_linked_distant_exception_and_draft_section(self):
        self.setup_notes({"seed":"夜间灯具领用见 [[supply]]。",
                          "zones":"# 草稿\n夜间灯具领用铜牌。\n# 启用\n蓝牌领取。",
                          "supply":"领用者在门口登记。\n" + "常规领取流程。\n"*160 +
                                   "仅限夜间巡视员另配红灯。"})
        p = self.check()["proposals"][0]
        self.assertIn("possible_exception", p["signals"])
        self.assertEqual([(a["doc_id"], a["start"]) for a in p["related"]], [("supply",166)])

    def test_duplicate_template_counter_and_list_properties(self):
        self.setup_notes({"seed":("source_id: []", "芒果雨林过夜营员去北侧登记。\n1234"),
                          "copy":("source:", "芒果雨林过夜营员去北侧登记。\n3333"),
                          "poster":("type: [notice, draft]", "芒果雨林过夜营员去南侧登记。")})
        self.assertEqual(self.check()["proposals"], [])

    def test_no_cross_language_number_only(self):
        self.setup_notes({"seed":"2024-06-10 仙鹤园区。", "date":"June 10, 2024. Annual recital."})
        self.assertFalse(self.check()["proposals"])

    def test_tail_edit_gets_a_chance_without_link(self):
        self.setup_notes({"seed":"海豹与水鸟。\n"*550 + "红杉驿站晚班车适用范围。",
                          "travel":"红杉驿站晚班车不得携带豚鼠。"})
        data = self.check()
        self.assertEqual(data["proposals"][0]["trigger"]["end"], 555)
        self.assertLessEqual(data["metrics"]["bm25_queries"], 3)

    def test_whole_notice_withdrawn_on_other_line(self):
        self.setup_notes({"A": "此通知已撤回。\n白杉节入场门票。",
                          "seed": "[[A]]", "other": "白杉节入场需预约。"})
        for d in ("seed", "other", "A"):
            with self.subTest(d=d):
                self.assertFalse(self.check([d])["proposals"])

    def test_distinct_standalone_amounts_preserved(self):
        self.setup_notes({"A":"白杉节入场费\n120", "B":"白杉节入场费\n220",
                          "seed":"白杉节入场费另见 [[A]] 与 [[B]]。"})
        p = self.check()["proposals"][0]
        self.assertEqual({(r["doc_id"], r["end"]) for r in p["related"]}, {("A", 6), ("B", 6)})

    def test_reprint_attribution_alone_adds_no_support(self):
        self.setup_notes({"A":"# 甲\n白杉节入场费为120元。",
                          "B":"# 乙\n白杉节入场费为120元。\n转载自甲",
                          "seed":"白杉节入场费另见 [[A]] 与 [[B]]。"})
        self.assertEqual(len(self.check()["proposals"][0]["related"]), 1)

    def test_link_line_remains_affordable_at_larger_limits(self):
        self.setup_notes({"seed":"[[A]] [[B]]\n活动温馨提示：请务必签字留念。",
                          "A":"入场需预约。", "B":"义工是例外。"})
        for size in range(25, 41):
            with self.subTest(cap=size):
                rows = self.check(cap=size)["proposals"]
                self.assertEqual([len(p["related"]) for p in rows], [2])

    def test_document_withdrawn_scope_and_hidden_examples(self):
        from vaks.association import document_withdrawn
        self.setup_notes({
            "cn":"# 公告\n舊內容\n本通知已撤回。 %%原因%%",
            "en":"This notice has been withdrawn.",
            "part":"此通知的预约时间已撤回。\n南门继续开放。",
            "quote":"> 本通知已撤回。\n本期新通知照常生效。",
            "negative":"此通知未撤回。",
            "comment":"<!-- 此通知已撤回。 -->\n~~此通知已撤回。~~",
            "fence":"```\n此通知已撤回。\n```",
        })
        self.assertEqual({k for k, n in self.ws.snapshot.notes.items() if document_withdrawn(n)},
                         {"cn", "en"})

    def test_negation_is_a_conflict_clue_and_not_a_positive_quote(self):
        self.setup_notes({"A":"白杉节不允许携带纸灯。","seed":"白杉节允许携带纸灯。"})
        for d in ("A", "seed"):
            p = self.check([d])["proposals"][0]
            self.assertIn("possible_conflict", p["signals"])
            self.assertIn("矛盾", p["question"])
            self.assertNotIn("允许携带纸灯", p["question"])

    def test_heading_with_comment_still_blocks_draft_children(self):
        self.setup_notes({"A":"# 草稿 %%未核%%\n白杉节入场费用。\n## 栈道\n白杉节入场免预约。",
                          "seed":"白杉节入场需预约。[[A]]"})
        self.assertFalse(self.check()["proposals"])

    def test_unlinked_standalone_prices_do_not_vanish(self):
        self.setup_notes({"seed":"白杉节入场费。\n120", "B":"白杉节入场费。\n220"})
        self.assertEqual(len(self.check()["proposals"]), 1)

    def test_eligible_span_distinguishes_replacing_notice_from_withdrawn_notice(self):
        from vaks.association import document_withdrawn, eligible_span
        self.setup_notes({"old":"白杉节从左侧入场。\n本通知已撤回。",
                          "new":"本公告撤销旧版规定，改为从右侧入场。",
                          "other":"原通知已撤回，现行规定从右侧入场。",
                          "prior":"本通知已撤回上次安排。",
                          "wrong":"此公告已作废。\n继续凭蓝票入场。",
                          "mixed":"# 草稿 %%未核%%\n旧草稿内文。\n# 新规则\n白杉节从右侧入场。",
                          "dup":"本通知撤回 原通知。"})
        snap = self.ws.snapshot
        for d in ("new", "other", "prior", "dup"):
            with self.subTest(d=d):
                note = snap.notes[d]
                self.assertFalse(document_withdrawn(note))
                self.assertTrue(eligible_span(note,5,5))
        for d in ("old", "wrong"):
            self.assertFalse(eligible_span(snap.notes[d],5,5))
        mixed = snap.notes["mixed"]
        for a,b in [(4,5),(5,6),(6,6),(6,8),(8,9),(8,7)]:
            self.assertFalse(eligible_span(mixed,a,b))
        self.assertTrue(eligible_span(mixed,7,8))

    def test_reprint_inline_credit_does_not_hide_additional_price(self):
        self.setup_notes({"A":"白杉节入口朝南。",
                          "B":"白杉节入口朝南。（转载自甲）",
                          "D":"白杉节入口朝南。转载自甲，票价修订为230元。",
                          "seed":"白杉节入口朝向见 [[A]] [[B]] [[D]]。"})
        related = self.check()["proposals"][0]["related"]
        self.assertEqual(len(related), 2)
        self.assertIn("D", [a["doc_id"] for a in related])
