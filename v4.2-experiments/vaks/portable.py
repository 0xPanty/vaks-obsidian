"""Offline, all-or-nothing transfer of a registered Markdown snapshot and its state."""
from __future__ import annotations

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile
import zlib

from .common import (VAULT_TIMEZONE, IntegrityError, atomic_write, canonical, digest,
                     normalized_key, note_bytes, open_db, simple_id, write_json)
from .indexing import index, separate
from .policy import domains
from .vault import Catalog
from . import archive
from .workspace import Workspace, state

SCHEMA = "portable.1"
NOTICE = "仅备份 Markdown 和 VAKS 状态，未含录音、PDF 等原附件。恢复为冻结副本，请保留原库。"
_NOTE_KEYS = {"doc_id", "title", "relative_path", "source_sha256", "space"}
_BUNDLE_KEYS = {"schema", "space", "timezone", "snapshot", "manifest_sha256",
                "events", "feedback", "origin_roots", "sha256"}


def _require(ok, reason):
    if not ok:
        raise IntegrityError(reason)


def _directory(path):
    """Resolve only the standard macOS aliases used by tempfile and /tmp."""
    path = Path(path).absolute()
    _require(".." not in path.parts, "目录不能包含上级路径。")
    for part in (path, *path.parents):
        if part.is_symlink():
            _require(str(part) in {"/var", "/tmp"} and part.resolve() == Path("/private") / part.name,
                     "请使用真实目录，路径中不能有软链接。")
    _require(path.is_dir(), "目录不存在。")
    return path.resolve(strict=True)


def _location(path):
    # Keep absolute path names out of the portable metadata. Bind the original
    # roots only to prevent an accidental nested restore on the same machine.
    return digest(normalized_key(str(path)))


def _target(path, *sources, protected=()):
    path = Path(path)
    _require(path.name not in {"", ".", ".."}, "需要新的目标目录。")
    parent = _directory(path.parent)
    dest = parent / path.name
    _require(not any(_location(p) in protected for p in (dest, *dest.parents)),
             "不能在导出时的原资料或索引目录内恢复。")
    for source in sources:
        # samefile also catches case and Unicode aliases on macOS.
        _require(not any(p.samefile(source) for p in (parent, *parent.parents)),
                 "目标不能位于原资料、索引或备份中。")
    _require(not os.path.lexists(dest), "目标已存在，请另选新目录。")
    return dest


@contextmanager
def _new_folder(dest):
    # mkdir is the exclusive reservation. A bundle only becomes readable with
    # portable.json, and a new workspace only with run/, published last.
    dest.mkdir(mode=0o700)
    created = dest.lstat()
    try:
        yield
    except BaseException:
        if os.path.lexists(dest) and os.path.samestat(created, dest.lstat()):
            shutil.rmtree(dest)
        raise


def _stat(path):
    entry = path.lstat()
    _require(stat.S_ISREG(entry.st_mode), "需要常规文件，不能使用软链接。")
    return entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns, entry.st_ctime_ns


def _db_stamp(run):
    files = {}
    for name in ("catalog.sqlite", "personal.sqlite"):
        base = run / name
        if os.path.lexists(base):
            files[name] = _stat(base)
            _require(files[name][2] > 0, "数据库为空或损坏。")
        for suffix in ("-wal", "-shm", "-journal"):
            path = run / (name + suffix)
            if not os.path.lexists(path):
                continue
            stamp = _stat(path)
            _require(name in files and suffix != "-journal", "数据库未完成提交或缺少主文件。")
            if suffix == "-wal":
                files[path.name] = stamp
    _require("catalog.sqlite" in files, "缺少资料库登记。")
    return files


def _read_state(run, snap):
    with state(run, snap) as (fb, history):
        fb.db.execute("BEGIN")
        for table, scope in (("feedback_record", fb.scope), ("timeline_events", history.scope)):
            foreign = fb.db.execute(f"SELECT 1 FROM {table} WHERE scope != ? LIMIT 1", (scope,))
            _require(not foreign.fetchone(), "个人记录与当前资料库不匹配，不能忽略其他来源。")
        records = fb.export()
        index_rows = fb.db.execute("SELECT id, domain, mode FROM feedback_record WHERE scope=? ORDER BY id",
                                   (fb.scope,))
        _require([tuple(r) for r in index_rows] ==
                 [(r["id"], r["domain"], r["mode"]) for r in records["records"]],
                 "标记索引与记录不一致。")
        return history.export(), records


