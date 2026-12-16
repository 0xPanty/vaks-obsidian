"""Sparse bilingual BM25 with separate heading and title features.

The on-disk index is a derived file keyed by the exact source fingerprint. It
contains only numeric postings and a JSON vocabulary. No pickle or evaluation.
"""
from __future__ import annotations
from array import array
from collections import Counter
from pathlib import Path, PurePosixPath
from dataclasses import dataclass
import json
import math
import os
import sqlite3
import time
import tempfile

import numpy as np

from .blocks import Passage, UNIT_VERSION, search_text, collect
from .common import DEFAULT_RUN, canonical, digest, open_db, IntegrityError, write_json
from .language import LANG_DIGEST, terms
from .vault import Catalog, Snapshot

LEX_VERSION = "lex.3"
SPEC = digest(canonical([LEX_VERSION,LANG_DIGEST,UNIT_VERSION]))


def lexical_id(snapshot:Snapshot, ps: list[Passage]):
    return digest(canonical([SPEC,snapshot.fingerprint,len(ps)]))


@dataclass
class Sparse:
    pointers: np.ndarray
    rows: np.ndarray
    weights: np.ndarray
    dfs: np.ndarray
    titles: np.ndarray
    labels: list[str]
    n: int

    def __post_init__(self):
        self.vocab = {k:i for i,k in enumerate(self.labels)}
        self.idfs = np.log(1+(self.n-self.dfs+.5)/(self.dfs+.5))
        self.title_idfs = np.log(1+(self.n+1)/(self.titles+.5))
        if (len(self.labels)!=self.dfs.size or self.dfs.size+1!=len(self.pointers)
            or self.pointers[-1]!=len(self.rows) or self.weights.shape!=(len(self.rows),3)
            or (len(self.rows) and self.rows.max()>=self.n)):
            raise IntegrityError("sparse index inconsistent")

    def idf(self, k):
        i = self.vocab.get(k)
        return float(self.idfs[i]) if i is not None else 0.

    def score(self, q:dict[str,float], *, headings=.55, titles=.40, body=1.0,
              coverage=.14, top=None):
        scores = np.zeros(self.n,np.float32)
        for k,w in q.items():
            ix=self.vocab.get(k)
            if ix is None:
                continue
            a,b=self.pointers[ix:ix+2]
            rows=self.rows[a:b]
            mat=self.weights[a:b]
            amount=mat[:,0]*body
            if headings:
                amount=amount+mat[:,1]*headings
            if titles:
                amount=amount+mat[:,2]*titles
            # Each posting belongs to a distinct row for this term.
            scores[rows] += (amount*(1-coverage)+(amount>0)*coverage)*float(self.idfs[ix]*w)
        return scores

    def save(self,path:Path,key:str):
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as dest:
            tmp=Path(dest.name)
            try:
                np.savez(dest,pointers=self.pointers,rows=self.rows,weights=self.weights,dfs=self.dfs,
                         titles=self.titles,n=self.n,key=key,
                         vocabulary=np.frombuffer(canonical(self.labels).encode(),dtype=np.uint8))
                dest.flush()
                os.fsync(dest.fileno())
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)

    @classmethod
    def load(cls,path:Path,key:str):
        with np.load(path,allow_pickle=False) as data:
            if str(data['key'])!=key:
                raise IntegrityError("rebuild the sparse index for this snapshot")
            return cls(data["pointers"],data["rows"],data["weights"],data["dfs"],data["titles"],
                       json.loads(data["vocabulary"].tobytes()),int(data["n"]))


def build(snapshot: Snapshot, ps:list[Passage]) -> Sparse:
    title_counts={}
    head_counts={}
    for note in snapshot.notes.values():
        title=PurePosixPath(note.path).stem
        aliases=note.meta.get("aliases",note.meta.get("alias",[]))
        if isinstance(aliases,str):
            aliases=[aliases]
        name=Counter(terms(" ".join([search_text(title)]+list(aliases))))
        # Parent path mentions the course even when only the filename names the week.
        parent=set(terms(search_text(str(PurePosixPath(note.path).parent))))
        for k in parent:
            if k not in name:
                name[k]=.35
        title_counts[note.doc_id]=name
    n=len(ps)
    vocab={}
    lengths=np.empty(n,dtype=np.int32)
    rowids=array("I")
    colids=array("I")
    weights=array("f")
    for j,p in enumerate(ps):
        title=title_counts[p.doc_id]
        if p.head not in head_counts:
            head_counts[p.head]=Counter(terms(p.head))
        head=head_counts[p.head]
        body=Counter(terms(p.clean))
        lengths[j]=sum(body.values())
        # Insertion order is deterministic for text. Ordering per row has no effect on scoring.
        for k in body.keys() | title.keys() | head.keys():
            ix=vocab.setdefault(k,len(vocab))
            rowids.append(j)
            colids.append(ix)
            weights.append(body.get(k,0))
            weights.append(min(1.,head.get(k,0)))
            weights.append(min(1.,title.get(k,0)))
    ri=np.frombuffer(rowids,dtype=np.uint32)
    ci=np.frombuffer(colids,dtype=np.uint32)
    mat=np.frombuffer(weights,dtype=np.float32).reshape(-1,3)
    if len(ri):
        # A lower length penalty than document BM25 handles short slide titles.
        norm=1.15*(.47+.53*lengths.astype("float32")/max(1.,float(lengths.mean())))
        body=mat[:,0]
        body *= 2.15/(body+norm[ri])
        mat[:,1]*=np.where(mat[:,2]>0,.45,1.)
    order=ci.argsort(kind="stable")
    dfs=np.bincount(ci,minlength=len(vocab))
    title_dfs=np.bincount(ci[mat[:,2]>0],minlength=len(vocab))
    ptr=np.concatenate(([0],dfs.cumsum()))
    return Sparse(ptr,ri[order],mat[order],dfs,title_dfs,list(vocab),n)


def prepare(snapshot:Snapshot,ps:list[Passage],path:Path) -> tuple[Sparse,dict]:
    t0=time.perf_counter()
    key=lexical_id(snapshot,ps)
    changed=True
    if path.is_file():
        try:
            index=Sparse.load(path,key)
            changed=False
        except (IntegrityError,ValueError,OSError,KeyError):
            pass
    if changed:
        index=build(snapshot,ps)
        index.save(path,key)
    meta=dict(key=key,changed=changed,seconds=round(time.perf_counter()-t0,4),
              vocab=len(index.vocab),rows=index.n,postings=len(index.rows),bytes=path.stat().st_size)
    return index,meta


if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("--run",type=Path,default=DEFAULT_RUN)
    args=ap.parse_args()
    os.umask(0o077)
    db=open_db(args.run/"catalog.sqlite")
    snap=Catalog(db).load()
    db.close()
    passages=collect(snap)
    sparse,meta=prepare(snap,passages,args.run/"sparse.npz")
    write_json(args.run/"lexical-summary.json",meta)
    print(canonical(meta))

