"""First-batch, open-book ceiling for the Workspace suggestion -> explicit mark flow.

Run from the project root with .venv/bin/python -B -m tools.confirmed_transfer
Only the initial 40 gold-backed preferences are installed directly, as in
study/transfer.py. Every subsequent read, confirmation and revocation uses invoke.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time

from study.score import indexed, one, paired, source_lines, verify_gold
from vaks.common import (DEFAULT_DATA, DEFAULT_RUN, ROOT, VAULT_TZ, IntegrityError,
                         atomic_write, canonical, digest, read_json, span, write_json)
from vaks.search import Engine
from vaks.workspace import Workspace, state

OUT = ROOT / "results/followup/confirmation"
GOLD = ROOT / "study/unseen/gold.json"
QUESTIONS = ROOT / "study/unseen/queries.json"
VARIANTS = ROOT / "study/rewrites/variants.json"
TRIALS = ("near", "far", "different")


def timestamp():
    return datetime.now(VAULT_TZ).isoformat(timespec="seconds")


def sha(path):
    return digest(path.read_bytes())


def sources():
    paths = [Path(__file__).resolve(), ROOT / "study/score.py", ROOT / "settings.json",
             GOLD, QUESTIONS, VARIANTS, DEFAULT_DATA / "manifest.json"]
    paths += sorted((ROOT / "vaks").glob("*.py"))
    return {str(p.relative_to(ROOT)): sha(p) for p in paths}


def backup(source, target):
    # An immutable URI also prevents SQLite creating or touching the source -shm.
    # Use only a checkpointed database. The input snapshot must be static.
    wal = Path(str(source) + "-wal")
    def fingerprint():
        if source.is_symlink() or (wal.exists() and wal.stat().st_size):
            raise RuntimeError("Need a stationary, checkpointed source: " + source.name)
        return sha(source)
    before = fingerprint()
    if target.exists():
        raise FileExistsError(target)
    uri = source.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        assert dst.execute("PRAGMA quick_check").fetchone() == ("ok",)
    assert fingerprint() == before
    return before


def corpus(run):
    hashes = {name: backup(DEFAULT_RUN / name, run / name)
              for name in ("catalog.sqlite", "vectors.sqlite")}
    with closing(sqlite3.connect((run / "catalog.sqlite").as_uri() + "?mode=ro", uri=True)) as cat:
        settings = dict(cat.execute("SELECT key,value FROM settings"))
        assert settings["root"] == str(DEFAULT_DATA.resolve())
        assert settings["space"] == "PPRG-test" and settings["source_kind"] == "frozen"
    sparse = "sparse.npz"
    shutil.copyfile(DEFAULT_RUN / sparse, run / sparse)
    hashes[sparse] = sha(run / sparse)
    assert hashes[sparse] == sha(DEFAULT_RUN / sparse)
    return Engine.load(run, semantic="required"), hashes


def positions(rows):
    return [(r["doc_id"], r["start"], r["end"]) for r in rows]


def seed(run, engine, gold, questions):
    snapshot = engine.snapshot
    bindings = {}
    with state(run, snapshot, write=True) as (fb, _):
        assert not fb.status()["active"]
        for key, task in gold.items():
            targets = [alts[0] for alts in task["evidence_groups"]]
            anchors = [snapshot.notes[d].anchor(a, b) for d, a, b in positions(targets)]
            assert [r["excerpt_sha256"] for r in anchors] == [t["span_sha256"] for t in targets]
            row = fb.remember(questions[key]["question"], anchors, domain=snapshot.space,
                              confirmed=True, ttl_days=365)
            bindings[row["id"]] = key
        assert len(bindings) == len(gold) == 40
    return bindings


def lookup(ws, question, enabled):
    result = ws.invoke("search", {"question": question, "method": "standard", "use_memory": enabled})
    d = result["diagnostics"]
    assert result["profile"] == "raw" and d["semantic"] and not d["rerank"]
    assert d["assistance"]["source"] == "off" and not d["assistance"]["attempted"]
    assert not result["query_key"] and not d["changed_files"]
    return result


def measure(result, task, docs, ids, score=True):
    # Validate text, digests, non-overlap and budget even for the ungraded controls.
    # Never score a different question against the originating reference.
    checked = one(task if score else dict(task, evidence_groups=[]), result, docs)
    diag = result["diagnostics"]
    row = dict(hits_id=digest(canonical(positions(result["hits"]))),
               memory_state=diag["memory_state"],
               suggested=[ids[r["id"]] for r in diag.get("suggested_marks", [])],
               applied=[ids[r["id"]] for r in diag["memory"]],
               in_results=[ids[r["id"]] for r in diag["memory"] if r["in_results"]])
    if score:
        row.update(full=checked["evidence_complete"], any_group=checked["evidence_any"],
                   files=checked["doc_top5_all"], groups_found=checked["evidence_groups"],
                   groups=checked["groups"])
    return row


def review(ws, packet, candidate, key, kind, task, docs, seeds):
    """An ideal reviewer may accept only a complete, verified same-question suggestion."""
    prior = seeds[candidate["id"]]
    out = ws.invoke("suggestion", dict(packet_id=packet["packet_id"], id=candidate["id"],
                                       revision=candidate["revision"]))
    assert out["method"] == "suggestion" and out["question"] == packet["question"]
    hits = out["hits"]
    assert positions(hits) == positions(candidate["positions"])
    for h in hits:
        record, lines = docs[h["doc_id"]]
        assert record["source_sha256"] == h["source_sha256"]
        assert span(lines, h["start"], h["end"]) == h["text"]
        assert h["excerpt_sha256"] == digest(h["text"])
    targets = [alts[0] for alts in task["evidence_groups"]]
    exact = (positions(hits) == positions(targets)
             and [h["excerpt_sha256"] for h in hits] == [t["span_sha256"] for t in targets])
    reason = ("changed_condition" if kind == "different" else "other_question" if key != prior
              else "incomplete_or_changed" if not exact else "eligible")
    evidence = dict(prior=prior, reason=reason, anchors=len(hits),
                    position_digest=digest(canonical(positions(hits))))
    if reason != "eligible":
        return evidence, None
    # Pass only actual references from the newly issued suggestion receipt.
    return evidence, dict(packet_id=out["packet_id"], sources=[{"ref": h["ref"]} for h in hits],
                          confirmed=True, kind="prefer", ttl_days=365)


def verify_marks(ws, active, revoked=()):
    found = ws.invoke("marks", {})
    assert not found["pending"]
    assert {r["id"] for r in found["active"]} == set(active)
    assert {r["id"] for r in found["revoked"]} == set(revoked)


def experiment(run, engine, kind, gold, variants, docs, seeds):
    start = time.perf_counter()
    scored = kind != "different"
    questions = {k: variants[k][kind] for k in gold}
    cases = {k: {"reviews": [], "confirmed": False} for k in gold}
    candidates, new_rows = {}, {}
    names = {mid: "seed/" + k for mid, k in seeds.items()}
    with Workspace(engine, run, read_only=False) as ws:
        verify_marks(ws, seeds)
        for k, q in questions.items():
            off = lookup(ws, q, False)
            cases[k]["off"] = measure(off, gold[k], docs, names, scored)
        # Do not mark anything until all 40 questions have seen the same seed state.
        for k, q in questions.items():
            packet = lookup(ws, q, True)
            cases[k]["offered"] = measure(packet, gold[k], docs, names, scored)
            for choice in packet["diagnostics"].get("suggested_marks", []):
                receipt, action = review(ws, packet, choice, k, kind, gold[k], docs, seeds)
                cases[k]["reviews"].append(receipt)
                if action:
                    assert k not in candidates and scored
                    candidates[k] = action
        verify_marks(ws, seeds)
        for k, action in candidates.items():
            try:
                ws.invoke("mark", dict(action, confirmed=False))
            except IntegrityError:
                cases[k]["unconfirmed_rejected"] = True
            else:
                raise AssertionError("Unconfirmed mark accepted")
        verify_marks(ws, seeds)
        for k, action in candidates.items():
            row = ws.invoke("mark", action)
            assert row["cue"] == questions[k] and row["id"] not in names
            assert positions(row["anchors"]) == positions([g[0] for g in gold[k]["evidence_groups"]])
            new_rows[row["id"]] = row
            names[row["id"]] = "new/" + k
            cases[k]["confirmed"] = True
        verify_marks(ws, names)
    # Reopen Workspace and the on-disk personal ledger, retaining only the Engine.
    with Workspace(engine, run, read_only=False) as ws:
        verify_marks(ws, names)
        for k, q in questions.items():
            cases[k]["reopened"] = measure(lookup(ws, q, True), gold[k], docs, names, scored)
        for mid, row in new_rows.items():
            ws.invoke("revoke", dict(id=mid, revision=row["revision"], confirmed=True))
    with Workspace(engine, run, read_only=False) as ws:
        verify_marks(ws, seeds, new_rows)
        for k, q in questions.items():
            cases[k]["revoked"] = measure(lookup(ws, q, True), gold[k], docs, names, scored)
    stages = {}
    for stage in ("off", "offered", "reopened", "revoked"):
        subset = [case[stage] for case in cases.values()]
        stages[stage] = {f: sum(bool(r[f]) for r in subset)
                         for f in ("suggested", "applied", "in_results")}
        if scored:
            stages[stage].update({f: sum(r[f] for r in subset)
                                  for f in ("full", "any_group", "files", "groups_found", "groups")})
    def changed(a, b):
        return [k for k, r in cases.items() if r[a]["hits_id"] != r[b]["hits_id"]]
    diffs = {"off_to_offered": changed("off", "offered"),
             "offered_to_reopened": changed("offered", "reopened"),
             "offered_to_revoked": changed("offered", "revoked"),
             "reopened_without_confirmation": [k for k in changed("offered", "reopened") if k not in candidates],
             "revoked_state_mismatch": [k for k, r in cases.items() if r["offered"] != r["revoked"]]}
    pairs = None
    if scored:
        def full(stage):
            return {k: r[stage]["full"] for k, r in cases.items()}
        pairs = paired(full("offered"), full("reopened"))
    return dict(n=len(cases), stages=stages, opened=sum(len(r["reviews"]) for r in cases.values()),
                confirmed=list(candidates), live_revoke_count=len(new_rows), diffs=diffs,
                paired_full=pairs, elapsed_s=round(time.perf_counter()-start, 3), cases=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="replay", help="new file stem inside results/followup/confirmation")
    args = parser.parse_args()
    if not __debug__ or not args.name.isidentifier():
        raise ValueError("Use a short identifier and do not disable assertions")
    os.umask(0o077)
    OUT.mkdir(exist_ok=True, parents=True, mode=0o700)
    dest = OUT / (args.name + ".json")
    if dest.exists():
        raise FileExistsError(dest)
    start = time.perf_counter()
    meta = dict(started_at=timestamp(), python=sys.version, hashes=sources(),
                procedure="Open-book oracle, 40 direct seeds, TTL 365 days, no translations. "
                          "Each group uses a new copy. Off -> offered -> reopened -> revoked. "
                          "Workspace and personal.sqlite reopened. Engine retained. No latency benchmark.")
    gold, questions, variants = (indexed(read_json(f)) for f in (GOLD, QUESTIONS, VARIANTS))
    assert gold.keys() == questions.keys() == variants.keys()
    docs = source_lines()
    verify_gold(gold, docs)
    gold = {k: r for k, r in gold.items() if r["score_retrieval"]}
    phrases = [v[n] for v in variants.values() for n in TRIALS] + [v["question"] for v in questions.values()]
    assert len(set(phrases)) == len(phrases)
    results = {}
    with tempfile.TemporaryDirectory(prefix="vaks-review-") as tmp:
        base = Path(tmp).resolve()
        engine, meta["index_sha256"] = corpus(base)
        meta.update(snapshot=engine.snapshot.fingerprint, docs=len(docs),
                    raw=read_json(ROOT / "settings.json")["raw"])
        seeds = seed(base, engine, gold, questions)
        meta["seed_id_digest"] = digest(canonical(seeds))
        print(timestamp(), "Seeded", len(seeds), flush=True)
        for kind in TRIALS:
            run = base / kind
            run.mkdir()
            backup(base / "catalog.sqlite", run / "catalog.sqlite")
            fingerprint = backup(base / "personal.sqlite", run / "personal.sqlite")
            assert fingerprint == meta.setdefault("seed_db_sha256", fingerprint)
            result = experiment(run, engine, kind, gold, variants, docs, seeds)
            results[kind] = result
            print(timestamp(), kind, canonical({k: v for k, v in result.items() if k != "cases"}), flush=True)
    meta.update(finished_at=timestamp(), elapsed_s=round(time.perf_counter()-start, 3))
    final = sources()
    meta["hashes_changed_during_replay"] = {k:v for k,v in final.items() if meta["hashes"].get(k) != v}
    assert all(sha(DEFAULT_RUN / f) == v for f,v in meta["index_sha256"].items())
    write_json(dest, dict(metadata=meta, groups=results))
    print(timestamp(), dest, sha(dest), "changed:", meta["hashes_changed_during_replay"], flush=True)


if __name__ == "__main__":
    main()