def _snapshot(run, scratch, stamp):
    # Even mode=ro can create WAL sidecars. Never open SQLite on the originals.
    # A private copy of the main files and WAL reconstructs committed state only.
    for name in stamp:
        with os.fdopen(os.open(run / name, os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK), "rb") as src:
            with (scratch / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)
    _require(_db_stamp(run) == stamp, "读取期间资料库已变动，请重试。")
    with closing(open_db(scratch / "catalog.sqlite", readonly=True)) as db:
        catalog = Catalog(db, readonly=True)
        snap = catalog.load()
        frozen = catalog.setting("source_kind") == "frozen"
    _require(_directory(snap.root) == snap.root, "资料库路径已改变。")
    separate(run, snap.root)
    events, feedback = _read_state(scratch, snap)
    return snap, frozen, events, feedback


def _object(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "备份字段重复。")
    return result


def _json(path):
    before = _stat(path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        raw = f.read()
    _require(_stat(path) == before, "文件读取期间发生变化。")
    return json.loads(raw, object_pairs_hook=_object), digest(raw)


def _manifest(snap):
    return [dict(doc_id=n.doc_id, title=n.title, relative_path=n.path, source_sha256=n.sha,
                 space=snap.space) for n in snap.notes.values()]


def _paths(rows, space):
    _require(isinstance(rows, list) and rows, "没有可备份的笔记。")
    paths, ids = set(), set()
    for r in rows:
        _require(isinstance(r, dict) and set(r) == _NOTE_KEYS and r["space"] == space
                 and isinstance(r["title"], str) and isinstance(r["relative_path"], str),
                 "无效的笔记清单或资料库不符。")
        path, key = normalized_key(r["relative_path"]), simple_id(r["doc_id"])
        _require(path not in paths and key not in ids, "笔记路径或身份重复。")
        paths.add(path)
        ids.add(key)
    return {r["relative_path"] for r in rows}


def _check_files(root, paths):
    def stop(exc):
        raise exc
    found = set()
    for base, dirs, files in os.walk(root, onerror=stop, followlinks=False):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in dirs + files:
            path = Path(base) / name
            _require(not path.is_symlink(), "资料目录内有软链接。")
        for name in files:
            if not name.startswith(".") and Path(name).suffix.lower() == ".md":
                found.add((Path(base) / name).relative_to(root).as_posix())
    _require(paths == found, "笔记集合与登记不一致，请核对新增、改名或缺失的原文。")


def _copy_notes(root, data, rows, space):
    _check_files(root, _paths(rows, space))
    data.mkdir(mode=0o700)
    for r in rows:
        rel = r["relative_path"]
        # note_bytes rejects traversal, dot files, non-Markdown, and symlinks
        # in every path component *before* using the same path for output.
        raw = note_bytes(root, rel)
        _require(digest(raw) == r["source_sha256"], "笔记指纹不同，请核对原文。")
        target = data / rel
        _require(not os.path.lexists(target), "目标笔记路径冲突。")
        atomic_write(target, raw)
    write_json(data / "manifest.json", rows)


def _replay(run, snap, payload):
    """Replay into an isolated empty scope and require a lossless round trip."""
    events, marks = payload["events"], payload["feedback"]
    _require(snap.fingerprint == payload["snapshot"] and snap.space == payload["space"],
             "重建的笔记身份或资料库不一致。")
    with state(run, snap, write=True) as (fb, history):
        extended=payload["schema"]==archive.SCHEMA
        if extended:
            history=archive.Replay(fb.db,snap,payload)
        counts = history.add(events)
        _require(not counts["duplicates"], "时间线事件编号重复。")
        fb.restore(marks)
        # Feedback.restore also supports stale marks for other applications.
        # A portable bundle promises that every non-revoked position still resolves.
        for row in marks["records"]:
            for a in row.get("anchors", []):
                note = history.verify_anchor(a) if extended else snap.verify(a)
                _require(a["start"]>note.front_end,"笔记属性不作为正文标记。")
                _require(row["domain"] in domains(note, snap.space), "标记与原文领域不符。")
    _require(_read_state(run, snap) == (events, marks), "恢复后记录不一致，已中止。")
    _require(all(snap.current(d) for d in snap.notes), "校验期间笔记内容发生变化。")


def _summary(payload, rows):
    marks = payload["feedback"]["records"]
    extended=payload["schema"]==archive.SCHEMA
    extra={"prior_revisions":len(payload["prior_evidence"])} if extended else {}
    return dict(schema=payload["schema"], space=payload["space"], timezone=VAULT_TIMEZONE,**extra,
                snapshot=payload["snapshot"], documents=len(rows), events=len(payload["events"]),
                marks=len(marks), revoked=sum("revoked_at" in r for r in marks),
                sha256=payload["sha256"], notice=NOTICE+(archive.NOTICE if extended else ""))


@contextmanager
def _errors():
    try:
        yield
    except IntegrityError:
        raise
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, zlib.error,
            OverflowError, RecursionError) as exc:
        raise IntegrityError("无法完成迁移，请检查源文件、目录和备份格式。") from exc


