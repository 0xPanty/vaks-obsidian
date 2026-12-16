"""Offline continuity checks with throwaway synthetic Markdown and isolated indexes.

Run: .venv/bin/python -B tools/continuity_probe.py
Only stdout is persistent. No existing catalogue, notes, or personal records are read.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from vaks.common import IntegrityError, digest, open_db
from vaks.feedback import DAY, Feedback, MAX_CANDIDATES
from vaks.indexing import index
from vaks.portable import backup, restore
from vaks.vault import Catalog
from vaks.workspace import Workspace, state

SPACE = "Garden-continuity"
KEY = dict(domain=SPACE, subject="合成花园", field="集合地点")
QUESTION = "合成花园集合地点在哪儿"
SCENARIOS = ("clean","rename","unsynced","edit","removed","replaced","stale_retraction",
             "mark_only","expired_mark","revoked_mark","mixed_mark","move_edit","stable_move_edit",
             "same_doc","two_old_versions")
HISTORICAL = dict(known_on="2023-02-10", effective_on="2023-02-10")


def sync(folder, run):
    return index(folder, run, space=SPACE, frozen=False, semantic=False)["sync"]["counts"]


def sources(snapshot, relative_path):
    note = next(n for n in snapshot.notes.values() if n.path == relative_path)
    return note.anchor(note.front_end + 1, note.front_end + 1)


def event(anchor, name="e-old", value="东厅", change=False):
    day = "2023-03-01" if change else "2023-02-01"
    return dict(**KEY, id=name, value=value, role="original",
                status="retracted" if value is None else "confirmed",
                valid_from=day, recorded_at=day, anchors=[anchor],
                supersedes=["e-old"] if change else [])


def overview(run):
    """Compare complete exports and current applicability, not just row counts."""
    with Workspace.open(run, semantic="off") as ws:
        with state(run, ws.snapshot) as (fb, history):
            events = history.export()
            marks = fb.export()
            report = dict(status={k: len(v) for k,v in fb.status().items()},
                          recalled=len(fb.recall(QUESTION, domain=SPACE)),
                          now=history.ask(**KEY), then=history.ask(**KEY, **HISTORICAL),
                          impact=history.impact())
        reduced = {key:{k:report[key][k] for k in ("status","value","stale_ids","evidence_ids")}
                   for key in ("now","then")}
        reduced.update(snapshot=ws.snapshot.fingerprint,
                       events=len(events), marks=report["status"], recalled=report["recalled"],
                       impact=report["impact"]["stale_ids"],
                       retractions=report["impact"]["retraction_ids"])
        return reduced, (events, marks, report)


def revisions(run, position):
    """Read only this probe's synthetic catalogue. Check a historical proof is available."""
    with closing(open_db(run / "catalog.sqlite", readonly=True)) as db:
        rows = Catalog(db, readonly=True).history(position["doc_id"])
        raw = db.execute("SELECT data, bytes FROM revision WHERE content_hash=?",
                         (position["source_sha256"],)).fetchone()
    if raw:
        body = zlib.decompress(raw[0])
        excerpt = "\n".join(body.decode().splitlines()[position["start"]-1:position["end"]])
    return dict(actions=[v["action"] for v in rows],
                source_available=bool(raw and len(body)==raw[1] and digest(body)==position["source_sha256"]
                         and digest(excerpt)==position["excerpt_sha256"]
                         and any(v["content_hash"]==position["source_sha256"] for v in rows)))


