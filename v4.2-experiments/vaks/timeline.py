"""A local, append-only ledger of reviewed assertions. No text is parsed for events."""
from __future__ import annotations
from .common import VAULT_TZ

from collections import defaultdict
from datetime import date, datetime
from graphlib import CycleError, TopologicalSorter
import json
import re
import sqlite3

from .common import IntegrityError, canonical, digest, simple_id, transaction
from .vault import Snapshot
from .positions import locate
from .policy import declared_domains, validity


_COLUMNS = frozenset("id domain subject field value role status valid_from valid_to "
                     "recorded_at aliases supersedes anchors".split())
_ANCHOR = frozenset("doc_id source_sha256 start end excerpt_sha256".split())
_PRIMARY = ("original", "decision")


def _text(value, name):
    if (not isinstance(value, str) or not value or value.strip() != value
            or not all(ch.isprintable() or ch in "\u3000\u00a0" for ch in value)):
        raise IntegrityError(f"{name} 需要非空的单行文字，前后不能有空白")
    return value


def _day(value, name):
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except (ValueError, TypeError):
        pass
    raise IntegrityError(f"{name} 需要有效日期，格式为 YYYY-MM-DD")


def _recorded(value):
    """Date-only imports are visible at the start of the specified local day."""
    try:
        if isinstance(value, str) and len(value) == 10:
            return datetime.fromisoformat(_day(value, "recorded_at")).replace(tzinfo=VAULT_TZ)
        if isinstance(value, str) and re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}:[0-5]\d)", value
        ):
            return datetime.fromisoformat(value).astimezone(VAULT_TZ)
    except (ValueError, OverflowError, OSError):
        pass
    raise IntegrityError("recorded_at 需要 YYYY-MM-DD 或带时区的 ISO 时间戳")


def _key(event):
    return event["domain"], event["subject"], event["field"]


def _primary(event):
    return (event["status"] in ("confirmed", "retracted")
            and event["role"] in _PRIMARY and bool(event["anchors"]))


def _normalize(raw, space):
    if not isinstance(raw, dict) or raw.keys() - _COLUMNS:
        raise IntegrityError("记录必须是对象，且只含约定字段")
    row = {"id": simple_id(raw.get("id"))}
    for name in ("domain", "subject", "field"):
        row[name] = _text(raw.get(name), name)
    role, status = raw.get("role"), raw.get("status", "pending")
    if role not in (*_PRIMARY, "user", "note", "transcript"):
        raise IntegrityError("不支持该来源角色")
    if status not in ("confirmed", "pending", "retracted"):
        raise IntegrityError("不支持该状态")
    row.update(role=role, status=status)
    value = raw.get("value")
    if status != "retracted" or value is not None:
        _text(value, "value")
    row["value"] = value
    row["valid_from"] = _day(raw.get("valid_from"), "valid_from")
    row["valid_to"] = raw.get("valid_to")
    if row["valid_to"] is not None and _day(row["valid_to"], "valid_to") <= row["valid_from"]:
        raise IntegrityError("valid_to 必须晚于 valid_from")
    _recorded(raw.get("recorded_at"))
    row["recorded_at"] = raw["recorded_at"]
    for name in ("aliases", "supersedes", "anchors"):
        if not isinstance(raw.get(name, []), list):
            raise IntegrityError(f"{name} 需要数组")
    row["aliases"] = sorted({_text(alias, "alias") for alias in raw.get("aliases", [])})
    row["supersedes"] = sorted({simple_id(i) for i in raw.get("supersedes", [])})
    anchors = {}
    for a in raw.get("anchors", []):
        if (not isinstance(a, dict) or set(a) - {"space"} != _ANCHOR or a.get("space", space) != space
                or not isinstance(a["doc_id"], str) or type(a["start"]) is not int
                or type(a["end"]) is not int or not isinstance(a["excerpt_sha256"], str)
                or not isinstance(a["source_sha256"], str)):
            raise IntegrityError("原文位置无效或资料库不匹配，请使用 Note.anchor")
        anchor = {**a, "space": space}
        anchors[canonical(anchor)] = anchor
    row["anchors"] = [anchors[k] for k in sorted(anchors)]
    if status == "retracted" and not row["supersedes"]:
        raise IntegrityError("撤回需要指明原记录")
    if row["supersedes"] and not _primary(row):
        raise IntegrityError("只有附原文并经确认的原件、决定或正式撤回可替代旧记录")
    return row


