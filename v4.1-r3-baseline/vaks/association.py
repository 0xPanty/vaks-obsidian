"""Propose questions about a new source, never write to an old source.

A-MEM (NeurIPS 2025, §3) motivates the arrival trigger. Keep VAKS's existing
sparse index and signed positions. A link is a navigation clue, not a proof.
Candidate/reading limits here do NOT apply to dependency invalidation.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import PurePosixPath
import re
import time

import numpy as np

from .blocks import HEADER, MAX_CHARS
from .cellproof import markup_lines
from .common import IntegrityError, digest
from .language import norm, query_terms, terms, GLOSS_PAIRS
from .learning import usable, UNSAFE
from .links import _visible, _refs
from .matching import FILLER
from .planning import Request
from .policy import cues, validity
from .reviewed import ReviewMap
from .workspace import state

# Experimental work bounds. The sparse scorer still allocates a score per
# passage, and Markdown visibility requires reading earlier lines in a file.
_MAX_WINDOWS = 3
_MAX_DOCS = 12
_MAX_TERMS = 72
_CHANGE = re.compile(r"更正|修订|改为|改至|调整|变更|延期|更新|另行通知|"
                     r"\b(?:correct(?:ion|ed)|revised|amendment|updated|postponed|extended)\b")
_LIMIT = re.compile(r"例外|除外|除非|不含|不包括|不适用|仅限|豁免|但|只限|"
                    r"\b(?:except(?:ions?)?|unless|exempt\w*|only|however|excluding|not applicable)\b")
_STALE = re.compile(r"已撤[回销]|已过期|已废止|已失效|作废|已被替代|旧版|旧通知|"
                    r"\b(?:withdrawn|retracted|revoked|superseded|expired|obsolete)\b")
# Only explicit, document-wide declarations. A bus cancellation, quotation
# about an old notice, or an example does not revoke the surrounding notice.
_WHOLE = re.compile(
    r"^(?:#{1,6}\s+|[-+]\s+)?(?:\*\*|【|\[)?\s*(?:"
    r"(?:(?:本|此|这|整份)(?:份|则|篇|条)?(?:通知|公告|通告|公文|文件|文档|说明|规定|文|页|版本)|全文)"
    r"\s*(?:自?即日起|现|已经|已|正式|予以?|被){0,5}(?:撤回|撤销|废止|作废|失效|不再有效|无效|被替代)"
    r"|(?:this|the entire)\s+(?:notice|announcement|document|circular|policy)"
    r"\s+(?:(?:has been|is|was|hereby|now|officially)\s+)*(?:withdrawn|retracted|revoked|void|superseded|no longer valid)"
    r")\s*(?=$|[。.!！；;,，:：\]】*]|(?:as of|effective|since)\b)")
# In a new announcement, an explicit object after the withdrawal verb can
# identify the *older* rule. This does not override a whole-document marker.
_PRIOR = r"(?:旧|原|此前|先前|上次|前一)(?:版|份|则)?(?:通知|公告|通告|规[则定]?|安排|文件)"
_REVISES_PRIOR = re.compile(
    r"(?:撤回|撤销|废止|作废|替代|取代)\s*" + _PRIOR +
    r"|" + _PRIOR + r"[现已被]{0,4}(?:撤回|撤销|废止|作废|失效).{0,40}(?:改为|现行|调整为|新规|新通知)"
    r"|\b(?:withdraws?|retracts?|revokes?|supersedes?) (?:the )?(?:old|previous|prior) (?:notice|rule|policy)\b")
_CREDIT = re.compile(r"(?:^|(?<=[。.!！?？]))\s*[(【]?(?:转载自|转自|转载来源|reposted from|reprinted from)\s*:?\s*"
                     r"(?:\[\[.{1,128}\]\]|[a-z\u3400-\u9fff _-]{1,32})[)】]?[。.]?$")
_PAGE = re.compile(r"(?:第\s*\d+\s*页|page\s+\d+(?:\s+of\s+\d+)?)")
_NEGATED = re.compile(r"(?:不|未|无|不得|不可|不能|禁止|没有|并非|严禁|\b(?:not|never|no|cannot|\w+n't))\s*$")
_GENERIC = FILLER | set(terms("通知 例外 除外 规定 原文 适用 条件 相关 内容 如果 要求 说明 时间 日期 必须 "
                              "请查 另见 参考 注意 文件 通用 报告 登记 需要 可以 资料 更新 更正 "
                              "notice new must only except exception unless required updated correction"))


def _words(text):
    return {w for w in terms(text) if len(w) >= 2 and not w.startswith(":")
            and not w[0].isnumeric() and w not in _GENERIC}


def _query(text, index):
    # A bilingual glossary supplies weak matching clues in both directions.
    # Never use an expanded term as a quote or as a proposed new fact.
    words = _words(text)
    query = {w: weight for w, weight in query_terms(text).items()
             if w in words or (weight < .5 and w.isalpha() and w not in _GENERIC)}
    for pattern, en in GLOSS_PAIRS:
        if en & words:
            for zh in pattern.pattern.split("|"):
                if zh.isalpha():
                    for term in _words(zh):
                        query.setdefault(term, .42)
    keys = sorted((w for w in query if w in index.vocab),
                  key=lambda w: (-query[w] * index.idf(w), w))
    return {w: query[w] for w in keys[:_MAX_TERMS]}


def _values(note, key):
    value = note.meta.get(key)
    for entry in (value if isinstance(value, (list, tuple)) else [value]):
        if isinstance(entry, str) and entry.strip():
            yield entry.strip()


def _allowed(note, domain, space):
    if not usable(note, domain, space):
        return False
    return not any(norm(v) in {"draft", "archive", "草稿", "草拟", "提议", "候选", "撤回",
                               "archived", "expired", "withdrawn", "retracted", "superseded"}
                   for key in ("kind", "type") for v in _values(note, key))


def _body_rows(note):
    """Read visible status markers before dropping mixed-markup evidence."""
    rows = dict(_visible(note))
    start = note.front_end
    blocked_level = None
    for i, (raw, risks) in enumerate(markup_lines(note.lines[start:]), start + 1):
        if i not in rows:
            continue
        shown = rows[i].replace("\0", " ")
        heading = HEADER.match(shown)
        folded = norm(shown).strip()
        if "删除线" not in risks and _WHOLE.match(folded):
            return {}, True
        bad = "draft" in cues(shown) or (_STALE.search(folded) and not _REVISES_PRIOR.search(folded))
        if heading and (not blocked_level or len(heading[1]) <= blocked_level):
            blocked_level = len(heading[1]) if bad else None
        if bad or blocked_level or risks or "\0" in rows[i] or "`" in raw:
            rows.pop(i, None)
    return rows, False


def document_withdrawn(note) -> bool:
    """Explicit whole-document withdrawal only. Keep all other validity checks."""
    return validity(note) in {"retracted", "superseded"} or _body_rows(note)[1]


def eligible_span(note, start, end) -> bool:
    """Text/section eligibility. Callers still check scope, original hashes and ledger."""
    if (type(start) is not int or type(end) is not int
            or not note.front_end < start <= end <= len(note.lines)
            or validity(note) != "no_explicit_exclusion"):
        return False
    rows, withdrawn = _body_rows(note)
    return (not withdrawn and all(i in rows for i in range(start, end+1))
            and any(rows[i].strip() for i in range(start, end+1)))


def _origins(note, visible):
    # Only omit explicitly labelled page counters and isolated reprint credits
    # from the copy comparison. Even a bare digit can be a separate amount.
    lines = (" ".join(norm(s).split()) for s in visible.values() if s.strip() and not HEADER.match(s))
    content = (_CREDIT.sub("", s).strip() for s in lines if not _PAGE.fullmatch(s))
    body = "\n".join(s for s in content if s)
    ids = {("hash", note.sha), ("id", note.doc_id)}
    if body:
        ids.add(("body", digest(body)))
    for key in ("source_id", "source", "siyuan_doc_id", "siyuan_document_id"):
        ids.update(("id", v) for v in _values(note, key))
    return ids


@dataclass(frozen=True)
class _Span:
    doc: str
    start: int
    end: int
    text: str

    def anchor(self, snap):
        note = snap.notes[self.doc]
        return dict(note.anchor(self.start, self.end), relative_path=note.path)


@dataclass(frozen=True)
class _Match:
    span: _Span
    signals: tuple[str, ...]
    overlap: frozenset
    score: float


def _flags(text):
    s = norm(text)
    if _CHANGE.search(s):
        yield "possible_correction"
    if _LIMIT.search(s):
        yield "possible_exception"


def _without_links(text):
    # In particular do not turn a broken/ambiguous [[title]] into a title query.
    return "\n".join(re.sub(r"!?\[\[.*?\]\]|!?\[.*?\]\(.*?\)", " ", line)
                    for line in text.splitlines())


def _only_trailing_counter(a, b):
    # Without an explicit link, identical complete prose plus one detached
    # footer number is a weak cue. Never drop numeric lines from source IDs.
    first, _, x = a.strip().rpartition("\n")
    second, _, y = b.strip().rpartition("\n")
    return (first == second and first.endswith(("。", "！", "!", "."))
            and x.strip().isdecimal() and y.strip().isdecimal()
            and not re.search(r"费|价|额|款|数|量|限|分|元|港币|金额|\b(?:fee|cost|price|amount|total)\b",
                              norm(first)))


def _focus(trigger, match):
    """Return None when a shared substring would silently remove a negation."""
    if "term_overlap" not in match.signals:
        return ""
    a, b = (_without_links(s.text[:MAX_CHARS]) for s in (trigger, match.span))
    phrases = []
    for i, j, size in SequenceMatcher(None, a, b).get_matching_blocks():
        for token in re.finditer(r"[\u3400-\u9fff]+|[A-Za-z]+", a[i:i+size]):
            word = token[0]
            if len(word) >= 2 and (bool(_NEGATED.search(norm(a[:i+token.start()]))) !=
                                   bool(_NEGATED.search(norm(b[:j+token.start()])))):
                return None
            if 3 <= len(word) <= 15 and not UNSAFE.search(word) and _words(word) & match.overlap:
                phrases.append(word)
    return max(phrases, key=len, default="")


class _Discovery:
    def __init__(self, ws, domain, review, budget):
        self.engine, self.snap = ws.engine, ws.snapshot
        self.domain, self.review, self.budget = domain, review, budget
        self.cache, self.origin, self.live = {}, {}, {}
        self.metrics = dict(model_calls=0, documents_scanned=0, lines_scanned=0,
                            source_rereads=0, links_checked=0, bm25_queries=0,
                            postings_visited=0, score_rows=0, candidate_windows=0,
                            budget_skips=0, chars=0, proposals=0)
        self.allowed = {d for d, n in self.snap.notes.items()
                        if d not in review.unlocated and _allowed(n, domain, self.snap.space)}
        self.metrics["metadata_checked"] = len(self.snap.notes)
        self.mask = np.array([d in self.allowed for d in self.engine.doc_ids], dtype=bool)

    def current(self, d):
        if d not in self.live:
            self.metrics["source_rereads"] += 1
            self.live[d] = self.snap.current(d)
        return self.live[d]

    def lines(self, d):
        if d in self.cache:
            return self.cache[d]
        n = self.snap.notes[d]
        self.metrics["documents_scanned"] += 1
        self.metrics["lines_scanned"] += len(n.lines) - n.front_end
        rows, _ = _body_rows(n)
        blocked = self.review.blocked.get(d, ())
        for item in blocked:
            for i in range(item["start"], item["end"]+1):
                rows.pop(i, None)
        self.cache[d] = rows
        self.origin[d] = _origins(n, rows)
        return rows

    def spans(self, d, a, b, cap):
        """Maximal contiguous safe runs. No gap filling, clipping, or ellipses."""
        rows = self.lines(d)
        start = last = None
        used = 0
        for i in range(a, b + 2):
            raw = rows.get(i) if i <= b else None
            if raw is None or (start and (used + 1 + len(raw) > min(MAX_CHARS, cap))):
                if start:
                    yield _Span(d, start, last, self.snap.notes[d].excerpt(start, last))
                start = None
                used = 0
            if raw is None or len(raw) > cap or (not start and not raw.strip()):
                continue
            used += len(raw) + (1 if start else 0)
            start = start or i
            if raw.strip():
                last = i

    def triggers(self, d):
        rows = self.lines(d)
        if not rows:
            return []
        graph = self.engine.graph
        links = defaultdict(list)
        if graph:
            for i, line in rows.items():
                if "[" not in line:
                    continue
                for ref in _refs(line):
                    self.metrics["links_checked"] += 1
                    dest = graph.resolve(d, line[ref.begin:ref.end])
                    if (dest["status"] == "resolved" and dest["doc_id"] != d
                            and dest["doc_id"] in self.allowed and dest["start"]):
                        links[i].append(dest)
        options = {}
        for j in self.engine.grouped.get(d, ()):
            p = self.engine.passages[j]
            for s in self.spans(d, p.start, p.end, self.budget):
                targets = [t for i in range(s.start, s.end + 1) for t in links.get(i, ())]
                priority = (min(2, len({t["doc_id"] for t in targets})), len(set(_flags(s.text))))
                options[s] = (priority, targets)
        # Favour the tail for appends when links and caveat cues are tied.
        if len(options) > _MAX_WINDOWS:
            tail = next(reversed(options))
            priority, targets = options[tail]
            options[tail] = ((*priority, 1), targets)
        # Growing the reading cap can absorb unrelated neighbouring lines.
        # Retain the line carrying the actual links as an alternative trigger.
        for i, targets in links.items():
            if len(rows[i]) <= self.budget:
                s = _Span(d, i, i, self.snap.notes[d].excerpt(i, i))
                priority = (min(2, len({t["doc_id"] for t in targets})), len(set(_flags(s.text))), 2)
                options[s] = (priority, targets)
        return sorted(options.items(), key=lambda item: item[1][0], reverse=True)[:_MAX_WINDOWS]

    def shortlist(self, s, query, targets):
        """Use existing BM25 postings and keep the strongest passages per source."""
        engine = self.engine
        found = defaultdict(list)
        for target in targets:
            d = target["doc_id"]
            if d not in found and len(found) >= _MAX_DOCS:
                break
            a, b = target["start"], target["end"]
            if target["kind"] != "block":
                # Check the start and one distant caveat in a linked file.
                # A section link never navigates past the next heading.
                a = a if target["kind"] == "heading" else self.snap.notes[d].front_end + 1
                rows = self.lines(d)
                last = len(self.snap.notes[d].lines)
                if target["kind"] == "heading":
                    if a not in rows:
                        continue
                    for i in range(a+1, last+1):
                        if HEADER.match(self.snap.notes[d].lines[i-1]):
                            last = i - 1
                            break
                b = min(a + 16, last)
                for i in range(last, b, -1):
                    if i in rows and any(_flags(rows[i])):
                        found[d].append((i, min(i+1, last), True))
                        break
            elif not all(i in self.lines(d) for i in range(a, b+1)):
                continue
            found[d].append((a, b, True))
        if query:
            idx = engine.lexical
            scores = idx.score(query)
            self.metrics["bm25_queries"] += 1
            self.metrics["postings_visited"] += sum(int(idx.dfs[idx.vocab[t]]) for t in query)
            self.metrics["score_rows"] += int(scores.size)
            eligible = self.mask.copy()
            eligible[engine.mapping[s.doc]] = False
            hits = np.flatnonzero((scores > 0) & eligible[engine.index])
            for j in hits[np.argsort(-scores[hits], kind="stable")]:
                p = engine.passages[j]
                if p.doc_id not in found and len(found) >= _MAX_DOCS:
                    continue
                if len(found[p.doc_id]) < 3:
                    found[p.doc_id].append((p.start, p.end, False))
        return found

    def matches(self, s, targets):
        text = _without_links(s.text)
        query = _query(text, self.engine.lexical)
        cap = self.budget - len(s.text)
        direct = _words(text)
        for d, windows in self.shortlist(s, query, targets).items():
            self.lines(d)
            if self.origin[d] & self.origin[s.doc]:
                continue
            for a, b, linked in windows:
                for candidate in self.spans(d, a, b, cap):
                    self.metrics["candidate_windows"] += 1
                    raw = _without_links(candidate.text)
                    if not raw.strip() or (norm(raw).strip() == norm(text).strip()):
                        continue
                    if not linked and _only_trailing_counter(text, raw):
                        continue
                    if all(not line.strip() or HEADER.match(line) for line in raw.splitlines()):
                        continue
                    shared = frozenset(_words(raw).intersection(query))
                    literal = shared & direct
                    # A generic keyword or one translated word is not enough.
                    if not linked and not (len(shared) >= 2 or any(
                            t.isascii() and len(t) >= 6 for t in literal)):
                        continue
                    flags = list(_flags(raw))
                    has_cue = bool(flags)
                    if linked:
                        flags.append("explicit_link")
                    if literal:
                        flags.append("term_overlap")
                    if shared - direct:
                        flags.append("glossary_clue")
                    mass = sum(query[t] * (1 + self.engine.lexical.idf(t)) for t in sorted(shared))
                    # Saturate repeated topic matches so a linked exception can compete.
                    score = mass / (mass + 5.) + 2 * linked + .25 * has_cue
                    yield _Match(candidate, tuple(flags), shared, score)

    def select(self, s, targets):
        pool = list(self.matches(s, targets))
        chosen, covered, origins = [], set(), set(self.origin[s.doc])
        room = self.budget - len(s.text)
        while pool and len(chosen) < 2:
            def rank(m):
                novelty = len(m.overlap - covered) / max(1, len(m.overlap))
                return m.score + (.45 * novelty if chosen else 0)
            best = max(pool, key=rank)
            pool.remove(best)
            row = best.span
            if self.origin[row.doc] & origins or any(
                norm(row.text).strip() == norm(m.span.text).strip() for m in chosen):
                continue
            if len(row.text) > room:
                self.metrics["budget_skips"] += 1
                continue
            if self.current(row.doc):
                chosen.append(best)
                covered.update(best.overlap)
                origins.update(self.origin[row.doc])
                room -= len(row.text)
        return chosen

    def propose(self, d):
        if d not in self.allowed or not self.current(d):
            return
        proposals = []
        for s, (_, targets) in self.triggers(d):
            chosen = self.select(s, targets)
            if chosen:
                proposals.append((s, chosen))
        if not proposals:
            return
        s, chosen = max(proposals, key=lambda pair: (
            len(pair[1]), len(set(_flags(pair[0].text))), sum(m.score for m in pair[1])))
        signals = sorted(set(_flags(s.text)).union(*(m.signals for m in chosen)))
        self.metrics["chars"] += len(s.text) + sum(len(m.span.text) for m in chosen)
        self.metrics["proposals"] += 1
        names = [PurePosixPath(self.snap.notes[x].path).stem[:36] for x in [d, *(m.span.doc for m in chosen)]]
        topic = "、".join("《" + n + "》" for n in names)
        focus = dict.fromkeys(_focus(s, m) for m in chosen)
        focus.pop("", None)
        if None in focus:
            signals.append("possible_conflict")
        elif focus:
            topic += "中涉及" + "、".join("“" + word + "”" for word in focus)
        if "possible_conflict" in signals:
            ask = "在肯定与否定上是否矛盾？适用对象、版本、生效时间和例外是否相同？"
        elif "possible_correction" in signals:
            ask = "涉及同一事项的更正吗？生效时间、适用对象和仍保留的例外分别是什么？"
        elif "possible_exception" in signals:
            ask = "说的是同一对象和时期吗？哪项限制或例外可能改变适用范围？"
        else:
            ask = "讨论的对象、条件和时间是否一致？哪些内容可以互补，哪些仅是用词相近？"
        return dict(trigger=s.anchor(self.snap), related=[m.span.anchor(self.snap) for m in chosen],
                    question="请对照" + topic + "的原文。它们" + ask, signals=signals)


def discover(ws, domain: str, changed: list[str], *, max_chars=1600) -> dict:
    """Read only. max_chars counts original characters per proposal, including C."""
    started = time.perf_counter()
    if (not isinstance(domain, str) or not domain.strip() or not isinstance(changed, list)
            or any(not isinstance(d, str) for d in changed)
            or type(max_chars) is not int or max_chars < 0):
        raise ValueError("需要明确的资料范围、文档 ID 列表与非负整数字数。")
    with ws.lock:
        ws._current()
        with state(ws.run, ws.snapshot) as (_, history):
            version = history.version()
            review = ReviewMap(history, Request("检查可用来源", domain=domain, mode="explain"))
            search = _Discovery(ws, domain, review, max_chars)
            ids = list(dict.fromkeys(changed))
            proposals = [p for d in ids if (p := search.propose(d))]
            if history.version() != version:
                raise IntegrityError("登记已改变，请重新检查来源。")
        ws._current()
        search.metrics.update(changed=len(ids), elapsed_ms=round(1000 * (time.perf_counter()-started), 3))
        return dict(proposals=proposals, metrics=search.metrics)
