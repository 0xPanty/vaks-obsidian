"""Offline story replay. Run with .venv/bin/python -B tools/life_demo.py."""
from __future__ import annotations

import argparse
from datetime import datetime
from functools import partial
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vaks import policy, portable, timeline, workspace
from vaks.common import IntegrityError, canonical, digest, write_json
from vaks.feedback import Feedback
from vaks.indexing import index
from vaks.workspace import Workspace, state

ZONE = ZoneInfo("Asia/Shanghai")
A, B = "天文社", "戏剧社"
SUBJECT, ABBR, FIELD = "星灯之夜", "SLN", "集合地点"
QUESTION = "星灯之夜现在的集合地点在哪？"
SPACE = "虚构社团演练"
OUT = ROOT / "results" / "life_demo.json"


class Clock(datetime):
    """Only the calendar and age of preferences are simulated. No system clock changes."""
    instant = None

    @classmethod
    def set(cls, day, t="09:00:00"):
        when = datetime.fromisoformat(day + "T" + t).replace(tzinfo=ZONE)
        if cls.instant and cls.instant > when:
            raise ValueError("Simulated dates must advance")
        cls.instant = when

    @classmethod
    def now(cls, tz=None):
        return cls.instant.astimezone(tz) if tz else cls.instant.replace(tzinfo=None)

    @classmethod
    def timestamp_now(cls):
        return cls.instant.timestamp()


def today():
    return Clock.instant.date().isoformat()


def stamp():
    return Clock.instant.isoformat()