def _bad_sources(snapshot, row, checked, effective):
    """Anchors in one event form one conjunctive evidence set. Re-read per call."""
    bad = set()
    for a in row["anchors"]:
        doc = a["doc_id"]
        try:
            note = snapshot.verify(a, reread=False)
            if a["start"]<=note.front_end:
                bad.add(doc)
            scope = declared_domains(note)
            if scope and row["domain"] not in scope:
                bad.add(doc)
            if _primary(row) and validity(note, date.fromisoformat(effective)) != "no_explicit_exclusion":
                bad.add(doc)
            if doc not in checked:
                checked[doc] = snapshot.current(doc)
            if not checked[doc]:
                bad.add(doc)
        except IntegrityError:
            bad.add(doc)
    return sorted(bad)


def _repeat_groups(rows):
    """Group re-registrations in this projection, without changing the event graph.

    Match the *whole* signed assertion, including the complete set of original
    document IDs, versions and coordinates, period, role and predecessors.
    Distinct IDs imported at one instant can be parallel explicit branches.
    """
    grouped = defaultdict(list)
    for row in rows:
        if _primary(row) and row["status"] == "confirmed":
            signature = canonical({k:v for k,v in row.items() if k not in ("id","recorded_at")})
            grouped[signature].append(row)
    lookup = {}
    for group in grouped.values():
        if len(group) > 1 and len({_recorded(r["recorded_at"]) for r in group}) > 1:
            ids = frozenset(r["id"] for r in group)
            lookup.update(dict.fromkeys(ids, ids))
    return lookup


def _cuts(rows):
    """Expand only active edges at the caller's two dates. Never change raw history."""
    if not any(r["supersedes"] for r in rows):
        return {}
    repeats = _repeat_groups(rows)
    return {r["id"]: sorted({rid for old in r["supersedes"]
                            for rid in repeats.get(old, (old,))})
            for r in rows if r["supersedes"]}


def _visible(rows, effective, known, now):
    """A supersession cuts off its target permanently, even if later withdrawn."""
    started = []
    for row in rows:
        when = _recorded(row["recorded_at"])
        if when <= now and when.date().isoformat() <= known and row["valid_from"] <= effective:
            started.append(row)
    removed = {i for targets in _cuts(started).values() for i in targets}
    heads = [row for row in started if row["id"] not in removed]
    active = [row for row in heads if not row["valid_to"] or effective < row["valid_to"]]
    return started, heads, active


