"""Preview a single already-exported conversation. No I/O or platform access.

Orca v1.4.316 agent read --json and Codex 0.179.0 App Server v2.
The export and its origin are caller-supplied, not authenticated here.
Optional payload wrappers: {"snapshots": [Orca replies in prefix order]}
or {"pages": [{"request": ..., "response": ...}, ...]} for Codex.
Keep IDs independent of batching, order of JSON keys, and time of import.
"""
import datetime
import hashlib
import json
import re
import unicodedata


_MAX = 4 * 1024 * 1024
_LOCAL = datetime.timezone(datetime.timedelta(hours=8))
_AUTO = re.compile(
    r"<\s*(?:/\s*)?(?:environment_context|permissions|instructions|developer|system|"
    r"app-context|subagent_notification|turn_aborted|command-name|local-command-\w+|"
    r"session-context|skill|tools?|user_instructions|collaboration|tool_response|"
    r"system-reminder|send_user_message_question_reply|appshot|user_shell_command|"
    r"tool_result|tool_call|reasoning|analysis|thinking|developer_message|"
    r"system_message|multi_agent_role|multi_agent_mode|skills_instructions)\b"
    r"|^[ \t]*(?:#\s*(?:AGENTS\.md instructions|Context from my IDE)|"
    r"Message Type:\s*(?:NEW_TASK|MESSAGE|FINAL_ANSWER)|"
    r"This session is being continued from a previous conversation|"
    r"\[Request interrupted by user|You are a newly spawned child agent)",
    re.IGNORECASE | re.MULTILINE,
)


def _require(test, reason="导出格式不符合约定"):
    if not test:
        raise ValueError(reason)


def _object(value):
    _require(isinstance(value, dict))
    return value


def _items(value, limit=500):
    _require(isinstance(value, list) and len(value) <= limit)
    return [_object(entry) for entry in value]


def _identifier(value):
    _require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9._-]{1,160}", value),
             "来源标识缺失或不合法")
    return value


def _token(prefix, *parts):
    data = json.dumps(parts, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return prefix + "." + hashlib.sha256(data).hexdigest()


def _body(value):
    _require(isinstance(value, str) and len(value) <= 32768 and
             not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value),
             "消息正文无效或超过 32768 字")
    return value


def _automatic(text):
    # Normalize only the detector input. Retain the original text verbatim.
    clean = "".join(c for c in unicodedata.normalize("NFKC", text)
                    if unicodedata.category(c) != "Cf")
    return not clean.strip() or _AUTO.search(clean.replace("\r", "\n"))


def _day(item, turn, role):
    # Preserve older per-item millisecond timestamps. In App Server 0.179.0
    # both Turn and ThreadTurnsListTurn instead report Unix seconds.
    ms = item.get("completedAtMs")
    if ms is None:
        ms = item.get("startedAtMs")
    if ms is not None:
        _require(type(ms) is int and 0 <= ms < 253402272000000, "消息时间无效")
        seconds = ms // 1000
    else:
        seconds = turn.get("startedAt" if role == "user" else "completedAt")
        if seconds is None:
            return {}
        _require(type(seconds) is int and 0 <= seconds < 253402272000, "轮次时间无效")
    return {"day": datetime.datetime.fromtimestamp(seconds, _LOCAL).date().isoformat()}


def _match(row, session):
    for key in ("threadId", "thread_id", "orcaSessionId", "orca_session_id"):
        _require(key not in row or row[key] == session, "会话标识冲突")
    _require(row.get("ephemeral", False) is False and row.get("parentThreadId") is None,
             "不导入临时或子代理会话")
    source = row.get("source")
    _require(source != "subAgent" and not (isinstance(source, dict) and "subAgent" in source),
             "不导入子代理会话")


def _visible(row):
    for key in ("hidden", "isHidden", "is_hidden", "private", "isPrivate", "is_private", "internal",
                "isInternal", "is_meta", "isMeta", "is_visually_hidden_from_conversation"):
        if row.get(key, False) is not False:
            return False
    if (row.get("visible", True) is not True or
            row.get("visibility", "visible") not in ("visible", "public")):
        return False
    mod = row.get("moderation")
    if mod is not None:
        if _object(mod).get("moderated") is not False:
            return False
        if mod.get("display") is not None and _object(mod["display"]).get("mode") != "show":
            return False
    return True


