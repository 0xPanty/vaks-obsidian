"""Synthetic App Server / Orca fixtures only. No access to either application."""
import copy
import json
import unittest

from history_adapters import convert


def _orca():
    return dict(op="convert", session="fixture", platform="orca",
                payload=dict(ok=True, result=dict(
                    kind="chat", source="chat", state="done", limited=False, orcaSessionId="fixture",
                    entries=[dict(kind="message", role="user", text="保留这份记录。"),
                             dict(kind="message", role="assistant", text="已记录。")])))


def _turn():
    return dict(id="turn1", status="completed", itemsView="full", items=[
        dict(type="userMessage", id="1", content=[dict(type="text", text="保留这份记录。")]),
        dict(type="agentMessage", id="2", text="已记录。", phase="final_answer")])


def _codex():
    return dict(op="convert", session="fixture", platform="codex", payload=dict(
        id=2, result=dict(thread=dict(id="fixture", sessionId="fork-root", turns=[_turn()]))))


def _page():
    return dict(op="convert", session="fixture", platform="codex", payload=dict(
        request=dict(id=1, method="thread/turns/list", params=dict(
            threadId="fixture", itemsView="full", sortDirection="asc")),
        response=dict(id=1, result=dict(data=[_turn()], nextCursor=None, backwardsCursor="reverse"))))