class Timeline:
    """One namespace per vault root and space. Use a separate connection per request."""

    def __init__(self, db: sqlite3.Connection, snapshot: Snapshot, *, readonly=False):
        self.db = db
        self.snapshot = snapshot
        self.scope = digest(canonical([str(snapshot.root), snapshot.space]))
        if readonly:
            return
        db.execute("""CREATE TABLE IF NOT EXISTS timeline_events (
            seq INTEGER PRIMARY KEY, scope TEXT NOT NULL, id TEXT NOT NULL,
            domain TEXT NOT NULL, field TEXT NOT NULL, raw TEXT NOT NULL,
            sha256 TEXT NOT NULL, UNIQUE(scope,id))""")
        db.execute("""CREATE INDEX IF NOT EXISTS timeline_lookup
                      ON timeline_events(scope, domain, field, seq)""")

    def _rows(self, clause="", params=()):
        query = ("SELECT id,domain,field,raw,sha256 FROM timeline_events WHERE scope=? "
                 + clause + " ORDER BY seq")
        for rid, domain, field, raw, sha in self.db.execute(query, (self.scope, *params)):
            if digest(raw) != sha:
                raise IntegrityError("事件内容校验失败")
            row = json.loads(raw)
            if (row["id"], row["domain"], row["field"]) != (rid, domain, field):
                raise IntegrityError("事件索引校验失败")
            yield row

    def _get(self, rid):
        return next(self._rows("AND id=?", (rid,)), None)

    def version(self):
        last=self.db.execute("SELECT coalesce(max(seq),0) FROM timeline_events WHERE scope=?",
                             (self.scope,)).fetchone()[0]
        return [last,datetime.now(VAULT_TZ).date().isoformat()]

    @staticmethod
    def replaced_ids(rows):
        """Project replacement badges without altering the portable event log."""
        return {rid for group in _cuts(rows).values() for rid in group}

    def linked_targets(self, row):
        """Additional IDs affected by a proposed replacement or withdrawal."""
        targets = set(row["supersedes"])
        if not targets:
            return []
        rows = self._rows("AND domain=? AND field=?", (row["domain"], row["field"]))
        repeats = _repeat_groups(r for r in rows if r["subject"] == row["subject"])
        return sorted({rid for key in targets for rid in repeats.get(key, ())} - targets)

    def check_user_event(self,row):
        """An old, quoted source cannot regain current status by changing its dates.

        The bulk replay path retains the original history. Only interactive entries
        use this guard, checked again under the write lock.
        """
        if not _primary(row):
            return
        rows=[r for r in self._rows("AND domain=? AND field=?",(row["domain"],row["field"]))
              if r["subject"]==row["subject"]]
        if any(r==row for r in rows):
            return
        ids={r["id"]:r for r in rows}
        cuts={}
        for edge, targets in _cuts(rows).items():
            when = ids[edge]["valid_from"]
            for target in targets:
                cuts[target] = min(cuts.get(target, when), when)
        for target in row["supersedes"]:
            prior=ids.get(target)
            if target in cuts or not prior:
                raise IntegrityError("请仅选择同一事项中尚未被替代的登记。")
            if (row["valid_from"]<prior["valid_from"] or
                _recorded(row["recorded_at"])<_recorded(prior["recorded_at"])):
                raise IntegrityError("生效日和登记日均不能早于上一条。")
            if row["role"]=="decision" and prior["role"]=="original" and _primary(prior):
                raise IntegrityError("内部决定不能替代或撤销原件。")
        if row["status"]!="confirmed":
            return
        for old in rows:
            if not _primary(old):
                continue
            ends=[v for v in (old["valid_to"],cuts.get(old["id"])) if v]
            if not ends or (row["valid_to"] and row["valid_to"]<=min(ends)):
                continue
            if any(a["doc_id"]==b["doc_id"] and a["start"]<=y and x<=a["end"]
                    for a in row["anchors"] for b in old["anchors"]
                    for x,y in locate(self.snapshot.notes.get(b["doc_id"]),b)):
                raise IntegrityError("此处旧依据已被替代、撤回或限定期限。请另选新依据，或限定历史补录的结束日。")

    def _check_insert(self,row,checked):
        if _bad_sources(self.snapshot, row, checked, row["valid_from"]):
            raise IntegrityError(f"原文已变化、缺失、位置不符或不适用于该领域和日期 {row['id']}")

    def add(self, events: list[dict], *, expected_version=None) -> dict:
        """Ingest one all-or-nothing batch. Replaying identical IDs is a no-op."""
        if not isinstance(events, list):
            raise IntegrityError("事件批次需要数组")
        pending, checked = {}, {}
        with transaction(self.db):
            for raw in events:
                row = _normalize(raw, self.snapshot.space)
                rid = row["id"]
                existing = pending.get(rid) or self._get(rid)
                if existing is not None:
                    if existing != row:
                        raise IntegrityError(f"记录编号已对应其他内容 {rid}")
                    continue
                pending[rid] = row
            if pending and expected_version is not None and expected_version!=self.version():
                raise IntegrityError("原文打开后已有新登记或日期变化。请先重新检索、核对后再保存。")
            if expected_version is not None:
                for row in pending.values():
                    self.check_user_event(row)
            graph = TopologicalSorter()
            for rid, row in pending.items():
                graph.add(rid)
                for target in row["supersedes"]:
                    prior = pending.get(target) or self._get(target)
                    if prior is None or _key(row) != _key(prior):
                        raise IntegrityError(f"找不到同一领域、对象和字段的前序记录 {target}")
                    if (row["valid_from"] < prior["valid_from"]
                            or _recorded(row["recorded_at"]) < _recorded(prior["recorded_at"])):
                        raise IntegrityError("替代记录的生效、登记时间不能早于前序记录")
                    if row["role"] == "decision" and _primary(prior) and prior["role"] == "original":
                        raise IntegrityError("内部决定不能撤销或替代原件")
                    if target in pending:
                        graph.add(rid, target)
            try:
                graph.prepare()  # Check for cycles without reordering an exported batch.
            except CycleError as exc:
                raise IntegrityError("替代关系不能成环") from exc
            for rid, row in pending.items():
                self._check_insert(row,checked)
                raw = canonical(row)
                self.db.execute("""INSERT INTO timeline_events(scope,id,domain,field,raw,sha256)
                                   VALUES(?,?,?,?,?,?)""",
                                (self.scope, rid, row["domain"], row["field"], raw, digest(raw)))
            total = self.db.execute("SELECT count(*) FROM timeline_events WHERE scope=?",
                                    (self.scope,)).fetchone()[0]
        return dict(added=len(pending), duplicates=len(events) - len(pending), total=total)

    def export(self) -> list[dict]:
        """Canonical replay data, including historical and currently unusable events."""
        return list(self._rows())

    def ask(self, domain, subject, field, *, effective_on=None, known_on=None) -> dict:
        """At date T, what applies using the information recorded through date K?"""
        for name, value in (("domain", domain), ("subject", subject), ("field", field)):
            _text(value, name)
        now = datetime.now(VAULT_TZ)
        today = now.date().isoformat()
        effective = today if effective_on is None else _day(effective_on, "effective_on")
        known = today if known_on is None else _day(known_on, "known_on")
        if known > today:
            raise IntegrityError("尚不能知道未来会登记哪些记录")
        rows = self._rows("AND domain=? AND field=?", (domain, field))
        visible = _visible(rows, effective, known, now)
        return self._answer(domain, subject, field, visible, effective, known, today, {})

    def _answer(self, domain, subject, field, visible, effective, known, today, checked):
        started, heads, live = visible
        # Never use an unreviewed alias to lend a different record authority.
        matches = [r for r in live if subject == r["subject"] or subject in r["aliases"]]
        owners = {r["subject"] for r in matches}
        # An expired canonical name cannot be silently reassigned to another subject.
        if owners and any(r["subject"] == subject for r in started):
            owners.add(subject)
        names = sorted(owners)
        candidates = [r for r in live if r["subject"] in owners]
        bad = {r["id"] for r in candidates if _bad_sources(self.snapshot, r, checked, effective)}
        unanchored = [r["id"] for r in candidates if not r["anchors"]]
        verified = [r for r in candidates if r["id"] not in bad and r["anchors"]]
        facts = [r for r in verified if _primary(r) and r["status"] == "confirmed"]
        withdrawn = [r for r in verified if _primary(r) and r["status"] == "retracted"]
        leads = [dict(r, status="pending", reported_status=r["status"])
                 for r in verified if not _primary(r)]
        stale_primary = [r for r in candidates if r["id"] in bad and _primary(r)]
        stale_disagrees = facts and any(r["status"] != "confirmed" or r["value"] != facts[0]["value"]
                                       for r in stale_primary)
        historical = effective < today or known < today
        future = effective > today
        self_only = bool(candidates) and all(r["role"] == "user" for r in candidates)
        value, evidence = None, []
        if len(names) > 1:
            status, reason, label = "conflict", "ambiguous", "名称对应多个对象，请用各自的完整名称查询"
            leads = []
        elif not names:
            expired = any(subject == r["subject"] or subject in r["aliases"] for r in heads)
            status, reason = "unknown", "expired" if expired else "not_found"
            label = "记录已到期，未找到仍适用的依据" if expired else "没有找到符合日期的记录"
        elif not any(_primary(r) and r["id"] not in bad for r in matches) and subject != names[0]:
            status, reason, label = "pending", "alias_unverified", "这个别名暂时没有可核对的正式来源"
            leads = []
        elif len({r["value"] for r in facts}) > 1:
            status, reason, label, evidence = "conflict", "disagreement", "依据冲突，请核对原文", facts
        elif stale_disagrees or (stale_primary and not facts):
            status, reason, label = "pending", "stale", "相关原文有变化、缺失或在所查日期不适用，请重新核对"
        elif facts and future:
            status, reason, label = "pending", "scheduled", "尚未到所查日期，请到时复核"
            evidence = [dict(r, status="pending", reported_status=r["status"]) for r in facts]
        elif facts:
            value = facts[0]["value"]
            status, reason, label, evidence = "confirmed", "supported", "有记录支持，" + value, facts
        elif withdrawn:
            status, reason, label, evidence = "retracted", "withdrawn", "原记录已撤回", withdrawn
        else:
            status, reason, label, evidence = "pending", "unverified", "只有线索，尚待核对", leads
            if self_only:
                label = "只有本人自述，尚无独立凭据"
            elif unanchored and not leads:
                label = "未附原文位置，尚待核对"
        if reason != "stale" and bad:
            label += "。部分原文已变或找不到，未采信"
        if facts and (leads or unanchored) and reason != "ambiguous":
            label += "。另有待核线索"
        scope = "未来安排" if future else "历史回看" if historical else "本地记录"
        answer = f"{subject} · {field}（{scope}，适用日 {effective}，登记截至 {known}）{label}"
        late_ids = [r["id"] for r in evidence if _recorded(r["recorded_at"]).date().isoformat() > effective]
        if late_ids:
            answer += "。含适用日之后补录的依据"
        hits = self._hits(evidence, status)
        omitted = len({canonical(a) for row in evidence for a in row["anchors"]}) - len(hits)
        return dict(domain=domain, subject=subject, field=field, timezone=VAULT_TZ.key, effective_on=effective, known_on=known,
                    historical=historical, future=future, archive_only=True, status=status, reason=reason,
                    value=value, answer=answer, evidence=evidence, evidence_ids=[r["id"] for r in evidence],
                    stale_ids=sorted(bad), unanchored_ids=unanchored, late_ids=late_ids, leads=leads,
                    subjects=names, self_report_only=self_only, hits=hits, omitted_anchors=omitted)

    def _hits(self, evidence, status):
        hits, used = [], defaultdict(list)
        for row in evidence:
            for a in row["anchors"]:
                doc, start, end = a["doc_id"], a["start"], a["end"]
                if doc not in used and len(used) >= 5:
                    continue
                if len(used[doc]) >= 2 or any(start <= y and x <= end for x, y in used[doc]):
                    continue
                note = self.snapshot.notes[doc]
                if start != end and len(note.excerpt(start, end)) > 520:
                    continue  # Never truncate or silently change the signed span.
                used[doc].append((start, end))
                hits.append(note.hit(start, end, event_id=row["id"], role=row["role"],
                                     status=status, space=self.snapshot.space))
        return hits

    def impact(self) -> dict:
        """Recheck all sources and identify affected fields, including historical ones."""
        now = datetime.now(VAULT_TZ)
        today = now.date().isoformat()
        rows, checked = self.export(), {}
        groups, bad, missing = defaultdict(list), {}, []
        for row in rows:
            groups[_key(row)].append(row)
            if not row["anchors"]:
                missing.append(row["id"])
            elif docs := _bad_sources(self.snapshot, row, checked, today):
                bad[row["id"]] = docs
        started, heads, live = _visible(rows, today, today, now)
        suppressed, by_name, by_head = defaultdict(list), defaultdict(list), defaultdict(list)
        for edge, targets in _cuts(started).items():
            for old in targets:
                suppressed[old].append(edge)
        for row in heads:
            by_head[_key(row)].append(row)
        for row in live:
            for name in {row["subject"], *row["aliases"]}:
                by_name[row["domain"], name, row["field"]].append(row)
        affected = []
        started_keys = {_key(row) for row in started}
        for key, group in sorted(groups.items()):
            damaged = [r["id"] for r in group if r["id"] in bad or not r["anchors"]]
            if not damaged:
                continue
            # Include other live owners of this name when checking identity collisions.
            matches = by_name[key]
            visible = (group if key in started_keys else [], by_head[key], matches)
            result = self._answer(*key, visible, today, today, today, checked)
            affected.append(dict(domain=key[0], subject=key[1], field=key[2], event_ids=damaged,
                                 live_ids=[r["id"] for r in matches if r["id"] in damaged],
                                 status=result["status"], reason=result["reason"],
                                 evidence_ids=result["evidence_ids"]))
        return dict(count=len(affected), affected=affected, stale_ids=sorted(bad),
                    stale_sources=bad, unanchored_ids=missing, total=len(rows), checked_on=today,
                    superseded_by=dict(suppressed),
                    expired_ids=[r["id"] for r in heads if r["valid_to"] and r["valid_to"] <= today],
                    retraction_ids=[r["id"] for r in live if r["status"] == "retracted"])
