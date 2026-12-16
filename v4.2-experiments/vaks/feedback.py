"""Explicit, local preferences over verified source locations. No answer cache."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from os.path import commonprefix
import json
import math
import re
import sqlite3
import time
import unicodedata

from opencc import OpenCC

from .common import IntegrityError, canonical, digest, simple_id, transaction
from .planning import classify
from .policy import domains
from .vault import Snapshot

SCHEMA = "feedback.2"
MODES = ("auto", "quote", "history", "current", "requirements", "explain")
MAX_ANCHORS = 16
MAX_CANDIDATES = 48
MAX_RESULTS = 3
SENSITIVE = ("quote", "history", "current")
DAY = 86400
HALF_LIFE = 180 * DAY
_ANCHOR = ("doc_id", "start", "end", "source_sha256", "excerpt_sha256")
_HEX = re.compile(r"[0-9a-f]{64}")
_HAN = r"[\u3400-\u9fff]"
_TOKEN = re.compile(r"[a-z0-9]+(?:[._:/-][a-z0-9]+)*|" + _HAN + "+")
_SKIP = re.compile(r"请问|请帮我|告诉我|能否|可否|是否|一下|这次|根据|以及|关于|"
                   r"一下子|什么|怎样|如何|哪些|[的了呢吗啊吧我你他这那它是在和也有就着而于]")
_STOP = frozenset("the and for with of is are a an to do does did please me my tell can you".split())
# Detect common changes of requested field even when almost all other words match.
_FIELDS = (
    r"何时|几[号点时月]|哪[天日]|什么时候|日期|时间|期限|截止|到期|\b(?:when|date|deadline|time)\b",
    r"哪[里儿]|哪个地方|何处|地点|地址|位置|在哪|\b(?:where|location|address)\b",
    r"谁|何人|哪位|哪个(?:人|部门|单位|组织)|人名|负责人|\b(?:who|whose|whom|owner)\b",
    r"多少[钱元]|费用|收费|价格|金额|价钱|\b(?:cost|fee|price|amount)\b",
    r"原因|为何|为什么|\bwhy\b",
    r"怎么|如何|怎样|步骤|方法是|\bhow (?:to|do|can|should)\b",
    r"原句|原文|逐字|原话|\b(?:verbatim|quote)\b",
    r"是否已经|有没有|完成没|进度|状态|\b(?:status|completed)\b",
)
_TIME = (r"最新|现[时在行]|目前|今年|今天|当[前下]|\b(?:current|latest|now|today)\b",
         r"原先|当时|历史|去年|以前|过去|最初|\b(?:history|prior|previous|originally)\b",
         r"未来|明年|下次|以后|\b(?:future|next)\b")
_POLITE = re.compile(r"请问|请帮我查一下|请帮我|麻烦查一下|想知道|能否告诉我|告诉我|谢谢|"
                     r"能不能|可不可以|要不要|\b(?:please|can you tell me)\b")
_UNITS = re.compile(r"(?<![a-z0-9.])([0-9]{1,12})\s*([万亿])")
_NEG = re.compile(r"不能|不应|不需要|不可|禁止|排除|例外|不允许|不包括|"
                  r"\b(?:not|never|except|exclude|prohibited|without)\b")


def _require(ok, reason="无效的记忆记录"):
    if not ok:
        raise IntegrityError(reason)


def _string(s: str, maximum: int) -> str:
    _require(isinstance(s, str) and 0 < len(s) <= maximum and s.strip()
             and not any(unicodedata.category(c) in ("Cc", "Cs", "Cf") and c not in "\n\t\r"
                         for c in s), "请检查文本长度、空值或不可见字符")
    return s


def _scope(domain: str, mode: str):
    _require(_string(domain, 120) == domain.strip() and not any(c in domain for c in "\r\n\t*")
             and mode in MODES, "需要明确的领域和检索方式")


def _positions(anchors: list[dict], snapshot: Snapshot | None, domain: str) -> list[dict]:
    _require(isinstance(anchors, list) and 1 <= len(anchors) <= MAX_ANCHORS,
             f"请选 1 到 {MAX_ANCHORS} 处看过的原文")
    seen = {}
    for a in anchors:
        _require(isinstance(a, dict) and all(k in a for k in _ANCHOR), "缺少原文位置或指纹")
        simple_id(a["doc_id"])
        _require(type(a["start"]) is type(a["end"]) is int and
                 1 <= a["start"] <= a["end"] < a["start"] + 256, "原文行号不合法或片段过长")
        for key in ("source_sha256", "excerpt_sha256"):
            _require(isinstance(a[key], str) and _HEX.fullmatch(a[key]), "原文指纹无效")
        if snapshot is not None:
            note = snapshot.verify(a)  # Includes disk reread, space and any supplied text.
            _require(a["start"]>note.front_end,"笔记属性不作为正文标记")
            _require(domain in domains(note,snapshot.space),
                     "所选原文属于另一个领域")
        pos = {k: a[k] for k in _ANCHOR}
        seen[canonical(pos)] = pos
    return list(seen.values())


def _norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split()).rstrip(" ?。！!")


def _tags(text: str, patterns) -> set[int]:
    return {i for i, pat in enumerate(patterns) if re.search(pat, text)}


@dataclass
class _Cue:
    exact: str
    words: set[str]
    chars: set[str]
    numbers: set[str]
    fields: set[int]
    times: set[int]
    negative: bool
    focus: str
    sequence: list[str]

    @classmethod
    def build(cls, raw: str, convert) -> _Cue:
        s = convert(_norm(_string(raw, 2000)))
        _require(any(c.isalnum() for c in s), "需要具体问题")
        exact = digest(s)
        s = _POLITE.sub(" ", s)
        s = _UNITS.sub(lambda m: str(int(m[1]) * (10000 if m[2] == "万" else 100000000)), s)
        focus = re.sub(r"[\s?？!！。,，]", "", s)
        chars, sequence = set(), []
        for term in _TOKEN.findall(_SKIP.sub(" ", s)):
            if re.match(_HAN, term):
                chars.update(term)
                sequence.extend(a+b for a, b in zip(term, term[1:]))
            elif term not in _STOP:
                sequence.append(term)
        numbers = {t for t in _TOKEN.findall(s) if any(c.isdigit() for c in t)}
        numbers.update(re.findall(r"第?[一二三四五六七八九十百零两]+[年月日号期版组章节课届周]", s))
        return cls(exact, set(sequence), chars, numbers, _tags(s, _FIELDS), _tags(s, _TIME),
                   bool(_NEG.search(s)), focus, sequence)

    def keys(self):
        # Keep exact lookup possible for very short questions and unusual scripts.
        return ["=" + self.exact, *sorted(self.words, key=lambda w: (-len(w), w))[:256]]

    def similarity(self, other: _Cue, mode: str) -> float:
        if self.exact == other.exact:
            return 1.0
        if mode in SENSITIVE:
            return 0.0
        if self.numbers != other.numbers or self.negative != other.negative:
            return 0.0
        if self.focus and self.focus == other.focus:
            return .97
        if self.times != other.times and self.times | other.times != {1}:
            return 0.0
        if self.fields and other.fields and self.fields.isdisjoint(other.fields):
            return 0.0
        long_query = min(len(self.words), len(other.words)) >= 20
        if not long_query and (self.fields != other.fields or self.times != other.times):
            return 0.0
        # A small edit in an otherwise identical request can swap the subject or target.
        a, b = self.focus, other.focus
        prefix = len(commonprefix([a, b]))
        suffix = len(commonprefix([a[prefix:][::-1], b[prefix:][::-1]]))
        if prefix + suffix >= .70 * min(len(a), len(b)):
            return 0.0
        common = self.words & other.words
        if len(common) < 4:
            return 0.0
        # Evidence of paraphrasing must be distributed. One matching name or long
        # introductory phrase cannot make two different questions equivalent.
        x, y = self.sequence, other.sequence
        if max(len(x), len(y)) > 256:
            return 0.0
        # SequenceMatcher breaks ties by input order. Check both ways.
        for first, second in ((x, y), (y, x)):
            blocks = SequenceMatcher(None, first, second, autojunk=False).get_matching_blocks()[:-1]
            if len(blocks) < 3 or max(b.size for b in blocks) * 2 >= len(common):
                return 0.0
        # Require a shared point of focus near the end. Repeating the same
        # topic from the opening cannot satisfy this check.
        i, j = len(x)*2//3, len(y)*2//3
        novel = (set(x[i:]) & set(y[j:])) - set(x[:i]) - set(y[:j])
        if not novel or (len(novel) == 1 and len(common) > 12):
            return 0.0
        # Unique features only. Repeating one term cannot inflate the score.
        def mass(x):
            return len(x.words) + .3 * len(x.chars)
        overlap = len(common) + .3 * len(self.chars & other.chars)
        less, more = sorted((mass(self), mass(other)))
        score = min(.95, overlap / math.sqrt(less * more))
        if less < 10 or overlap / more < .20:
            return 0.0
        return score if score >= (.25 if long_query else .55) else 0.0


class Feedback:
    """A single connection and vault view per request. Caller authorizes explicit writes."""

    def __init__(self, db: sqlite3.Connection, snapshot: Snapshot, *,
                 clock: Callable[[], float] = time.time, readonly=False):
        self.db, self.snapshot, self.clock = db, snapshot, clock
        # Legacy single-client callers can revoke the mark they just created.
        # Remote clients pass the exact revision they saw in their own response.
        self._issued = {}
        self.scope = digest(canonical([snapshot.space, str(snapshot.root)]))
        self.convert = OpenCC("t2s").convert
        if readonly:
            return
        db.execute("""CREATE TABLE IF NOT EXISTS feedback_record(
            scope TEXT, id TEXT, domain TEXT NOT NULL, mode TEXT NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY(scope,id)) WITHOUT ROWID""")
        db.execute("""CREATE TABLE IF NOT EXISTS feedback_term(
            scope TEXT, domain TEXT, mode TEXT, word TEXT, id TEXT,
            PRIMARY KEY(scope,domain,mode,word,id),
            FOREIGN KEY(scope,id) REFERENCES feedback_record(scope,id)) WITHOUT ROWID""")
        db.execute("CREATE INDEX IF NOT EXISTS feedback_by_id ON feedback_term(scope,id)")

    def _id(self, row: dict) -> str:
        text, mode = row["cue"], row["mode"]
        sensitive = mode in SENSITIVE or classify(text) in SENSITIVE
        key = text.strip() if sensitive else self.convert(_norm(text))
        identity = [self.snapshot.space, row["domain"], mode, key, row["kind"],
                    sorted(row["anchors"], key=canonical)]
        if row.get("query_key"):
            identity.append(row["query_key"])
        return "fb-" + digest(canonical(identity))

    def _lookup(self, key):
        row = self.db.execute("SELECT body FROM feedback_record WHERE scope=? AND id=?",
                              (self.scope, key)).fetchone()
        return json.loads(row[0]) if row else None

    def _save(self, row):
        scope, key = self.scope, row["id"]
        self.db.execute("DELETE FROM feedback_term WHERE scope=? AND id=?", (scope, key))
        self.db.execute("""INSERT INTO feedback_record VALUES(?,?,?,?,?)
                        ON CONFLICT(scope,id) DO UPDATE SET
                        domain=excluded.domain, mode=excluded.mode, body=excluded.body""",
                        (scope, key, row["domain"], row["mode"], canonical(row)))
        if "revoked_at" not in row:
            cue = _Cue.build(row["cue"], self.convert)
            self.db.executemany("INSERT INTO feedback_term VALUES(?,?,?,?,?)",
                                [(scope, row["domain"], row["mode"], w, key) for w in cue.keys()])

    def remember(self, cue: str, anchors: list[dict], *, domain: str, mode: str = "auto",
                 kind: str = "prefer", confirmed: bool = False,
                 ttl_days: int | None = None, renew: bool = False, query_key: str = "", guard=None) -> dict:
        """An explicit user action only. Repeating an action does not refresh its age."""
        _scope(domain, mode)
        _require(confirmed is True and kind in ("prefer", "avoid") and type(renew) is bool,
                 "请先明确标记看过的原文位置")
        _require(ttl_days is None or (type(ttl_days) is int and 1 <= ttl_days <= 36500),
                 "有效天数应为 1 到 36500 之间的整数")
        _Cue.build(_string(cue, 1024), self.convert)
        with transaction(self.db):
            row = dict(cue=cue, anchors=_positions(anchors, self.snapshot, domain), domain=domain,
                       kind=kind, mode=mode, created_at=self.clock(), ttl_days=ttl_days)
            if query_key!="":
                _require(isinstance(query_key,str) and _HEX.fullmatch(query_key),"检索范围指纹不合法")
                row["query_key"]=query_key
            row["id"] = self._id(row)
            old = self._lookup(row["id"])
            if old and not renew:
                _require("revoked_at" not in old, "这条标记已撤销，重新启用需要明确确认")
                _require(old["ttl_days"] == ttl_days, "有效期不同，请明确确认后更新")
                return old
            row["revision"] = (old.get("revision",1)+1) if old else 1
            if guard is not None:
                guard()
            self._save(row)
            self._issued[row["id"]]=row["revision"]
            return row

    def _problem(self, row, now):
        age = now - row["created_at"]
        if age < 0:
            return "登记时间晚于现在"
        if row["ttl_days"] is not None and age >= DAY * row["ttl_days"]:
            return "标记已到期"
        try:
            _positions(row["anchors"], self.snapshot, row["domain"])
        except IntegrityError:
            return "原文已变动、缺失或无法校验"
        return None

    def recall(self, question: str, *, domain: str, mode: str = "auto",
               limit: int = MAX_RESULTS, enabled: bool = True, diagnostics: bool = False, query_key: str = "", accept_record=None) -> list[dict]:
        _scope(domain, mode)
        _require(type(limit) is int and 0 <= limit <= MAX_RESULTS and type(enabled) is bool and type(diagnostics) is bool,
                 f"最多返回 {MAX_RESULTS} 条标记")
        if not enabled or not limit:
            return []
        try:
            q = _Cue.build(question, self.convert)
        except IntegrityError:
            return []  # Invalid memory cue should not break ordinary retrieval.
        exact_only = mode in SENSITIVE or classify(question) in SENSITIVE
        keys = q.keys()
        now = self.clock()
        # Prune old revisions before the shortlist limit. The in-memory view only
        # rejects obvious mismatches. Selected anchors are still checked on disk.
        def current_revision(doc,sha):
            n=self.snapshot.notes.get(doc)
            return int(n is not None and n.sha==sha)
        self.db.create_function("vaks_current_revision",2,current_revision)
        # Binding every token keeps user input literal. Restrict scope before shortlisting.
        rows = self.db.execute(f"""
            WITH shortlist AS (
              SELECT id, max(word=?) AS exact, count(*) AS matches FROM feedback_term
              WHERE scope=? AND domain=? AND mode=? AND word IN ({','.join('?' for _ in keys)})
              GROUP BY id
            )
            SELECT r.body, s.exact, s.matches FROM shortlist s JOIN feedback_record r ON s.id=r.id
            WHERE r.scope=? AND r.domain=? AND r.mode=?
              AND coalesce(json_extract(r.body,'$.query_key'),'') = ?
              AND NOT EXISTS (SELECT 1 FROM json_each(r.body,'$.anchors') a
                   WHERE vaks_current_revision(json_extract(a.value,'$.doc_id'),
                       json_extract(a.value,'$.source_sha256'))=0)
              AND json_extract(r.body,'$.created_at') <= ?
              AND (json_extract(r.body,'$.ttl_days') IS NULL OR
                   json_extract(r.body,'$.created_at')+86400*json_extract(r.body,'$.ttl_days') > ?)
            ORDER BY s.exact DESC, s.matches DESC, s.id LIMIT ?""",
            (keys[0], self.scope, domain, mode, *keys,
             self.scope, domain, mode, query_key, now, now, MAX_CANDIDATES+1)).fetchall()
        ranked = []
        if len(rows) > MAX_CANDIDATES and rows[-1][1]:
            return []  # An exact negative could be outside the shortlist.
        if len(rows)>MAX_CANDIDATES and rows[-1][1:]==rows[-2][1:]:
            # Ignore the entire truncated tier, not its arbitrary prefix. A hidden
            # negative with the same cue must never lose to ID ordering.
            rows=[r for r in rows if r[1] or r[2]>rows[-1][2]]
        for raw, _, _ in rows[:MAX_CANDIDATES]:
            r = json.loads(raw)
            if "revoked_at" in r:
                continue
            # A caller can request auto or override the route. Protect either end.
            if (exact_only or classify(r["cue"]) in SENSITIVE) and question.strip() != r["cue"].strip():
                continue
            match = q.similarity(_Cue.build(r["cue"], self.convert), mode)
            if not match or self._problem(r, now):
                continue
            # Filter entire records before resolving duplicate votes. A different,
            # superseded copy must not suppress another independent live source.
            if accept_record is not None and not accept_record(r["anchors"]):
                continue
            age = now - r["created_at"]
            score = match * 2 ** (-age / HALF_LIFE)
            if score > 0:
                ranked.append(dict(id=r["id"], kind=r["kind"], match=match, score=score,
                                   anchors=r["anchors"], revision=r.get("revision",1)))
        # Exact queries take precedence. Ambiguous paraphrases fall back to ordinary retrieval.
        if any(r["match"] == 1 for r in ranked):
            ranked = [r for r in ranked if r["match"] == 1]
        ranked.sort(key=lambda r: (-r["match"], r["id"]))
        if ranked and ranked[0]["match"] < 1:
            for rival in ranked[1:]:
                if ranked[0]["match"] - rival["match"] >= .075:
                    break
                if sorted(rival["anchors"], key=canonical) != sorted(ranked[0]["anchors"], key=canonical):
                    return []
            best = sorted(ranked[0]["anchors"], key=canonical)
            ranked = [r for r in ranked if sorted(r["anchors"], key=canonical) == best]
        # Suppress overlapping votes across records. Within a single mark, distinct
        # excerpts may overlap. The downstream ranker must take max rather than sum.
        ranked.sort(key=lambda r: (r["kind"] != "avoid", -r["score"], r["id"]))
        result, taken = [], []
        for r in ranked:
            fresh = []
            for a in r["anchors"]:
                if any(a["excerpt_sha256"] == b["excerpt_sha256"] for b in fresh):
                    continue
                if any(a["excerpt_sha256"] == b["excerpt_sha256"] or
                       (a["doc_id"] == b["doc_id"] and a["start"] <= b["end"]
                        and b["start"] <= a["end"]) for b in taken):
                    continue
                fresh.append(a)
            if fresh:
                taken.extend(fresh)
                dropped = [a for a in r["anchors"] if a not in fresh]
                if diagnostics:
                    result.append({**r, "anchors": fresh, "excluded_anchors": dropped})
                else:
                    result.append({k:v for k,v in {**r,"anchors":fresh}.items() if k!="revision"})
            if len(result) == limit:
                break
        if diagnostics:
            # A suppressed vote still has a real source. Attach identical text at
            # *other* positions to its owner for coverage, never for ranking.
            owner = {}
            tracked = set()
            for row in result:
                if row["kind"] != "prefer" or row["match"] != 1:
                    continue
                for a in row["anchors"]:
                    owner[a["excerpt_sha256"]] = row
                tracked.update(canonical(a) for a in row["anchors"] + row["excluded_anchors"])
            for r in ranked:
                if r["kind"] != "prefer" or r["match"] != 1:
                    continue
                for a in r["anchors"]:
                    row = owner.get(a["excerpt_sha256"])
                    if row is not None and canonical(a) not in tracked:
                        row["excluded_anchors"].append(a)
                        tracked.add(canonical(a))
        return result

    def reposition(self,key,revision,*,confirm=False,guard=None):
        """Exact, unique excerpt in the same note. Never extend the original TTL."""
        from .positions import match_set

        def proposal():
            _require(isinstance(key,str) and type(revision) is int,"标记编号无效")
            old=self._lookup(key)
            _require(old and "revoked_at" not in old and old.get("revision",1)==revision,
                     "标记已撤销或变化，请刷新。")
            anchors=match_set(self.snapshot,old["anchors"])
            row=dict(old,anchors=_positions(anchors,self.snapshot,old["domain"]),revision=1)
            row["id"]=self._id(row)
            _require(not self._problem(row,self.clock()),"标记不在有效期或资料有变化。")
            _require(not self._lookup(row["id"]),"新位置已有标记或曾被撤销，请单独核对。")
            if guard:
                guard(row,old)
            return row

        if confirm is False:
            return proposal()
        _require(confirm is True and guard is not None,"请先核对新位置和上下文。")
        with transaction(self.db):
            row=proposal()
            self._save(dict(id=key,domain=row["domain"],mode=row["mode"],revision=revision,revoked_at=self.clock()))
            self._save(row)
            return row

    def revoke(self, id: str, *, expected_revision: int | None = None) -> dict:
        """Persistent tombstone with no old cue or locations. Not forensic erasure."""
        with transaction(self.db):
            row = self._lookup(simple_id(id))
            _require(row is not None, "找不到这条标记")
            expected = self._issued.get(id) if expected_revision is None else expected_revision
            _require(type(expected) is int and expected==row.get("revision",1),
                     "这条标记已被更新，请先刷新再决定是否撤销")
            if "revoked_at" in row:
                return row
            tomb = dict(id=id, domain=row["domain"], mode=row["mode"], revoked_at=self.clock(), revision=expected)
            self._save(tomb)
            return tomb

    def _records(self, domain=None):
        if domain is not None:
            _scope(domain, "auto")
        for raw, in self.db.execute("""SELECT body FROM feedback_record
                WHERE scope=? AND (? IS NULL OR domain=?) ORDER BY id""", (self.scope, domain, domain)):
            row=json.loads(raw)
            row.setdefault("revision",1)
            yield row

    def status(self, *, domain: str | None = None) -> dict:
        out = {"active": [], "pending": [], "revoked": []}
        now = self.clock()
        for row in self._records(domain):
            if "revoked_at" in row:
                out["revoked"].append(row)
            elif reason := self._problem(row, now):
                out["pending"].append({**row, "reason": reason})
            else:
                out["active"].append(row)
        return out

    def export(self, *, domain: str | None = None) -> dict:
        payload = dict(schema=SCHEMA, space=self.snapshot.space, records=list(self._records(domain)))
        return {**payload, "sha256": digest(canonical(payload))}

    def restore(self, backup: dict) -> dict:
        """Restore an explicit local backup into an empty vault scope, atomically."""
        fields = {"schema", "space", "records", "sha256"}
        _require(isinstance(backup, dict) and set(backup) == fields
                 and backup["schema"] in (SCHEMA, "feedback.1") and backup["space"] == self.snapshot.space
                 and isinstance(backup["records"], list), "备份格式或资料库不匹配")
        payload = {k: backup[k] for k in fields - {"sha256"}}
        _require(digest(canonical(payload)) == backup["sha256"], "备份指纹不匹配")
        if backup["schema"]=="feedback.1":
            _require(all(isinstance(r,dict) and "revision" not in r for r in backup["records"]),
                     "旧格式不能指定标记版本")
            payload=dict(payload,schema=SCHEMA,records=[dict(r,revision=1) for r in backup["records"]])
            backup={**payload,"sha256":digest(canonical(payload))}
        with transaction(self.db):
            if self.db.execute("SELECT 1 FROM feedback_record WHERE scope=? LIMIT 1",
                               (self.scope,)).fetchone():
                _require(self.export() == backup, "请恢复到空的标记库，以免覆盖本地撤销和新记录")
                return {"restored": 0}
            base = {"id", "mode", "domain"}
            for row in backup["records"]:
                _require(isinstance(row, dict) and base <= row.keys()
                         and isinstance(row["id"], str) and re.fullmatch("fb-[0-9a-f]{64}", row["id"])
                         and self._lookup(row["id"]) is None)
                _scope(row["domain"], row["mode"])
                revoked = "revoked_at" in row
                stamp = "revoked_at" if revoked else "created_at"
                fields = base | {stamp}
                _require(type(row.get("revision")) is int and 1<=row["revision"]<=2**53-1)
                fields |= {"revision"}
                if not revoked:
                    fields |= {"cue", "kind", "anchors", "ttl_days"}
                    if "query_key" in row:
                        _require(isinstance(row["query_key"],str) and _HEX.fullmatch(row["query_key"]))
                        fields.add("query_key")
                _require(set(row) == fields and type(row[stamp]) in (int, float)
                         and 0 <= row[stamp] < 253402300800)
                if not revoked:
                    ttl = row["ttl_days"]
                    _require(ttl is None or (type(ttl) is int and 1 <= ttl <= 36500))
                    _require(row["kind"] in ("prefer", "avoid")
                             and _positions(row["anchors"], None, row["domain"]) == row["anchors"])
                    _Cue.build(_string(row["cue"], 1024), self.convert)
                    _require(self._id(row) == row["id"], "标记内容与编号不一致")
                self._save(row)
        return {"restored": len(backup["records"])}