class Demo:
    def __init__(self, tmp):
        self.tmp = tmp
        self.source = tmp / "笔记"
        self.run = tmp / "本地索引"
        self.notes, self.events, self.marks = {}, {}, {}
        self.actions, self.cases = [], []

    def record(self, key, kind, query, expected, actual, *, hits=(), **more):
        if any(c["case"] == key for c in self.cases):
            raise ValueError(key)
        self.cases.append(dict(case=key, at=stamp(), kind=kind, question=query,
                               expected=expected, actual=actual, passed=expected == actual,
                               hits=hits, **more))

    def open(self, *, write=False):
        return Workspace.open(run=self.run, semantic="off", read_only=not write)

    def sync(self):
        info = index(self.source, self.run, space=SPACE, frozen=False, semantic=False)["sync"]
        self.actions.append(dict(at=stamp(), operation="index", generation=info["generation"],
                                 documents=info["documents"], changes=info["changes"]))

    def add(self, key, domain, text, value, *, subject=SUBJECT, field=FIELD, first=None,
            end=None, recorded=None, status="confirmed", replaces=(), alias=True,
            role="original", expires_in_file=False):
        # Each fact gets a separate immutable note. No explicit file identifier.
        event = dict(id=key, domain=domain, subject=subject, field=field, value=value,
                     valid_from=first or today(), valid_to=end, recorded_at=recorded or today(),
                     status=status, role=role, supersedes=list(replaces),
                     aliases=[ABBR] if alias else [])
        if text:
            path = f"{domain}/{key} 集合通知.md"
            raw = ["---", "domain: " + domain]
            if expires_in_file:
                raw.append(f'valid_to: "{end}"')
            raw.extend(["---", "# " + subject, text])
            md = "\n".join(raw) + "\n"
            target = self.source / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_text(md, encoding="utf-8")
            self.sync()
            self.notes[key] = dict(path=path, markdown=md, line=len(raw), text=text, domain=domain)
        with self.open(write=True) as ws, state(self.run, ws.snapshot, write=True) as (_, history):
            if text:
                note = next(n for n in ws.snapshot.notes.values() if n.path == path)
                event["anchors"] = [note.anchor(len(raw), len(raw))]
                self.notes[key]["doc_id"] = note.doc_id
            else:
                event["anchors"] = []
            if history.add([event])["added"] != 1:
                raise ValueError("Expected a new event")
            self.events[key] = event
        self.actions.append(dict(at=stamp(), operation="add", event=key))

    def evidence(self, rows):
        """Compare each excerpt with the hand-written fixture, independent of Snapshot.verify."""
        sources = {item["doc_id"]: (name, item) for name, item in self.notes.items()}
        result = []
        for hit in rows:
            key, item = sources[hit["doc_id"]]
            a, b = hit["start"], hit["end"]
            lines = item["markdown"].splitlines()
            exact = (1 <= a <= b <= len(lines) and hit["text"] == "\n".join(lines[a-1:b])
                     and hit["relative_path"] == item["path"]
                     and hit.get("event_id", key) == key)
            result.append(dict(source=key, path=hit["relative_path"], start=a, end=b,
                               text=hit["text"], exact=exact, marks=hit.get("memory_ids", [])))
        return result

    def ask(self, key, domain, status, reason, value=None, sources=(), *, subject=SUBJECT,
            field=FIELD, effective=None, known=None, late=(), stale=(), unanchored=()):
        args = dict(domain=domain, subject=subject, field=field)
        if effective:
            args["effective_on"] = effective
        if known:
            args["known_on"] = known
        with self.open() as ws:
            r = ws.invoke("timeline", args)
        hits = self.evidence(r["hits"])
        expected = dict(status=status, reason=reason, value=value, evidence=list(sources),
                        late=list(late), stale=list(stale), unanchored=list(unanchored),
                        effective_on=effective or today(), known_on=known or today(),
                        timezone=ZONE.key, exact_lines=True)
        actual = dict(status=r["status"], reason=r["reason"], value=r["value"],
                      evidence=r["evidence_ids"], late=r["late_ids"], stale=r["stale_ids"],
                      unanchored=r["unanchored_ids"], effective_on=r["effective_on"],
                      known_on=r["known_on"], timezone=r["timezone"],
                      exact_lines=([h["source"] for h in hits] == list(sources) and all(
                          h["exact"] and h["text"] == self.notes[h["source"]]["text"] and
                          h["start"] == h["end"] == self.notes[h["source"]]["line"] for h in hits)))
        query = (f"{domain}的{subject}，按{known or today()}前（含当天）登记的资料，"
                 f"{effective or today()}的{field}是什么？")
        self.record(key, "timeline", query, expected, actual, hits=hits, args=args, answer=r["answer"])

    def search(self, key, domain, *, prefer=None, require=None, forbidden=(), mark=None,
               ttl=None, memory=True, guard=False):
        args = dict(domain=domain, mode="current", method="fast", question=QUESTION,
                    use_memory=memory)
        with self.open(write=bool(mark)) as ws:
            out = ws.invoke("search", args)
            hits = self.evidence(out["hits"])
            info = out["diagnostics"]
            memory_rows = info["memory"]
            marked_ids = [self.marks[prefer]["id"]] if prefer else []
            expected = dict(memory_ids=marked_ids, shown_ids=marked_ids,
                            state=("off" if not memory else "applied" if prefer else "unmatched"),
                            exact_in_domain=True, required_shown=True, forbidden_shown=[])
            actual = dict(memory_ids=[r["id"] for r in memory_rows],
                          shown_ids=sorted({i for h in hits for i in h["marks"]}),
                          state=info["memory_state"],
                          exact_in_domain=all(h["exact"] and self.notes[h["source"]]["domain"] == domain
                                              for h in hits),
                          required_shown=not require or any(h["source"] == require and
                              self.notes[require]["text"] in h["text"] for h in hits),
                          forbidden_shown=[h["source"] for h in hits if h["source"] in forbidden])
            self.record(key, "safety_probe" if guard else "search", QUESTION, expected, actual,
                        args=args, hits=hits, expected_mark=prefer, required=require, forbidden=forbidden,
                        memory=memory_rows, excluded=info["excluded_by_time"], warnings=out["warnings"])
            if mark:
                line = self.notes[mark]["line"]
                doc = self.notes[mark]["doc_id"]
                if not any(h["doc_id"] == doc and h["start"] <= line <= h["end"] for h in out["hits"]):
                    # Preserve the miss above. Manually open the known notice solely to make
                    # an explicit preference; never give a document ID to the scored search.
                    out = ws.invoke("search", {**args, "restrict_to": [doc]})
                    self.actions.append(dict(at=stamp(), operation="manual_lookup", source=mark,
                                             after=key, hits=self.evidence(out["hits"])))
                hit = next(h for h in out["hits"] if h["doc_id"] == doc and h["start"] <= line <= h["end"])
                self.marks[mark] = ws.invoke("mark", dict(packet_id=out["packet_id"], confirmed=True,
                    sources=[dict(ref=hit["ref"], start=line, end=line)], kind="prefer", ttl_days=ttl))
                self.actions.append(dict(at=stamp(), operation="mark", source=mark, ttl_days=ttl,
                                         id=self.marks[mark]["id"]))

    def revoke(self, name):
        prior = self.marks[name]
        with self.open(write=True) as ws:
            row = ws.invoke("revoke", dict(id=prior["id"], revision=prior["revision"], confirmed=True))
        self.actions.append(dict(at=stamp(), operation="revoke", source=name, result=row))

    def mark_status(self, key, active, pending, revoked):
        with self.open(write=True) as ws:
            rows = ws.invoke("marks", {})
        names = {v["id"]: k for k, v in self.marks.items()}
        if not isinstance(rows["titles"], dict) or not all(isinstance(t, str) for t in rows["titles"].values()):
            raise ValueError("expected title lookup")
        actual = {k: sorted(names[r["id"]] for r in rows[k]) for k in ("active", "pending", "revoked")}
        expected = dict(active=sorted(active), pending=sorted(pending), revoked=sorted(revoked))
        self.record(key, "marks", "哪些位置仍有效、哪些待核、哪些已撤销？", expected, actual,
                    pending_reasons={names[r["id"]]: r["reason"] for r in rows["pending"]})

    def move(self):
        item = self.notes["B0"]
        before = item["path"]
        after = "戏剧社/归档/搬家后保留的通知.md"
        dest = self.source / after
        dest.parent.mkdir()
        (self.source / before).rename(dest)
        item["path"] = after
        self.actions.append(dict(at=stamp(), operation="move", source="B0", old=before, new=after))
        self.sync()
        with self.open() as ws:
            moved = next(n for n in ws.snapshot.notes.values() if n.path == after)
        self.record("M01", "transfer", "无固定编号的原件只改路径，身份是否沿用？",
                    item["doc_id"], moved.doc_id)

    def transfer(self):
        bundle, restored = self.tmp / "搬家包", self.tmp / "新电脑"
        with self.open() as ws, state(self.run, ws.snapshot) as (fb, history):
            before = (history.export(), fb.export())
            snapshot = ws.snapshot.fingerprint
        a = portable.backup(self.run, bundle)
        # Remove access to the old paths before restoring to a new directory.
        self.source.rename(self.tmp / "断开的笔记")
        self.run.rename(self.tmp / "断开的索引")
        b = portable.restore(bundle, restored)
        self.run = restored / "run"
        with self.open() as ws, state(self.run, ws.snapshot) as (fb, history):
            after = (history.export(), fb.export())
            health = ws.invoke("health", {})
        expected = dict(documents=len(self.notes), events=len(self.events), marks=len(self.marks),
                        revoked=1, same_state=True, same_package=True, same_snapshot=True,
                        timezone=ZONE.key)
        actual = dict(documents=health["documents"], events=b["events"], marks=b["marks"],
                      revoked=b["revoked"], same_state=before == after, same_package=a == b,
                      same_snapshot=snapshot == b["snapshot"] == health["snapshot"],
                      timezone=b["timezone"])
        self.record("M02", "transfer", "旧目录不可用时，新目录能否保留笔记、登记及标记？",
                    expected, actual, notice=b["notice"], snapshot=snapshot)


