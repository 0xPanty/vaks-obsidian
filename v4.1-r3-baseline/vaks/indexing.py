"""Explicit one-way indexing of a Markdown directory into an isolated local run."""
from __future__ import annotations
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import time

from .common import DEFAULT_DATA,DEFAULT_RUN,IntegrityError,open_db,write_json,utc
from .vault import Catalog
from .blocks import collect
from . import lexical,dense


def separate(run:Path,source:Path):
    raw,root=Path(run),Path(source)
    if raw.is_symlink() or root.is_symlink():
        raise IntegrityError("资料夹和索引目录都需要使用真实目录。")
    target=raw.resolve()
    root=root.resolve(strict=True)
    if not root.is_dir() or root==target or root in target.parents or target in root.parents:
        raise IntegrityError("索引和笔记必须使用独立目录。")
    return target,root


@contextmanager
def exclusive(run:Path):
    run.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(run/".index.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise IntegrityError("本目录已有索引任务进行中。") from exc
        yield
    finally:
        os.close(fd)


def index(folder:Path=DEFAULT_DATA,run:Path=DEFAULT_RUN,*,space="PPRG-test",frozen=True,
          semantic=False,threads=2,allow_large_removal=False,expected_generation=None):
    run,folder=separate(run,folder)
    if run==DEFAULT_RUN.resolve() and (folder!=DEFAULT_DATA.resolve() or space!="PPRG-test" or not frozen):
        raise IntegrityError("样本目录专用。请给其他资料指定独立的索引目录。")
    if not frozen and space=="PPRG-test":
        raise IntegrityError("自选资料请指定自己的资料库名称。")
    if type(threads) is not int or not 1<=threads<=8:
        raise ValueError("threads must be between 1 and 8")
    started=time.perf_counter()
    with exclusive(run):
        db=open_db(run/"catalog.sqlite")
        try:
            cat=Catalog(db)
            sync=cat.sync(folder,space=space,frozen=frozen,allow_large_removal=allow_large_removal,
                          expected_generation=expected_generation)
            snap=cat.load()
        finally:
            db.close()
        ps=collect(snap)
        _,lex=lexical.prepare(snap,ps,run/"sparse.npz")
        write_json(run/"lexical-summary.json",lex)
        vectors=None
        if semantic:
            vectors=dense.prepare(snap,ps,run/"vectors.sqlite",threads=threads,
                  progress=lambda r:write_json(run/"vector-progress.json",r))
            write_json(run/"vector-summary.json",vectors)
        if any(not snap.current(key) for key in snap.notes):
            raise IntegrityError("建库过程中原文已变化，请重新同步。")
        summary=dict(utc=utc(),sync=sync,lexical=lex,vectors=vectors,
                     elapsed_s=round(time.perf_counter()-started,4))
        write_json(run/"index-summary.json",summary)
        return summary

