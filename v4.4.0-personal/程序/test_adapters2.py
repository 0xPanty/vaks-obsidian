"""Synthetic offline previews, malformed exports and explicit local replay."""
import copy
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import 工作经历 as cli
from history_adapters import convert
from test_history_adapters import _codex, _orca, _page
from worklog import history


def _pages(n=2):
    request = _page()
    pages = []
    for i in range(n):
        pair = copy.deepcopy(request["payload"])
        req, rpc = pair["request"], pair["response"]
        req["id"] = rpc["id"] = i
        if i:
            req["params"]["cursor"] = "cursor-" + str(i)
        result = rpc["result"]
        if i + 1 < n:
            result["nextCursor"] = "cursor-" + str(i + 1)
        result["data"][0]["id"] = "turn" + str(i + 1)
        pages.append(pair)
    return dict(request, payload=dict(pages=pages))


def _snapshots():
    request = _orca()
    a = request["payload"]
    b = copy.deepcopy(a)
    b["result"]["entries"].extend([
        dict(kind="message", role="user", text="新的提问。"),
        dict(kind="tool", text="SECRET"),
        dict(kind="message", role="assistant", text="SECRET"),
        dict(kind="message", role="assistant", text="新的答复。"),
    ])
    return dict(request, payload=dict(snapshots=[a, b]))