def replay(d):
    """Expected values, supporting IDs and dates are written out by hand for each check."""
    def confirmed(case, domain, value, event, **dates):
        d.ask(case, domain, "confirmed", "supported", value, [event], **dates)

    Clock.set("2023-09-01")
    d.add("A0", A, "天文社星灯之夜（SLN）从 2023-09-01 起，集合地点为北观星台。", "北观星台")
    d.add("B0", B, "戏剧社星灯之夜（SLN）从 2023-09-01 起，集合地点为三号排练厅。", "三号排练厅")
    confirmed("T01", A, "北观星台", "A0")
    confirmed("T02", B, "三号排练厅", "B0", subject=ABBR)
    d.search("S01", A, require="A0", mark="A0", ttl=30)
    d.search("S02", B, require="B0", mark="B0", ttl=730)
    d.search("S03", A, require="A0", prefer="A0")
    d.search("S04", A, require="A0", memory=False)
    d.search("S05", B, require="B0", prefer="B0")

    Clock.set("2023-10-01", "08:59:59")
    d.search("S06", A, require="A0", prefer="A0")
    Clock.set("2023-10-01")
    d.search("S07", A, require="A0")
    d.mark_status("F01", ["B0"], ["A0"], [])
    Clock.set("2023-10-02")
    d.move()
    confirmed("T03", B, "三号排练厅", "B0")
    d.search("S08", B, require="B0", prefer="B0")

    Clock.set("2023-11-30", "23:59:59")
    confirmed("T04", A, "北观星台", "A0", effective="2023-11-15")
    Clock.set("2023-12-01", "00:05:00")
    d.add("A1", A, "更正天文社星灯之夜（SLN）原通知。自 2023-11-01 起，集合地点改为南草坪。",
          "南草坪", first="2023-11-01", recorded="2023-11-30T16:05:00Z", replaces=["A0"])
    confirmed("T05", A, "北观星台", "A0", effective="2023-11-15", known="2023-11-30")
    confirmed("T06", A, "南草坪", "A1", effective="2023-11-15", known="2023-12-01", late=["A1"])
    confirmed("T07", A, "北观星台", "A0", effective="2023-10-31")
    confirmed("T08", A, "南草坪", "A1", effective="2023-11-01", late=["A1"], subject=ABBR)

    Clock.set("2024-01-02")
    d.add("A2", A, "天文社星灯之夜（SLN）场务通知，2024-01-02 起集合地点为西穹顶。", "西穹顶")
    d.ask("T09", A, "conflict", "disagreement", sources=["A1", "A2"])
    # Missing one side cannot make the other side right. Restore the original bytes afterwards.
    source = d.source / d.notes["A2"]["path"]
    source.unlink()
    d.actions.append(dict(at=stamp(), operation="remove_before_sync", source="A2"))
    d.ask("T10", A, "pending", "stale", stale=["A2"])
    try:
        portable.backup(d.run, d.tmp / "不完整备份")
        blocked = False
    except IntegrityError:
        blocked = True
    d.record("M03", "transfer", "丢了一份有争议的通知，能否挡住不完整备份？", True, blocked)
    source.write_text(d.notes["A2"]["markdown"], encoding="utf-8")
    d.actions.append(dict(at=stamp(), operation="restore_original_bytes", source="A2"))
    d.ask("T11", A, "conflict", "disagreement", sources=["A1", "A2"])

    Clock.set("2024-01-15")
    d.add("A3", A, "天文社星灯之夜（SLN）自 2024-01-15 起，集合地点统一为东露台，替代南草坪和西穹顶两份通知。",
          "东露台", replaces=["A1", "A2"])
    confirmed("T12", A, "东露台", "A3", subject=ABBR)
    Clock.set("2024-01-20")
    d.add("K1", A, "天文社星灯之夜亲子场也简称 SLN，1 月 20 日至 31 日在绘星室集合。",
          "绘星室", subject="星灯之夜亲子场", end="2024-02-01", expires_in_file=True)
    d.ask("T13", A, "conflict", "ambiguous", subject=ABBR)
    confirmed("T14", A, "东露台", "A3")
    confirmed("T15", B, "三号排练厅", "B0", subject=ABBR)
    Clock.set("2024-02-01")
    confirmed("T16", A, "东露台", "A3", subject=ABBR)
    d.ask("T17", A, "unknown", "expired", subject="星灯之夜亲子场")
    d.search("S09", A, require="A3", mark="A3", ttl=365, forbidden=["K1"])

    Clock.set("2024-02-29")
    d.search("S10", A, require="A3", prefer="A3")
    file = d.source / d.notes["A3"]["path"]
    file.write_text(d.notes["A3"]["markdown"] + "\n校对中。\n", encoding="utf-8")
    d.actions.append(dict(at=stamp(), operation="append_before_sync", source="A3", text="\n校对中。\n"))
    d.ask("T18", A, "pending", "stale", stale=["A3"])
    d.search("S11", A, forbidden=["A3"])
    file.write_text(d.notes["A3"]["markdown"], encoding="utf-8")
    d.actions.append(dict(at=stamp(), operation="restore_original_bytes", source="A3"))
    d.search("S12", A, require="A3", prefer="A3")

    Clock.set("2024-03-01")
    d.add("A4", A, "天文社撤回星灯之夜（SLN）东露台集合通知，2024-03-01 起不再适用，地点另定。",
          None, status="retracted", replaces=["A3"])
    d.ask("T19", A, "retracted", "withdrawn", sources=["A4"])
    confirmed("T20", A, "东露台", "A3", effective="2024-02-29")
    # Deliberately stricter than the location-only API. Do not hide a remaining boost.
    d.search("P01", A, guard=True)
    d.revoke("A3")  # Independently test a still-live mark, far from its TTL.
    d.search("S13", A)
    d.mark_status("F02", ["B0"], ["A0"], ["A3"])
    Clock.set("2024-03-02")
    d.search("S14", A)
    d.ask("T21", A, "retracted", "withdrawn", sources=["A4"])

    Clock.set("2024-03-08")
    d.add("U1", A, None, "已核验", field="入场核验", role="user", status="pending", alias=False)
    d.ask("T22", A, "pending", "unverified", field="入场核验", unanchored=["U1"])
    Clock.set("2024-03-25")
    d.add("R1", A, "天文社星灯之夜 2024-03-08 入场回执，验票结果为已核验。", "已核验",
          field="入场核验", first="2024-03-08", replaces=["U1"], alias=False)
    d.ask("T23", A, "pending", "unverified", field="入场核验", effective="2024-03-08",
          known="2024-03-24", unanchored=["U1"])
    confirmed("T24", A, "已核验", "R1", field="入场核验", effective="2024-03-08", late=["R1"])

    Clock.set("2024-04-01")
    d.add("A5", A, "天文社星灯之夜（SLN）接续撤回通知，2024-04-02 至 12 月 31 日集合地点为月影园。",
          "月影园", first="2024-04-02", end="2025-01-01", expires_in_file=True, replaces=["A4"])
    d.ask("T25", A, "retracted", "withdrawn", sources=["A4"])
    d.ask("T26", A, "pending", "scheduled", effective="2024-04-02", sources=["A5"])
    Clock.set("2024-04-02")
    confirmed("T27", A, "月影园", "A5")
    d.search("S15", A, require="A5", mark="A5", ttl=365)
    Clock.set("2024-12-31")
    confirmed("T28", A, "月影园", "A5", subject=ABBR)
    d.search("S16", A, require="A5", prefer="A5")

    Clock.set("2025-01-01")
    d.ask("T29", A, "unknown", "expired")
    d.mark_status("F03", ["A5", "B0"], ["A0"], ["A3"])
    d.search("S17", A, forbidden=["A5", "K1"])
    d.transfer()
    d.ask("T30", A, "unknown", "expired")
    confirmed("T31", A, "南草坪", "A1", effective="2023-11-15", known="2023-12-01", late=["A1"])
    d.ask("T32", A, "retracted", "withdrawn", effective="2024-03-01", sources=["A4"])
    confirmed("T33", B, "三号排练厅", "B0", subject=ABBR)
    d.mark_status("F04", ["A5", "B0"], ["A0"], ["A3"])
    d.search("S18", A, forbidden=["A5", "K1"])
    d.search("S19", B, prefer="B0", require="B0")

    Clock.set("2025-06-01")
    d.mark_status("F05", ["B0"], ["A0", "A5"], ["A3"])
    d.search("S20", A, forbidden=["A5", "K1"])
    d.search("S21", B, prefer="B0", require="B0")
    confirmed("T34", B, "三号排练厅", "B0")
    d.ask("T35", A, "unknown", "expired", subject=ABBR)