def _allowed(row, session, role=None, turn=None):
    """Check scope even when the message itself will be skipped."""
    visible = True
    metadata = row.get("metadata")
    for obj in (row,) if metadata is None else (row, _object(metadata)):
        _match(obj, session)
        if turn is not None:
            _require(obj.get("turnId", turn) == turn, "轮次冲突")
        if not _visible(obj) or (role is not None and obj.get("role", role) != role):
            visible = False
        author = obj.get("author")
        if role is not None and isinstance(author, dict) and author.get("role", role) != role:
            visible = False
        if role is not None and (obj.get("status", "completed") not in ("completed", "done")
                                 or obj.get("error") is not None
                                 or obj.get("channel", "final") != "final"
                                 or obj.get("phase", "final_answer") != "final_answer"
                                 or obj.get("recipient") not in (None, "all")):
            visible = False
    return visible


def _scope(row, session):
    _require(_allowed(row, session), "不导入私有会话")


def _orca_snapshot(payload, expected):
    _scope(payload, expected)
    _require(payload.get("ok") is True and "error" not in payload)
    result = _object(payload.get("result"))
    _scope(result, expected)
    _require(result.get("orcaSessionId") == expected, "Orca 会话标识不一致")
    _require((result.get("kind"), result.get("source")) in
             (("chat", "chat"), ("terminal", "transcript")))
    _require(result.get("state") == "done" and result.get("limited") is False
             and result.get("error") is None and result.get("truncated", False) is False,
             "只接受已结束、未截短的 Orca 单会话快照")
    entries = _items(result.get("entries"), 100)
    _require(entries and entries[-1].get("kind") == "message" and
             entries[-1].get("role") == "assistant", "缺少结束答复")
    return result["source"], entries


def _orca(payload, expected):
    # Only replies that ended a supplied complete snapshot are confirmed.
    # Compare the entire prefix, including hidden items and tool positions.
    if "snapshots" in payload:
        _require(set(payload) == {"snapshots"})
        shots = _items(payload["snapshots"], 100)
        _require(shots, "缺少 Orca 快照")
    else:
        shots = [payload]
    finals = set()
    previous = []
    source = None
    for shot in shots:
        current, entries = _orca_snapshot(shot, expected)
        # Python's raw equality would treat false and 0 as identical flags.
        canonical = [json.dumps(e, ensure_ascii=False, sort_keys=True) for e in entries]
        if previous:
            _require(current == source and canonical[:len(previous)] == previous,
                     "同一会话的后续快照必须保留完整前缀")
            if len(entries) > len(previous):
                _require(any(e.get("kind") == "message" and e.get("role") == "user"
                             for e in entries[len(previous):-1]), "新增答复缺少用户消息")
        finals.add(len(entries) - 1)
        previous, source = canonical, current

    # No permanent item IDs. Keep the original absolute positions, including
    # filtered entries. Replaying a single snapshot gives the same IDs.
    for position, entry in enumerate(entries):
        _require(entry.get("shortened", False) is False and entry.get("truncated", False) is False,
                 "不接受截短的 Orca 消息")
        kind, role = entry.get("kind"), entry.get("role")
        if (kind == "message" and role == "system" and source == "chat") or kind == "clear":
            raise ValueError("Orca 可能已清空上下文，不能拼接前后会话")
        if (not _allowed(entry, expected, role) or kind != "message" or
                role not in ("user", "assistant") or
                (role == "assistant" and position not in finals)):
            yield None
            continue
        yield {"id": _token("orca", expected, position), "role": role,
               "text": _body(entry.get("text"))}


def _response(rpc):
    _require("error" not in rpc and "result" in rpc)
    return _object(rpc["result"])


def _page(payload, expected, cursor, requests):
    # thread/turns/list need not echo the thread ID. Keep both sides of
    # each RPC, and require a contiguous, unambiguous chain of request IDs.
    _require(set(payload) == {"request", "response"})
    request, rpc = _object(payload["request"]), _object(payload["response"])
    _scope(request, expected)
    _scope(rpc, expected)
    key = request.get("id")
    _require((type(key) is int or (isinstance(key, str) and key.strip() and key.isprintable())) and
             type(rpc.get("id")) is type(key) and rpc.get("id") == key and key not in requests,
             "Codex 请求与回执编号不符")
    requests.add(key)
    _require(request.get("method") == "thread/turns/list")
    params = _object(request.get("params"))
    _scope(params, expected)
    _require(params.get("threadId") == expected, "Codex 请求线程不一致")
    _require(params.get("itemsView") == "full" and params.get("sortDirection") == "asc"
             and params.get("cursor") == cursor, "只接受正序、连续的完整请求")
    result = _response(rpc)
    _scope(result, expected)
    _require("thread" not in result and "nextCursor" in result)
    return _items(result.get("data")), result["nextCursor"]