def experiment(root, scenario, backup_options=None, *, save=backup, load=restore):
    folder, run = root / "garden", root / "index"
    folder.mkdir(parents=True)
    old, change = folder / "notice.md", folder / "change.md"
    header = "---\nvaks_id: firm-notice\n---\n" if scenario=="stable_move_edit" else ""
    old.write_text(header+"合成花园集合地点为东厅。\n", encoding="utf8")
    change.write_text("合成花园已撤回集合地点通知。\n" if scenario=="stale_retraction"
                      else "合成花园集合地点改为南厅。\n", encoding="utf8")
    sync(folder, run)
    marks_only = scenario in {"mark_only","expired_mark","revoked_mark","mixed_mark"}
    with Workspace.open(run, semantic="off") as ws:
        pos = sources(ws.snapshot, old.name)
        other = sources(ws.snapshot, change.name)
        with state(run, ws.snapshot, write=True) as (fb, timeline):
            if not marks_only:
                timeline.add([event(pos)])
            if scenario in {"stale_retraction","replaced"}:
                timeline.add([event(other,"e-new",None if scenario=="stale_retraction"
                                    else "南厅",change=True)])
            if marks_only or scenario in {"clean","rename","stable_move_edit","unsynced"}:
                ttl = 1 if scenario=="expired_mark" else None
                if ttl:
                    fb = Feedback(fb.db,ws.snapshot,clock=lambda:time.time()-2*DAY)
                mark = fb.remember(QUESTION,[pos,other] if scenario=="mixed_mark" else [pos],
                                   domain=SPACE,confirmed=True,ttl_days=ttl)
                if scenario=="revoked_mark":
                    fb.revoke(mark["id"],expected_revision=mark["revision"])
    if scenario in {"rename","move_edit","stable_move_edit"}:
        (folder / "archive").mkdir()
        old = old.rename(folder / "archive" / "moved.md")
    if scenario=="stale_retraction":
        change.write_text("合成花园尚未安排下次活动。\n", encoding="utf8")
    elif scenario=="removed":
        old.unlink()
    elif scenario not in {"clean","rename"}:
        with old.open("a",encoding="utf8") as file:
            file.write("另记，盆栽存放在窗台。\n")
    counts = sync(folder, run) if scenario!="unsynced" else None
    extra_syncs = []
    if scenario in {"same_doc","two_old_versions"}:
        old.write_text("合成花园集合地点改为南厅。\n",encoding="utf8")
        extra_syncs.append(sync(folder,run))
        with Workspace.open(run, semantic="off") as ws:
            with state(run,ws.snapshot,write=True) as (_,history):
                history.add([event(sources(ws.snapshot,old.name),"e-new","南厅",change=True)])
        if scenario=="two_old_versions":
            old.write_text("合成花园集合时间尚未决定。\n",encoding="utf8")
            extra_syncs.append(sync(folder,run))
    before, full = overview(run)
    tracked = other if scenario=="stale_retraction" else pos
    result = dict(case=scenario, sync=counts, before=before,
                  source_proof=revisions(run, tracked))
    if extra_syncs:
        result["more_syncs"] = extra_syncs
    for j in range(2):
        bundle, target = root/f"backup{j}", root/f"target{j}"
        try:
            status = save(run,bundle,**(backup_options or {}))
        except IntegrityError as exc:
            result.update(stop="backup", reason=str(exc), round=j+1,
                          rollback=not bundle.exists() and not target.exists())
            break
        try:
            restored = load(bundle,target)
        except IntegrityError as exc:
            result.update(stop="restore", reason=str(exc), round=j+1, rollback=not target.exists())
            break
        run = target / "run"
        after, exported = overview(run)
        result.setdefault("rounds",[]).append(
            dict(schema=status.get("schema"), same_summary=status==restored,
                 same_exports_and_answers=full==exported, same_status=before==after,
                 source_proof=revisions(run,tracked)))
        if before!=after or full!=exported:
            result["after"] = after
            break
    return result


def repeated_marks(root):
    """After many confirmed revisions, does a freshly checked location still work?"""
    folder, run = root / "garden",root / "index"
    folder.mkdir(parents=True)
    result=[]
    with closing(open_db(run/"catalog.sqlite")) as db:
        catalog=Catalog(db)
        for n in range(1,MAX_CANDIDATES+3):
            (folder/"log.md").write_text(f"合成花园集合地点为东厅。\n登记批次 {n}。\n",encoding="utf8")
            catalog.sync(folder,space=SPACE)
            snap=catalog.load()
            with state(run,snap,write=True) as (fb,_):
                last=fb.remember(QUESTION,[sources(snap,"log.md")],domain=SPACE,confirmed=True)
                if n>=MAX_CANDIDATES-1:
                    valid=fb.status()
                    found=fb.recall(QUESTION,domain=SPACE)
                    result.append(dict(revisions=n, active=len(valid["active"]),
                                       pending=len(valid["pending"]),
                                       last_recalled=any(r["id"]==last["id"] for r in found)))
    return result


def main():
    files=["portable","vault","timeline","feedback","workspace","indexing"]
    order=SCENARIOS
    with tempfile.TemporaryDirectory(prefix="continuity-") as temp:
        base=Path(temp)
        hashes={n:hashlib.sha256((ROOT/"vaks"/(n+".py")).read_bytes()).hexdigest() for n in files}
        out=dict(modules=hashes, synthetic_only=True,
                 cases=[experiment(base / name,name) for name in order],
                 repeated_marks=repeated_marks(base / "repeated"))
        print(json.dumps(out,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