def reductions(tmp):
    """Two stand-alone two-note reproductions. Excluded from the main case counts."""
    out = {}
    for trace in ("S09", "P01"):
        Clock.instant = None
        d = Demo(tmp / trace)
        if trace == "S09":
            Clock.set("2023-09-01")
            d.add("A0", A, "天文社星灯之夜（SLN）从 2023-09-01 起，集合地点为北观星台。", "北观星台")
            Clock.set("2024-01-15")
            d.add("A3", A, "天文社星灯之夜（SLN）自 2024-01-15 起，集合地点统一为东露台，替代旧通知中的北观星台。",
                  "东露台", replaces=["A0"])
            d.ask("地点更正", A, "confirmed", "supported", "东露台", ["A3"])
            d.search("重问地点", A, require="A3")
        else:
            Clock.set("2024-01-15")
            d.add("A3", A, "天文社星灯之夜（SLN）自 2024-01-15 起，集合地点为东露台。", "东露台")
            d.search("标记前", A, require="A3", mark="A3", ttl=365)
            d.search("标记后", A, require="A3", prefer="A3")
            Clock.set("2024-03-01")
            d.add("A4", A, "天文社撤回星灯之夜（SLN）东露台集合通知，2024-03-01 起不再适用，地点另定。",
                  None, status="retracted", replaces=["A3"])
            d.ask("撤回后登记", A, "retracted", "withdrawn", sources=["A4"])
            d.search("撤回后搜索", A, guard=True)
            d.revoke("A3")
            d.search("撤销偏好后", A)
        out[trace] = dict(fixtures=d.notes, events=d.events, actions=d.actions, cases=d.cases)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="No output file. Exit 1 if any case misses.")
    args = parser.parse_args()
    Clock.instant = None
    with TemporaryDirectory(prefix="vaks-life-") as tmp, \
            patch.object(timeline, "datetime", Clock), patch.object(policy, "datetime", Clock), \
            patch.object(workspace, "Feedback", partial(Feedback, clock=Clock.timestamp_now)):
        demo = Demo(Path(tmp).resolve())
        replay(demo)
        examples = reductions(Path(tmp).resolve() / "两份通知")
    if Path(tmp).exists():
        raise RuntimeError("Temporary folder still present")
    summary = {}
    for kind in sorted({c["kind"] for c in demo.cases}):
        group = [c for c in demo.cases if c["kind"] == kind]
        summary[kind] = dict(passed=sum(c["passed"] for c in group), total=len(group),
                             missed=[c["case"] for c in group if not c["passed"]])
    obj = dict(schema="life-demo.1", synthetic=True, durable_test=False, timezone=ZONE.key,
               simulated_start=demo.cases[0]["at"], simulated_end=demo.cases[-1]["at"],
               days=(datetime.fromisoformat(demo.cases[-1]["at"]) -
                     datetime.fromisoformat(demo.cases[0]["at"])).days,
               retrieval="Workspace fast, semantic off, current, domain explicit",
               temporary_folder_removed=True, summary=summary, fixtures=demo.notes,
               events=demo.events, actions=demo.actions, cases=demo.cases,
               separate_reproductions=examples)
    obj["replay_sha256"] = digest(canonical(obj))
    obj["source_sha256"] = {str(p.relative_to(ROOT)): digest(p.read_bytes())
                            for p in [Path(__file__).resolve(), *sorted((ROOT / "vaks").glob("*.py"))]}
    if not args.check:
        write_json(OUT, obj)
    print(json.dumps(summary, ensure_ascii=False))
    print("simulated days:", obj["days"], "content sha256:", obj["replay_sha256"])
    for case in demo.cases:
        if not case["passed"]:
            print(case["case"], case["expected"], case["actual"], [h["source"] for h in case["hits"]])
        if case["case"] in ("S13", "S17", "S18", "S20"):
            print(case["case"], [h["source"] for h in case["hits"]])
    for name, example in examples.items():
        print("two-note", name, [(c["case"], c["passed"], [h["source"] for h in c["hits"]])
                                 for c in example["cases"]])
    return int(args.check and any(v["missed"] for v in summary.values()))


if __name__ == "__main__":
    raise SystemExit(main())