class HistoryAdaptersTest(unittest.TestCase):
    def test_export_shapes_preview_only_and_scope(self):
        ids = set()
        for make in (_orca, _codex, _page):
            req = make()
            before = copy.deepcopy(req)
            answer = convert(req)
            self.assertEqual(req, before)
            self.assertTrue(answer["preview"])
            self.assertFalse(answer["partial"])
            self.assertEqual(answer["skipped"], 0)
            self.assertEqual([e["role"] for e in answer["events"]], ["user", "assistant"])
            for e in answer["events"]:
                self.assertEqual(set(e), {"id", "role", "text", "session", "source"})
                self.assertEqual(e["source"], req["platform"])
                for name in ("id", "session"):
                    self.assertRegex(e[name], r"^[a-zA-Z0-9._-]{1,80}$")
                ids.add(e["id"])
        self.assertEqual(len(ids), 4)
        self.assertEqual(convert(_codex()), convert(_page()))

    def test_replay_same_id_if_text_changes(self):
        for make in (_orca, _codex):
            req = make()
            first = convert(req)
            self.assertEqual(convert(req), first)
            if make == _orca:
                req["payload"]["result"]["entries"][-1]["text"] = "不同内容"
            else:
                req["payload"]["result"]["thread"]["turns"][0]["items"][-1]["text"] = "不同内容"
            changed = convert(req)["events"][-1]
            self.assertEqual(changed["id"], first["events"][-1]["id"])
            self.assertEqual(changed["text"], "不同内容")

    def test_wrong_origin(self):
        for make in (_orca, _codex, _page):
            req = make()
            req["session"] = "different"
            self.assertRaises(ValueError, convert, req)
        req = _page()
        req["payload"]["response"]["result"]["data"][0]["items"][1]["threadId"] = "other"
        self.assertRaises(ValueError, convert, req)
        req = _codex()
        req["payload"]["result"]["thread"]["turns"][0]["items"][0]["turnId"] = "another"
        self.assertRaises(ValueError, convert, req)

    def test_orca_rolling_truncated_unsuccessful_or_cleared_refused(self):
        for change in (dict(limited=True), dict(state=None), dict(state="working"),
                       dict(source="transcript"), dict(entries=[])):
            req = _orca()
            req["payload"]["result"].update(change)
            self.assertRaises(ValueError, convert, req)
        req = _orca()
        req["payload"]["result"]["entries"][0]["shortened"] = True
        self.assertRaises(ValueError, convert, req)
        req = _orca()
        req["payload"]["result"]["entries"].insert(0, dict(kind="message", role="system", text="/clear"))
        self.assertRaises(ValueError, convert, req)

    def test_orca_only_known_final_and_user(self):
        req = _orca()
        result = req["payload"]["result"]
        result.update(kind="terminal", source="transcript")
        extra = [dict(kind=k, text="omitted") for k in ("tool", "question", "error", "approval")]
        extra += [dict(kind="message", role=r, text="omitted")
                  for r in ("reasoning", "assistant", "system")]
        result["entries"][1:1] = extra
        result["entries"][-1]["tools"] = [dict(name="omitted")]
        out = convert(req)
        self.assertTrue(out["partial"])
        self.assertEqual(out["skipped"], 7)
        self.assertNotIn("omitted", json.dumps(out))
        self.assertEqual(len(out["events"]), 2)

    def test_codex_ignore_tools_reasoning_commentary_nontext_hidden(self):
        req = _codex()
        items = req["payload"]["result"]["thread"]["turns"][0]["items"]
        extra = [dict(type=k, text="omitted") for k in (
            "reasoning", "commandExecution", "hookPrompt", "mcpToolCall")]
        extra += [dict(type="agentMessage", id="a" + str(i), text="omitted", phase=p)
                  for i, p in enumerate(("commentary", None, "partial_answer"))]
        extra += [dict(type="userMessage", id="u", content=[dict(type="image", url="omitted")]),
                  dict(type="agentMessage", phase="final_answer", id="a3", text="omitted",
                       moderation=dict(moderated=False, display=dict(mode="hide")))]
        items[1:1] = extra
        out = convert(req)
        self.assertTrue(out["partial"])
        self.assertEqual(out["skipped"], len(extra))
        self.assertNotIn("omitted", json.dumps(out))
        self.assertEqual(len(out["events"]), 2)

    def test_codex_status_and_bad_scopes(self):
        for status in ("failed", "interrupted", "inProgress"):
            req = _codex()
            req["payload"]["result"]["thread"]["turns"][0]["status"] = status
            self.assertEqual(convert(req)["events"], [])
        for change in (dict(parentThreadId="parent"), dict(ephemeral=True)):
            req = _codex()
            req["payload"]["result"]["thread"].update(change)
            self.assertRaises(ValueError, convert, req)

    def test_codex_reject_duplicate_identity(self):
        req = _codex()
        turns = req["payload"]["result"]["thread"]["turns"]
        turns.append(_turn())
        self.assertRaises(ValueError, convert, req)
        turns.pop()
        turns[0]["items"][1]["id"] = "1"
        self.assertRaises(ValueError, convert, req)

    def test_codex_wrong_rpc_pair_and_partial_pages(self):
        for change in (dict(sortDirection="desc"), dict(cursor="not-first"), dict(itemsView="summary")):
            req = _page()
            req["payload"]["request"]["params"].update(change)
            self.assertRaises(ValueError, convert, req)
        for change in (dict(id=True), dict(id=3), dict(error={})):
            req = _page()
            req["payload"]["response"].update(change)
            self.assertRaises(ValueError, convert, req)
        req = _page()
        req["payload"]["response"]["result"]["nextCursor"] = "more"
        self.assertRaises(ValueError, convert, req)
        req = _page()
        req["payload"] = req["payload"]["response"]
        self.assertRaises(ValueError, convert, req)

    def test_no_automatic_context(self):
        for text in ("# AGENTS.md instructions", "<environment_context>omitted",
                     "＃ AGENTS.md instructions", "first\n<system-reminder>omitted",
                     "<local-command-stdout>", "Message Type: NEW_TASK", "<INSTRUCTIONS>"):
            req = _orca()
            req["payload"]["result"]["entries"][0]["text"] = text
            self.assertEqual([e["role"] for e in convert(req)["events"]], ["assistant"])

    def test_codex_only_recorded_time_used(self):
        req = _codex()
        turn = req["payload"]["result"]["thread"]["turns"][0]
        turn["startedAt"] = 1
        turn["items"][0]["startedAtMs"] = 16 * 3600 * 1000
        events = convert(req)["events"]
        self.assertEqual(events[0]["day"], "1970-01-02")
        self.assertNotIn("day", events[1])

    def test_sizes_and_malformed_payloads(self):
        for req in (None, {}, [], dict(_orca(), session="a/b"), dict(_orca(), payload=[]),
                    dict(_orca(), payload={"ok": True, "result": {"x": "文"*1400000}})):
            self.assertRaises(ValueError, convert, req)
        req = _orca()
        entry = req["payload"]["result"]["entries"][0]
        entry["text"] = "字"*32768
        self.assertEqual(convert(req)["events"][0]["text"], entry["text"])
        entry["text"] += "字"
        self.assertRaises(ValueError, convert, req)
        req = _codex()
        req["payload"]["result"]["thread"]["turns"][0]["items"] += [dict(type="tool")]*499
        self.assertRaises(ValueError, convert, req)


if __name__ == "__main__":
    unittest.main()