def _turns(payload, expected):
    if "pages" in payload:
        _require(set(payload) == {"pages"})
        pages = _items(payload["pages"])
        _require(pages, "缺少 Codex 分页")
    elif "request" in payload:
        pages = [payload]
    else:
        _require("response" not in payload)
        _scope(payload, expected)
        result = _response(payload)
        _scope(result, expected)
        _require("data" not in result and result.get("nextCursor") is None)
        thread = _object(result.get("thread"))
        _scope(thread, expected)
        _require(thread.get("id") == expected, "Codex 线程不一致")
        _require(thread.get("nextCursor") is None and thread.get("limited", False) is False
                 and thread.get("truncated", False) is False, "不接受截短的 Codex 会话")
        # thread.sessionId may legitimately name the root of a fork.
        return _items(thread.get("turns"))
    turns = []
    requests, cursors = set(), set()
    cursor = None
    for index, page in enumerate(pages):
        data, cursor = _page(page, expected, cursor, requests)
        if index + 1 == len(pages):
            _require(cursor is None, "缺少后续 Codex 分页")
        else:
            _require(data and isinstance(cursor, str) and cursor.strip() and cursor.isprintable()
                     and cursor not in cursors,
                     "Codex 分页中断或重复")
            cursors.add(cursor)
        turns.extend(data)
        _require(len(turns) <= 500, "单次最多 500 轮")
    return turns


def _codex_message(item, expected, tid):
    if item.get("type") == "userMessage":
        blocks = _items(item.get("content"))
        if not blocks or any(not _allowed(block, expected, "user", tid) or
                             block.get("type") != "text" for block in blocks):
            return None
        return "user", _body("\n".join(_body(b.get("text")) for b in blocks))
    if item.get("type") != "agentMessage" or item.get("phase") != "final_answer":
        return None
    return "assistant", _body(item.get("text"))


def _codex(payload, expected):
    seen = set()
    count = 0
    for turn in _turns(payload, expected):
        visible = _allowed(turn, expected)
        tid = _identifier(turn.get("id"))
        _require(tid not in seen, "重复轮次")
        seen.add(tid)
        _require(turn.get("status") in ("completed", "inProgress", "failed", "interrupted"))
        _require(turn.get("itemsView") == "full", "拒绝摘要或未加载的轮次")
        items = _items(turn.get("items"))
        count += len(items)
        _require(count <= 500, "单次最多 500 项")
        seen_items = set()
        for item in items:
            kind = item.get("type")
            role = "user" if kind == "userMessage" else "assistant"
            display = _allowed(item, expected, role, tid)
            if (turn.get("status") != "completed" or turn.get("error") is not None
                    or kind not in ("userMessage", "agentMessage")):
                yield None
                continue
            uid = _identifier(item.get("id"))
            _require(uid not in seen_items, "重复消息标识")
            seen_items.add(uid)
            message = _codex_message(item, expected, tid) if visible and display else None
            if message is None:
                yield None
                continue
            role, text = message
            yield {"id": _token("codex", expected, tid, uid), "role": role, "text": text,
                   **_day(item, turn, role)}


def convert(request):
    """Validate one JSON object. The return value is a preview, never a write."""
    _require(set(_object(request)) == {"op", "platform", "session", "payload"})
    _require(request["op"] == "convert" and request["platform"] in ("orca", "codex"))
    platform, origin = request["platform"], _identifier(request["session"])
    try:
        size = 0
        encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        for piece in encoder.iterencode(request):
            size += len(piece.encode("utf-8"))
            _require(size <= _MAX, "单次输入超过 4 MiB")
    except (RecursionError, TypeError, OverflowError, UnicodeError):
        raise ValueError("无效 JSON") from None
    payload = _object(request["payload"])
    session = _token(platform, origin)
    rows = _orca(payload, origin) if platform == "orca" else _codex(payload, origin)
    events, skipped = [], 0
    for row in rows:
        if row is None or not row["text"].strip() or _automatic(row["text"]):
            skipped += 1
            continue
        events.append(dict(row, session=session, source=platform))
    return dict(preview=True, events=events, skipped=skipped, partial=skipped > 0)