def backup(run: Path, dest: Path, *, include_history=False) -> dict:
    """Create a self-contained bundle in a new directory, never updating the vault."""
    with _errors(), tempfile.TemporaryDirectory() as tmp:
        run, scratch = _directory(run), Path(tmp)
        _require(type(include_history) is bool,"请明确选择是否携带旧版原文。")
        stamp = _db_stamp(run)
        snap, frozen, events, marks = _snapshot(run, scratch, stamp)
        from .disclosure42 import raw_boundary
        before=raw_boundary(run,snap)
        dest = _target(dest, run, snap.root)
        rows = _manifest(snap)
        if frozen:
            original, _ = _json(snap.root / "manifest.json")
            keys = _NOTE_KEYS - {"space"}
            _require(isinstance(original, list) and all(isinstance(r, dict)
                     and r.get("space", snap.space) == snap.space for r in original)
                     and sorted(canonical({k: r[k] for k in keys}) for r in original) ==
                     sorted(canonical({k: r[k] for k in keys}) for r in rows),
                     "冻结清单已更改。")
        with _new_folder(dest):
            data = dest / "data"
            _copy_notes(snap.root, data, rows, snap.space)
            payload = dict(schema=SCHEMA, space=snap.space, timezone=VAULT_TIMEZONE,
                           origin_roots=[_location(run), _location(snap.root)],
                           snapshot=snap.fingerprint, events=events, feedback=marks,
                           manifest_sha256=digest((data / "manifest.json").read_bytes()))
            if include_history:
                payload.update(schema=archive.SCHEMA,prior_evidence=archive.collect(scratch,snap,events,marks))
            # Test importing all history, including superseded and expired records.
            with closing(open_db(":memory:")) as db:
                cat = Catalog(db)
                cat.sync(data, space=snap.space, frozen=True)
                _replay(scratch / "check", cat.load(), payload)
            _check_files(snap.root, _paths(rows, snap.space))
            _require(raw_boundary(run,snap)==before,'导出时查阅范围已变化。')
            _require(all(snap.current(d) for d in snap.notes) and _db_stamp(run) == stamp,
                     "导出期间源文件或记录已改变，请重试。")
            payload["sha256"] = digest(canonical(payload))
            write_json(dest / "portable.json", payload)
            return _summary(payload, rows)


def restore(bundle: Path, dest: Path) -> dict:
    """Build dest/data and dest/run from the bundle. Never merge or overwrite."""
    with _errors():
        bundle = _directory(bundle)
        root = _directory(bundle / "data")
        payload, _ = _json(bundle / "portable.json")
        extended=isinstance(payload,dict) and payload.get("schema")==archive.SCHEMA
        keys=_BUNDLE_KEYS|{"prior_evidence"} if extended else _BUNDLE_KEYS
        _require(isinstance(payload, dict) and set(payload) == keys
                 and (extended or payload["schema"] == SCHEMA) and payload["timezone"] == VAULT_TIMEZONE
                 and isinstance(payload["space"], str), "资料包格式或时区不符。")
        _require(digest(canonical({k:v for k,v in payload.items() if k != "sha256"}))
                 == payload["sha256"], "资料包指纹不符。")
        protected = payload["origin_roots"]
        _require(isinstance(protected, list) and len(protected) == 2 and
                 all(isinstance(key, str) and len(key) == 64 for key in protected),
                 "缺少原目录保护信息。")
        dest = _target(dest, bundle, protected=protected)
        rows, sha = _json(root / "manifest.json")
        _require(sha == payload["manifest_sha256"], "笔记清单指纹不符。")
        with _new_folder(dest):
            data, stage = dest / "data", dest / ".restoring"
            _copy_notes(root, data, rows, payload["space"])
            index(data, stage, space=payload["space"], frozen=True, semantic=False)
            with Workspace.open(run=stage, semantic="off") as ws:
                _replay(stage, ws.snapshot, payload)
            if extended:
                archive.install(stage,payload["prior_evidence"])
            result = _summary(payload, rows)
            _require(not os.path.lexists(dest / "run"), "目标索引已存在。")
            stage.rename(dest / "run")
            return result
