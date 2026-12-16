"""Fictional notices and progress logs. No real vault or evaluation data."""
import copy
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from vaks import intake
from vaks.common import IntegrityError, open_db
from vaks.timeline import Timeline
from vaks.vault import Catalog


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "园艺组.md"
        self.db = open_db(":memory:")
        self.addCleanup(self.db.close)
        self.catalog = Catalog(self.db)
        self.edits = dict(domain="园艺", subject="蓝棚", field="截止日期", value="2024-04-18",
                          role="original", valid_from="2024-04-05", recorded_at="2024-04-08")

    def load(self, body, meta=""):
        self.path.write_bytes(("---\nvaks_id: memo\n" + meta + "---\n" + body).encode())
        self.catalog.sync(self.root, space="fictional")
        self.snapshot = self.catalog.load()
        self.timeline = Timeline(self.db, self.snapshot)
        return intake.suggest(self.snapshot, "memo")

    def review(self, item, **changes):
        return intake.review(self.snapshot, item, confirmed=True, edits={**self.edits, **changes})

    def test_dates_exact_anchors_and_separate_write(self):
        line = "  - 蓝棚报名截止 2024年4月18日  "
        rows = self.load("# 通知\r\n" + line + "\r\n" + line + "\r\n")
        before = self.db.total_changes
        self.assertEqual(len(rows), 2)
        first, other = rows
        self.assertEqual((first["start"], first["end"], first["text"]), (5, 5, line))
        self.assertEqual(first["source_hint"], "notice")
        self.assertEqual(first["field"], "截止日期")
        self.assertEqual(first["dates"], [{"raw": "2024年4月18日", "iso": "2024-04-18"}])
        self.assertEqual(first["value"], "2024年4月18日")
        self.assertNotEqual(first["candidate_id"], other["candidate_id"])
        saved = copy.deepcopy(first)
        event = self.review(first, status="confirmed")
        self.assertEqual(first, saved)
        self.assertEqual(event["valid_from"], "2024-04-05")
        self.assertEqual(event["recorded_at"], "2024-04-08")
        self.assertEqual(event["supersedes"], [])
        self.assertEqual(event["anchors"][0]["start"], 5)
        self.assertEqual(self.db.total_changes, before)
        self.assertEqual(self.timeline.export(), [])
        self.assertEqual(self.timeline.add([event])["added"], 1)
        self.assertEqual(self.timeline.add([self.review(first, status="confirmed")])["duplicates"], 1)
        answer = self.timeline.ask("园艺", "蓝棚", "截止日期")
        self.assertEqual((answer["status"], answer["value"]), ("confirmed", "2024-04-18"))
        self.assertEqual(answer["hits"][0]["text"], line)

    def test_english_dates_invalid_partial_future_and_multiple(self):
        rows = self.load("Notice effective 29 Feb 2024\nDue December 7, 2024\n"
                         "Deadline 2023-02-29\nDeadline 31 November 2025\n"
                         "截止 12/04/2023\n明天截止\n2099.1.3 生效\n"
                         "2024/4/15 公告，2024-05-03 截止\n2024年13月30日 生效")
        self.assertEqual(len(rows), 9)
        self.assertEqual(rows[0]["dates"][0]["iso"], "2024-02-29")
        self.assertEqual(rows[1]["dates"][0]["iso"], "2024-12-07")
        codes = ["invalid_date", "invalid_date", "partial_date", "partial_date",
                 "future_date", "multiple_dates", "invalid_date"]
        for item, flag in zip(rows[2:], codes):
            with self.subTest(raw=item["text"]):
                self.assertIn(flag, item["flags"])
                self.assertTrue(item["pending_only"])
                if flag in ("invalid_date", "partial_date"):
                    self.assertIsNone(item["dates"][0]["iso"])
                with self.assertRaises(IntegrityError):
                    self.review(item, status="confirmed")
        self.assertEqual(len(rows[-2]["dates"]), 2)
        self.assertEqual(rows[-2]["value"], rows[-2]["text"])

    def test_no_automatic_confirmation(self):
        rows = self.load("通知已撤回\n旧版通告已提交\n甲尚未完成\n乙计划提交\n"
                         "The update was withdrawn.\nSuperseded notice\n"
                         "North has not submitted.\nSouth didn't submit.\n"
                         "I completed the delivery.\n我已提交\nASR: completed\n"
                         "甲、乙均完成\nA and B submitted\n已支付 HKD 20 和 HKD 30\n"
                         "截止日期 2024-02-31\n2099-05-07 生效")
        self.assertEqual(len(rows), 16)
        for item in rows:
            with self.subTest(raw=item["text"]):
                self.snapshot.verify(item)
                self.assertEqual(item["status"], "pending")
                self.assertIsNone(item["subject"])
                self.assertTrue(item["subject_needs_review"])
                self.assertTrue(item["pending_only"])
                self.assertTrue(item["ambiguities"])
                for key in ("valid_from", "valid_to", "recorded_at"):
                    self.assertIsNone(item[key])
                for flag in (None, "true", 1, False):
                    with self.assertRaises(IntegrityError):
                        intake.review(self.snapshot, item, edits=self.edits, confirmed=flag)
                for role in ("original", "decision", "user", "transcript", "note"):
                    with self.assertRaises(IntegrityError):
                        self.review(item, role=role, status="confirmed")
                row = self.review(item, role="note", field="线索", value=item["text"])
                self.assertEqual(row["status"], "pending")
                self.timeline.add([row])
        self.assertEqual(sum(r["status"] == "confirmed" for r in self.timeline.export()), 0)
        self.assertEqual(self.timeline.ask("园艺", "蓝棚", "线索")["status"], "pending")

    def test_context_and_untrusted_metadata(self):
        item = self.load("已提交", "kind: transcript\nstatus: confirmed\nsource: official\n")[0]
        self.assertEqual((item["status"], item["source_hint"]), ("pending", "transcript"))
        with self.assertRaises(IntegrityError):
            self.review(item, status="confirmed")
        rows = self.load("# 转录\n## 蔬菜\n已完成\n# 本人自述\n已完成\n# 旧版\n已完成\n# 节目\n已完成")
        items = [r for r in rows if r["text"] == "已完成"]
        self.assertEqual([r["source_hint"] for r in items], ["transcript", "user", "note", "note"])
        self.assertIn("old_version", items[2]["flags"])
        self.assertNotIn("old_version", items[3]["flags"])
        for item, role in zip(items[:2], ("transcript", "user")):
            result = self.review(item, role=role, field="进度", value=item["text"])
            self.assertEqual((result["role"], result["status"]), (role, "pending"))
        with self.assertRaises(IntegrityError):
            self.review(items[3], role="user", status="confirmed")

    def test_source_labels_scope_and_assistant_cannot_hide_risk(self):
        rows = self.load("# 春季\n来源：ASR_片段\n已完成\n## 进展\n已交\n"
                         "# 夏季\nSource: user_report\n已交\n# 秋季\n已交")
        work = [r for r in rows if r["text"] in ("已交", "已完成")]
        self.assertEqual([r["source_hint"] for r in work], ["transcript", "transcript", "user", "note"])
        for item in work[:3]:
            self.assertTrue(any(c["where"] == "来源标签" for c in item["source_clues"]))
            custom = intake.register(self.snapshot, "memo", start=item["start"], end=item["end"],
                                     text=item["text"], field="收据", value=item["text"])
            self.assertTrue(custom["pending_only"])
            with self.assertRaises(IntegrityError):
                self.review(custom, status="confirmed")
        for meta in ("source: user\n", "kind: ASR_record\n", "type: user-reported\n"):
            item = self.load("已完成", meta)[0]
            self.assertTrue(item["pending_only"])

    def test_amount_signs_and_mixed_dates(self):
        rows = self.load("Refund -HK$20.00\nFee HKD 15,000, including tax\n"
                         "材料费 ￥300元\n原款 1,200.50港元\n截止 2024.2/18\n截止 01-12-2025\n"
                         "我上周提交\n甲和乙完成")
        self.assertEqual([r["value"] for r in rows[:4]], ["-HK$20.00", "HKD 15,000", "￥300元", "1,200.50港元"])
        self.assertIn("invalid_date", rows[4]["flags"])
        self.assertIn("partial_date", rows[5]["flags"])
        self.assertIn("self_report", rows[6]["flags"])
        self.assertIn("multiple", rows[7]["flags"])

    def test_time_and_future_heading(self):
        due = "Deadline: 2024-03-10 17:30 HKT"
        rows = self.load("# Notice\n" + due + "\nAmount due: HKD 199\n# 2099-03-09\n任务已完成")
        self.assertEqual(rows[0]["value"], due)
        self.assertIn("time", rows[0]["flags"])
        self.assertEqual(rows[1]["value"], "HKD 199")
        self.assertEqual(rows[-1]["dates"], [])
        self.assertIn("future_date", rows[-1]["flags"])
        self.assertIn({"where": "小标题", "cue": "2099-03-09"}, rows[-1]["source_clues"])
        with self.assertRaises(IntegrityError):
            self.review(rows[-1], status="confirmed")

    def test_same_day_different_people_and_money(self):
        a, b, c, d = self.load("2024-03-04 甲提交\n2024-03-04 乙提交\n"
                               "费用 HK$ 1,234.56\n费用 240.80元")
        self.assertEqual(a["dates"], b["dates"])
        self.assertNotEqual(a["candidate_id"], b["candidate_id"])
        self.assertEqual([r["value"] for r in (c, d)], ["HK$ 1,234.56", "240.80元"])
        self.assertIn("amount", c["flags"])
        for who, item in (("甲", a), ("乙", b)):
            event = self.review(item, subject=who, role="note", field="进度", value="提交")
            self.timeline.add([event])
            self.assertEqual(self.timeline.ask("园艺", who, "进度")["hits"][0]["text"], item["text"])

    def test_assistant_selection_requires_exact_text_and_value(self):
        quote = "东园\n晴天开门"
        self.assertEqual(self.load(quote), [])
        selection = dict(start=4, end=5, text=quote, field="开放条件", value="晴天")
        item = intake.register(self.snapshot, "memo", **selection)
        self.assertEqual(item["origin"], "assistant")
        self.assertEqual(item, intake.validate(self.snapshot, json.loads(json.dumps(item))))
        event = self.review(item, subject="东园", field="开放条件", value="晴天")
        self.assertEqual(event["status"], "pending")
        self.assertEqual(self.timeline.export(), [])
        self.timeline.add([event])
        self.assertEqual(self.timeline.ask("园艺", "东园", "开放条件")["hits"][0]["text"], quote)
        for change in ({"start": 0}, {"end": True}, {"end": 6}, {"start": 5}, {"text": "东园"},
                       {"field": ""}, {"value": "下雨"}, {"value": " "}, {"value": "晴天\n"}):
            with self.subTest(change=change), self.assertRaises(IntegrityError):
                intake.register(self.snapshot, "memo", **{**selection, **change})

    def test_edits_are_explicit_and_checked(self):
        item = self.load("蓝棚截止 2024-04-18")[0]
        self.assertEqual(self.review(item)["status"], "pending")
        self.assertEqual(self.review(item), self.review(item, status="pending", valid_to=None))
        event = self.review(item, recorded_at="2024-04-08T11:15:00+08:00")
        self.assertEqual(event["recorded_at"], "2024-04-08T11:15:00+08:00")
        for key in item["required_edits"]:
            with self.subTest(key=key), self.assertRaises(IntegrityError):
                intake.review(self.snapshot, item, edits={k: v for k, v in self.edits.items() if k != key},
                              confirmed=True)
        for change in ({"status": "retracted"}, {"supersedes": ["x"]}, {"aliases": ["a"]},
                       {"anchors": []}, {"subject": " "}, {"value": set()}, {"recorded_at": "2099-01-01"},
                       {"recorded_at": "2024-03-77"}, {"valid_to": "2024-04-03"},
                       {"valid_from": "2023-02-29"}, {"status": "confirmed", "valid_from": "2099-01-01"}):
            with self.subTest(change=change), self.assertRaises(IntegrityError):
                self.review(item, **change)
        self.assertEqual(self.timeline.export(), [])

    def test_stale_or_altered_candidates_rejected(self):
        item = self.load("我已完成\n我已完成")[0]
        for change in ({"start": 5, "end": 5}, {"source_sha256": "x"}, {"flags": []},
                       {"pending_only": False}, {"subject": "乙"}, {"space": "other"},
                       {"status": "confirmed"}, {"text": "已完成"}, {"doc_id": []}):
            with self.subTest(change=change), self.assertRaises(IntegrityError):
                self.review({**item, **change})
        with self.assertRaises(IntegrityError):
            intake.validate(replace(self.snapshot, space="other"), item)
        self.path.write_text(self.path.read_text() + "\n新行")
        with self.assertRaises(IntegrityError):
            intake.suggest(self.snapshot, "memo")
        with self.assertRaises(IntegrityError):
            self.review(item)
        self.catalog.sync(self.root, space="fictional")
        with self.assertRaises(IntegrityError):
            intake.validate(self.catalog.load(), item)
        with self.assertRaises(IntegrityError):
            intake.suggest(self.snapshot, "missing")

    def test_source_domain_restricts_review_without_supplying_it(self):
        item = self.load("蓝棚截止 2024-04-18", "domain: 园艺\n")[0]
        self.assertEqual(self.review(item)["domain"], "园艺")
        for status in ("pending", "confirmed"):
            with self.assertRaisesRegex(IntegrityError, "领域"):
                self.review(item, domain="交通", status=status)
        custom = intake.register(self.snapshot, "memo", start=item["start"], end=item["end"],
                                 text=item["text"], field="报名地点", value="蓝棚")
        with self.assertRaisesRegex(IntegrityError, "领域"):
            self.review(custom, domain="交通")
        item = self.load("蓝棚截止 2024-04-18", "domain: [园艺, 文化]\n")[0]
        self.assertEqual(self.review(item, domain="文化")["domain"], "文化")
        with self.assertRaisesRegex(IntegrityError, "领域"):
            self.review(item, domain="文")
        with self.assertRaisesRegex(IntegrityError, "domain"):
            intake.review(self.snapshot, item, confirmed=True,
                          edits={k: v for k, v in self.edits.items() if k != "domain"})
        item = self.load("蓝棚截止 2024-04-18")[0]
        self.assertEqual(self.review(item, domain="交通")["domain"], "交通")
        self.assertEqual(self.timeline.export(), [])

    def custom(self, row, value=None):
        return intake.register(self.snapshot, "memo", start=row["start"], end=row["end"],
                               text=row["text"], field=row["field"], value=value or row["value"])

    def assert_pending_only(self, row):
        self.assertEqual(row["status"], "pending")
        self.assertTrue(row["pending_only"])
        edits = dict(field=row["field"], value=row["value"])
        self.assertEqual(self.review(row, **edits)["status"], "pending")
        for role in ("decision", "original"):
            with self.assertRaises(IntegrityError):
                self.review(row, **edits, role=role, status="confirmed")

    def test_magnitudes_kept_verbatim_on_both_paths(self):
        for literal in ("HK$12萬", "HK$12万元", "HK$12萬元", "HK$12万", "港幣1.5萬港元",
                        "HKD 2.5 million", "HKD 13,200.50", "HK$1萬2千", "HK$1.20億",
                        "12萬港元", "港幣 5 萬元", "USD 1.5 billion", "USD 700k"):
            with self.subTest(literal=literal):
                row, = self.load("设备预算 " + literal)
                for item in (row, self.custom(row)):
                    self.assertEqual(item["amounts"], [literal])
                    self.assertEqual(item["value"], literal)
                    edits = dict(field="金额", value=literal)
                    self.assertEqual(self.review(item, **edits)["status"], "pending")
                    self.assertEqual(self.review(item, **edits, status="confirmed")["value"], literal)
        row, = self.load("预算 HK$12萬")
        self.assert_pending_only(self.custom(row, "HK$12"))
        for value in ("HK$12", "HK$120000", "HK$12萬億"):
            with self.assertRaises(IntegrityError):
                self.review(row, field="金额", value=value, status="confirmed")
        self.assertEqual(self.timeline.export(), [])

    def test_ranges_unknown_units_and_rates_are_not_flat_fees(self):
        for literal in ("HK$80 至 120", "HK$80 至 HK$120", "80–120港元", "HKD 300 to 400",
                        "USD 25 per participant per month", "HKD 3 million per year", "每人 HK$80",
                        "USD 1.2 crore", "约 100港元", "HKD 20/月", "HK$2,000 以上"):
            with self.subTest(literal=literal):
                row, = self.load(literal)
                self.assertEqual(row["value"], literal)
                self.assertEqual(row["amounts"], [literal])
                self.assert_pending_only(row)
                self.assert_pending_only(self.custom(row))

    def test_deadlines_keep_clock_and_zone_including_edits(self):
        for clock in ("下午三點", "noon HKT", "11:59 pm HKT", "正午", "23時59分", "(中午十二時)",
                      "午夜", "香港時間 14:00", "midnight GMT+08:00"):
            with self.subTest(clock=clock):
                text = "报名截止 2024-06-10 " + clock
                row, = self.load(text)
                for item in (row, self.custom(row)):
                    self.assertEqual(item["value"], text)
                    event = self.review(item, value=text, status="confirmed")
                    self.assertEqual(event["value"], text)
                    with self.assertRaises(IntegrityError):
                        self.review(item, value="2024-06-10", status="confirmed")
                self.assert_pending_only(self.custom(row, "2024-06-10"))
        row, = self.load("Deadline: 10 June 2024 noon HKT")
        with self.assertRaises(IntegrityError):
            self.review(row, value="10 June 2024 noon", status="confirmed")
        self.assert_pending_only(self.load("Deadline: 10 June 2024 25:70 HKT")[0])

    def test_obsidian_hidden_and_deleted_text(self):
        old, new = "报名截止 2024-06-10", "报名截止 2024-06-21"
        for marker in ("%%", "~~"):
            for lines in ([marker + old + marker], [marker, old, marker], [marker + "注", old, "尾" + marker]):
                with self.subTest(lines=lines):
                    current, = self.load("\n".join([*lines, new]))
                    self.assertEqual(current["start"], 4 + len(lines))
                    self.assertEqual(self.review(current, value="2024-06-21", status="confirmed")["status"],
                                     "confirmed")
                    for i, line in enumerate(lines, 4):
                        with self.assertRaises(IntegrityError):
                            intake.register(self.snapshot, "memo", start=i, end=i, text=line, field="日期", value=line)
                    with self.assertRaises(IntegrityError):
                        intake.register(self.snapshot, "memo", start=4, end=current["end"],
                                        text="\n".join([*lines, new]), field="日期", value=new)
        partial, = self.load("~~" + old + "~~ 改为 " + new)
        self.assertIn("struck", partial["flags"])
        self.assert_pending_only(partial)
        self.assert_pending_only(self.custom(partial, "2024-06-21"))
        self.assertEqual(self.load("%%暂不发布\n" + old), [])
        self.assertEqual(self.load("%%隐藏%% 公开 %%隐藏%% " + new), [])

    def test_examples_revocations_and_cantonese_negation(self):
        for text in ("消息來源：AI摘要\n报名截止 2024-06-10", "（僅供示例）報名截止 2024-06-10",
                     "報名截止 2024-06-10\n以上一行作廢", "報名申請仲未通過", "報名申請冇通過",
                     "報名申請無法通過", "報名申請唔係已經通過", "報名截止日期並非 2024-05-18"):
            with self.subTest(text=text):
                rows = self.load(text)
                self.assertTrue(rows)
                for row in rows:
                    self.assert_pending_only(row)
                    self.assert_pending_only(self.custom(row))
        for meta in ("valid_to: 2024-01-01\n", "valid_from: 2025-01-01\n", "status: revoked\n"):
            row, = self.load("报名截止 2024-04-18", meta)
            self.assertEqual(self.review(row)["status"], "pending")
            with self.assertRaises(IntegrityError):
                self.review(row, status="confirmed")
        self.assertEqual(self.timeline.export(), [])

    def test_skip_frontmatter_comments_and_fences(self):
        rows = self.load("```python\n已完成\n```\n~~~\n已提交\n~~~\n<!--\n已确认\n-->\n- [ ] 交表",
                         "status: confirmed\n")
        self.assertEqual([r["text"] for r in rows], ["- [ ] 交表"])
        self.assertIn("tentative", rows[0]["flags"])
        for n in (3, 6, 9, 12):
            line = self.snapshot.notes["memo"].lines[n - 1]
            with self.assertRaises(IntegrityError):
                intake.register(self.snapshot, "memo", start=n, end=n, text=line, field="进度", value=line)


if __name__ == "__main__":
    unittest.main()
