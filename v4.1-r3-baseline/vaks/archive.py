"""Optional migration of cited prior revisions. Historical bytes are never indexed."""
from __future__ import annotations

from contextlib import closing
from datetime import date
import zlib

from .common import MAX_SOURCE_BYTES, IntegrityError, digest, open_db, simple_id, transaction
from .vault import Note, properties
from .policy import validity, declared_domains
from .timeline import Timeline, _primary

SCHEMA="portable.2"
NOTICE="另含被引用的旧版 Markdown 全文，可能涉及已删除内容。旧依据与当前检索隔离，失效的位置仍须重新核对。"


def require(ok):
    if not ok:
        raise IntegrityError("旧版依据与登记、范围或校验值不符，不能恢复。")


def prior_keys(snap,events,feedback):
    need=set()
    require(isinstance(events,list) and isinstance(feedback,dict) and isinstance(feedback.get("records"),list))
    for row in [*events,*feedback["records"]]:
        require(isinstance(row,dict) and isinstance(row.get("anchors",[]),list))
        for a in row.get("anchors",[]):
            require(isinstance(a,dict))
            doc=simple_id(a["doc_id"])
            sha=a["source_sha256"]
            require(isinstance(sha,str) and len(sha)==64)
            if doc not in snap.notes or snap.notes[doc].sha!=sha:
                need.add((doc,sha))
    return need


def _read_prior(db,doc,sha):
    revision=db.execute("""SELECT r.data, r.bytes FROM revision r
      WHERE r.content_hash=? AND EXISTS(SELECT 1 FROM journal j
      WHERE j.doc_id=? AND j.content_hash=r.content_hash AND j.action!='removed')""",(sha,doc)).fetchone()
    if not revision and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prior_evidence'").fetchone():
        revision=db.execute("SELECT data,bytes FROM prior_evidence WHERE doc_id=? AND source_sha256=?",
                            (doc,sha)).fetchone()
    require(revision is not None and 0<=revision[1]<=MAX_SOURCE_BYTES)
    decoder=zlib.decompressobj()
    raw=decoder.decompress(revision[0],revision[1]+1)
    require(decoder.eof and not decoder.unused_data and len(raw)==revision[1] and digest(raw)==sha)
    return raw.decode("utf-8")


def collect(scratch,snap,events,feedback):
    required=prior_keys(snap,events,feedback)
    with closing(open_db(scratch/"catalog.sqlite",readonly=True)) as db:
        return [dict(doc_id=d,source_sha256=h,text=_read_prior(db,d,h)) for d,h in sorted(required)]


def install(run,rows):
    if not rows:
        return
    with closing(open_db(run/"catalog.sqlite")) as db, transaction(db):
        # Keep this out of revision, journal, current_notes and snapshot identity.
        db.execute("""CREATE TABLE prior_evidence(doc_id TEXT NOT NULL,source_sha256 TEXT NOT NULL,
                    data BLOB NOT NULL,bytes INTEGER NOT NULL, PRIMARY KEY(doc_id,source_sha256)) WITHOUT ROWID""")
        for row in rows:
            d,h=row["doc_id"],row["source_sha256"]
            raw=row["text"].encode()
            db.execute("INSERT INTO prior_evidence VALUES(?,?,?,?)",(d,h,zlib.compress(raw,2),len(raw)))
            require(_read_prior(db,d,h)==row["text"])


class Replay(Timeline):
    """One-off import validator. Normal queries always use Timeline and a live snapshot."""
    def __init__(self,db,snap,payload):
        super().__init__(db,snap)
        self.previous={}
        rows=payload["prior_evidence"]
        require(isinstance(rows,list))
        need=prior_keys(snap,payload["events"],payload["feedback"])
        for row in rows:
            require(isinstance(row,dict) and set(row)=={"doc_id","source_sha256","text"})
            text=row["text"]
            d,h=simple_id(row["doc_id"]),row["source_sha256"]
            require(isinstance(text,str) and len(text.encode())<=MAX_SOURCE_BYTES and digest(text)==h
                    and (d,h) in need and (d,h) not in self.previous)
            meta,end=properties(text)
            self.previous[d,h]=Note(
                doc_id=d,path="",title="",sha=h,lines=tuple(text.splitlines()),meta=meta,
                identity="prior",front_end=end)
        require(need==set(self.previous))

    def verify_anchor(self,a):
        key=(a["doc_id"],a["source_sha256"])
        if key not in self.previous:
            return self.snapshot.verify(a)
        note=self.previous[key]
        require(a.get("space",self.snapshot.space)==self.snapshot.space and
                type(a["start"]) is int and a["start"]>note.front_end)
        signed=note.anchor(a["start"],a["end"])
        require(all(a[k]==v for k,v in signed.items()))
        return note

    def _check_insert(self,row,checked):
        for a in row["anchors"]:
            note=self.verify_anchor(a)
            require(a["start"]>note.front_end)
            scope=declared_domains(note)
            require(not scope or row["domain"] in scope)
            if _primary(row):
                require(validity(note,date.fromisoformat(row["valid_from"]))=="no_explicit_exclusion")