class OfflinePreview(unittest.TestCase):
    def test_turn_seconds_in_both_codex_responses(self):
        read, page = _codex(), _page()
        for req, turn in [
            (read, read["payload"]["result"]["thread"]["turns"][0]),
            (page, page["payload"]["response"]["result"]["data"][0]),
        ]:
            original_ids = [e["id"] for e in convert(req)["events"]]
            midnight = 16 * 3600  # UTC+08:00
            turn.update(startedAt=midnight - 1, completedAt=midnight)
            result = convert(req)["events"]
            self.assertEqual([e["id"] for e in result], original_ids)
            self.assertEqual([e["day"] for e in result], ["1970-01-01", "1970-01-02"])
            turn.update(startedAt=None)
            self.assertNotIn("day", convert(req)["events"][0])
            turn.update(startedAt=0, completedAt=None)
            self.assertNotIn("day", convert(req)["events"][1])
            self.assertEqual(convert(req)["events"][0]["day"], "1970-01-01")
        self.assertEqual(convert(read), convert(page))

    def test_item_milliseconds_take_precedence(self):
        req = _codex()
        turn = req["payload"]["result"]["thread"]["turns"][0]
        turn.update(startedAt=0, completedAt=1)
        user, assistant = turn["items"]
        user.update(startedAtMs=86400000, completedAtMs=None)
        assistant.update(startedAtMs=1, completedAtMs=172800000)
        self.assertEqual([e["day"] for e in convert(req)["events"]],
                         ["1970-01-02", "1970-01-03"])
        assistant.update(completedAtMs=True)
        self.assertRaises(ValueError, convert, req)

    def test_reject_malformed_turn_dates(self):
        for key in ("startedAt", "completedAt"):
            for bad in (-1, True, 1.2, "1", 253402272000, 1700000000000):
                req = _page()
                req["payload"]["response"]["result"]["data"][0][key] = bad
                self.assertRaises(ValueError, convert, req)

    def test_codex_same_ids_across_pages_and_read(self):
        req = _pages(3)
        before = copy.deepcopy(req)
        whole = _codex()
        whole["payload"]["result"]["thread"]["turns"] = [
            p["response"]["result"]["data"][0] for p in req["payload"]["pages"]]
        result = convert(req)
        self.assertEqual(result, convert(whole))
        self.assertEqual(result, convert(req))
        self.assertEqual(len({e["id"] for e in result["events"]}), 6)
        self.assertEqual(req, before)
        self.assertNotIn("cursor-", json.dumps(result))

    def test_incomplete_looping_overlapping_or_mismatched_pages_rejected(self):
        changes = [
            lambda a, b, c: a["request"]["params"].update(cursor="bad"),
            lambda a, b, c: b["request"]["params"].update(cursor=None),
            lambda a, b, c: b["request"]["params"].update(threadId="other"),
            lambda a, b, c: b["request"]["params"].update(sortDirection="desc"),
            lambda a, b, c: b["response"]["result"].update(nextCursor="cursor-1"),
            lambda a, b, c: a["response"]["result"].update(nextCursor=None),
            lambda a, b, c: b["response"]["result"].update(data=[]),
            lambda a, b, c: b["response"]["result"].update(threadId="other"),
            lambda a, b, c: c["response"]["result"].update(nextCursor="more"),
            lambda a, b, c: c["response"]["result"]["data"][0].update(id="turn1"),
            lambda a, b, c: c["response"]["result"].pop("nextCursor"),
            lambda a, b, c: c["response"].update(id=False),
            lambda a, b, c: (c["request"].update(id=0), c["response"].update(id=0)),
        ]
        for i, change in enumerate(changes):
            with self.subTest(case=i):
                req = _pages(3)
                change(*req["payload"]["pages"])
                self.assertRaises(ValueError, convert, req)

    def test_budgets_and_unambiguous_export(self):
        for req in (_pages(251), dict(_page(), payload={"pages": []}),
                    dict(_orca(), payload={"snapshots": []}),
                    dict(_orca(), payload={"snapshots": [_orca()["payload"]] * 101}),
                    dict(_page(), payload=dict(_page()["payload"], pages=[])),
                    dict(_orca(), payload=dict(_orca()["payload"], snapshots=[]))):
            self.assertRaises(ValueError, convert, req)

    def test_orca_only_snapshot_endpoints_and_stable_positions(self):
        req = _snapshots()
        shots = req["payload"]["snapshots"]
        result = convert(req)
        self.assertEqual(result["skipped"], 2)
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertEqual([e["role"] for e in result["events"]], ["user", "assistant"] * 2)
        self.assertEqual(result["events"][:2], convert(_orca())["events"])
        last_only = convert(dict(req, payload=shots[-1]))["events"]
        self.assertEqual(last_only, result["events"][:1] + result["events"][2:])
        shots.append(copy.deepcopy(shots[-1]))
        self.assertEqual(result, convert(req))

    def test_orca_prefix_integrity(self):
        for change in [
            lambda s: s[0]["result"]["entries"][0].update(text="edited"),
            lambda s: s[0]["result"].update(orcaSessionId="other"),
            lambda s: s[0]["result"].update(kind="terminal", source="transcript"),
            lambda s: s[0]["result"].update(limited=True),
            lambda s: s[1]["result"]["entries"].pop(2),
            lambda s: s[1]["result"]["entries"].insert(2, dict(kind="clear")),
            lambda s: s[1]["result"]["entries"][3].update(orcaSessionId="other"),
            lambda s: s.reverse(),
        ]:
            req = _snapshots()
            change(req["payload"]["snapshots"])
            self.assertRaises(ValueError, convert, req)
        req = _snapshots()
        a, b = req["payload"]["snapshots"]
        a["result"]["entries"][0]["private"] = 0
        b["result"]["entries"][0]["private"] = False
        self.assertRaises(ValueError, convert, req)

    def test_private_hidden_and_role_conflicts_at_message_or_block(self):
        for change in [dict(visibility="private"), dict(metadata=dict(hidden=True)),
                       dict(channel="analysis"), dict(phase="commentary"),
                       dict(author=dict(role="system")), dict(is_private=True),
                       dict(role="system"), dict(role="tool"), dict(role="developer"),
                       dict(status="inProgress"), dict(recipient="tools.exec"),
                       dict(moderation=dict(moderated=True)), dict(visible=False)]:
            with self.subTest(change=change):
                codex, orca = _codex(), _orca()
                user, agent = codex["payload"]["result"]["thread"]["turns"][0]["items"]
                user["content"].append(dict(type="text", text="SECRET", **change))
                agent.update(text="SECRET", **change)
                for e in orca["payload"]["result"]["entries"]:
                    e.update(text="SECRET", **change)
                for req in (codex, orca):
                    # Orca requires an assistant at the end and rejects cleared chats.
                    if req is orca and "role" in change:
                        self.assertRaises(ValueError, convert, req)
                    else:
                        out = convert(req)
                        self.assertEqual(out["events"], [])
                        self.assertEqual(out["skipped"], 2)
                        self.assertNotIn("SECRET", json.dumps(out))

    def test_private_subagent_and_mixed_thread(self):
        for change in [dict(source={"subAgent": {}}), dict(private=True),
                       dict(nextCursor="more"), dict(truncated=True),
                       dict(metadata=dict(isPrivate=True)), dict(threadId="other")]:
            req = _codex()
            req["payload"]["result"]["thread"].update(change)
            self.assertRaises(ValueError, convert, req)
        for change in (dict(threadId="other"), dict(turnId="other"),
                       dict(metadata={"threadId": "other"}), dict(parentThreadId="parent")):
            req = _codex()
            turn = req["payload"]["result"]["thread"]["turns"][0]
            turn["items"][0]["content"][0].update(change)
            self.assertRaises(ValueError, convert, req)
        turn["items"][0]["content"] = [dict(type="text", text="SECRET")]
        turn["private"] = True
        self.assertEqual(convert(req)["events"], [])

    def test_implicit_context_and_control_characters(self):
        for text in ("<deve\u200bloper>SECRET", "x\r＃ AGENTS.md instructions", "\u200b",
                     "<tool_result>SECRET", "<analysis>SECRET"):
            req = _orca()
            req["payload"]["result"]["entries"][0]["text"] = text
            self.assertEqual([e["role"] for e in convert(req)["events"]], ["assistant"])
        req = _orca()
        req["payload"]["result"]["entries"][0]["text"] = "\x1b[2J"
        self.assertRaises(ValueError, convert, req)

    def test_manual_preview_only_no_vault_access(self):
        with patch.object(cli.notes, "root", side_effect=AssertionError("vault access")):
            for actor, save, ok in (("manual", False, True), ("manual", True, False),
                                    ("agent", False, False), ("codex", False, False)):
                stream = io.BytesIO(json.dumps(_snapshots()).encode())
                with redirect_stdout(io.StringIO()) as sink:
                    status = cli.execute(actor, save=save, stream=stream)
                self.assertEqual(status == 0, ok)
                self.assertEqual(json.loads(sink.getvalue())["ok"], ok)
                self.assertNotIn("SECRET", sink.getvalue())

    def test_explicit_append_replay_and_conflict_in_temporary_vault(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            vault = root / "fixture"
            vault.mkdir()
            with patch.dict(os.environ, HOME=str(root), TMPDIR=str(root)):
                def save(events):
                    return history(vault, "personal", dict(op="append", events=events),
                                   caller="manual", save=True)

                for first, batch in ((_orca(), _snapshots()), (_codex(), _pages())):
                    events = convert(batch)["events"]
                    self.assertEqual(save(convert(first)["events"])["added"], 2)
                    self.assertEqual(save(events)["added"], 2)
                    self.assertEqual(save(events)["repeated"], 4)
                    with self.assertRaises(ValueError):
                        save([dict(events[0], text="altered")])
                state = history(vault, "personal", dict(op="describe", only="journal"))
                self.assertEqual(state["through"], 8)


if __name__ == "__main__":
    unittest.main()
