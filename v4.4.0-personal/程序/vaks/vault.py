"""A versioned read-only adapter for frozen exports and ordinary Obsidian folders.

A catalog represents one folder and one identity space. The catalog can be rebuilt.
Unreviewed metadata changes can affect search but never create trusted decisions.
"""
from __future__ import annotations
import json
import os
import re
import sqlite3
import time
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

import yaml
from yaml.tokens import AliasToken, AnchorToken, TagToken

from .common import (
    IntegrityError, MAX_SOURCE_BYTES, canonical, digest, normalized_key, note_bytes, open_db, read_json,
    simple_id, span, transaction, utc
)

SCHEMA = "vault.2"
WORKBENCH_DIRS = ("00-灵感库", "01-进行中", "02-成品库", "03-外部资源",
                  "04-历史记录", "05-Skills", "06-Wiki")
SOURCE_FOLDER = "03-外部资源/原件"
_WORK_DIRS = frozenset(map(normalized_key, WORKBENCH_DIRS))
_MIXED = f"工作台含有非原件内容。请单独选择 {SOURCE_FOLDER} 作为原件目录，使用独立索引。"


def _source_root(root: Path):
    """Check ancestors too: choosing a Wiki subfolder must not bypass the boundary."""
    parts = tuple(map(normalized_key, root.parts))
    reserved = [i for i, part in enumerate(parts) if part in _WORK_DIRS]
    if reserved:
        i = reserved[0]
        if len(reserved) > 1 or parts[i:i+2] != Path(SOURCE_FOLDER).parts:
            raise IntegrityError(_MIXED)


def _source_dirs(names):
    if any(normalized_key(name) in _WORK_DIRS for name in names):
        raise IntegrityError(_MIXED)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revision(
    content_hash TEXT PRIMARY KEY, data BLOB NOT NULL, bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots(
    generation INTEGER PRIMARY KEY, created_at TEXT NOT NULL, fingerprint TEXT NOT NULL,
    count INTEGER NOT NULL, changes TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS current_notes(
    doc_id TEXT PRIMARY KEY, rel TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
    content_hash TEXT NOT NULL REFERENCES revision(content_hash),
    properties TEXT NOT NULL, identity TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS journal(
    generation INTEGER NOT NULL REFERENCES snapshots(generation),
    doc_id TEXT NOT NULL, action TEXT NOT NULL, rel TEXT NOT NULL, content_hash TEXT NOT NULL,
    identity TEXT NOT NULL, PRIMARY KEY(generation,doc_id));
CREATE INDEX IF NOT EXISTS journal_subject ON journal(doc_id,generation);
"""
PROPERTY_KEYS = (
    "vaks_id", "siyuan_id", "siyuan_doc_id", "siyuan_block_id", "siyuan_document_id",
    "aliases", "alias", "tags", "title", "type", "kind", "status", "domain", "project",
    "date", "lastmod", "source", "source_id", "version", "effective", "supersedes",
    "valid_from", "valid_to", "recorded_at", "author", "course"
)


class _MetadataLoader(yaml.BaseLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep)
        if len(mapping) != len(node.value):
            raise IntegrityError("duplicate property key")
        return mapping


def properties(body: str) -> tuple[dict, int]:
    """Parse flat, bounded metadata only. Reject YAML anchors and ambiguous identifiers."""
    # Count the header bytes rather than dropping *all* properties at line 259.
    # Never let an unfinished large header silently lose its validity/domain.
    body = body.lstrip("\ufeff")
    header_scan = body[:32784]
    lines = header_scan.splitlines()
    if len(header_scan)<len(body) and not header_scan.endswith(("\r","\n")):
        lines.pop()
    if not lines or lines[0].strip() != "---":
        return {}, 0
    for i, line in enumerate(lines[1:], 1):
        if line.strip() not in {"---", "..."}:
            continue
        header = "\n".join(lines[1:i])
        if len(header.encode("utf-8")) > 32768:
            raise IntegrityError("metadata exceeds 32 KiB")
        if not header.strip():
            return {}, i + 1
        try:
            if any(isinstance(t, (AliasToken, AnchorToken, TagToken)) for t in yaml.scan(header)):
                raise IntegrityError("YAML aliases, tags and anchors are unsupported")
            meta = yaml.load(header, Loader=_MetadataLoader)
        except (yaml.YAMLError, RecursionError) as exc:
            raise IntegrityError("invalid YAML metadata") from exc
        if not isinstance(meta, dict):
            return {}, 0
        clean = {}
        for key in PROPERTY_KEYS:
            value = meta.get(key)
            if isinstance(value, str):
                clean[key] = value.strip()
            elif isinstance(value, list) and all(isinstance(s, str) for s in value) and key not in {"vaks_id", "siyuan_id", "siyuan_doc_id", "siyuan_document_id"}:
                clean[key] = value
            elif key in meta and key in {"vaks_id", "siyuan_id", "siyuan_doc_id", "siyuan_document_id", "domain","status","effective","valid_from","valid_to"}:
                raise IntegrityError("invalid identity, scope or validity property")
        return clean, i + 1
    if len(body)>32768 or re.search(r"(?m)^\s*[\"']?(?:vaks_id|siyuan_id|siyuan_doc_id|siyuan_document_id|status|domain|valid_from|valid_to|effective|kind|type)[\"']?\s*:",body):
        raise IntegrityError("文件属性超出 32 KiB 或缺少结束行，请检查文首属性。")
    return {}, 0


@dataclass(frozen=True)
class Note:
    doc_id: str
    path: str
    title: str
    sha: str
    lines: tuple[str, ...]
    meta: Mapping
    identity: str
    front_end: int = 0

    def excerpt(self, start: int, end: int) -> str:
        return span(self.lines, start, end)

    def anchor(self, start: int, end: int) -> dict:
        text = self.excerpt(start, end)
        if not text.strip():
            raise IntegrityError("empty excerpt")
        return {"doc_id": self.doc_id, "source_sha256": self.sha, "start": start,
                "end": end, "excerpt_sha256": digest(text)}

    def hit(self, start: int, end: int, **attributes) -> dict:
        return {**attributes, **self.anchor(start, end), "title": self.title,
                "relative_path": self.path, "text": self.excerpt(start, end)}


@dataclass(frozen=True)
class Snapshot:
    root: Path
    space: str
    generation: int
    fingerprint: str
    notes: Mapping[str, Note]

    def current(self, doc_id: str) -> bool:
        try:
            note = self.notes[doc_id]
            return digest(note_bytes(self.root, note.path)) == note.sha
        except (KeyError, OSError, IntegrityError):
            return False

    def verify(self, anchor: dict, *, reread: bool = True) -> Note:
        if any(anchor.get(k,self.space) != self.space for k in ("space","source_space")):
            raise IntegrityError("wrong vault")
        note = self.notes.get(anchor.get("doc_id"))
        if not note or note.sha != anchor.get("source_sha256"):
            raise IntegrityError("missing source or stale content hash")
        if ("relative_path" in anchor and anchor["relative_path"]!=note.path) or (
                "title" in anchor and anchor["title"]!=note.title):
            raise IntegrityError("citation path or title does not match source")
        verified = note.anchor(anchor.get("start"), anchor.get("end"))
        if verified["excerpt_sha256"] != anchor.get("excerpt_sha256"):
            raise IntegrityError("excerpt no longer matches")
        if "text" in anchor and note.excerpt(anchor["start"], anchor["end"]) != anchor["text"]:
            raise IntegrityError("excerpt text differs from source")
        if reread and not self.current(note.doc_id):
            raise IntegrityError("file changed on disk")
        return note


def _entries(root: Path, frozen: bool):
    if not root.is_dir() or root.is_symlink():
        raise IntegrityError("source folder missing or linked")
    if frozen:
        manifest = root / "manifest.json"
        if not manifest.is_file() or manifest.is_symlink():
            raise IntegrityError("frozen corpus manifest is missing")
        items = read_json(manifest)
        if not isinstance(items, list) or not items:
            raise IntegrityError("invalid manifest")
        for item in items:
            yield item["relative_path"], simple_id(item["doc_id"]), item["source_sha256"], item["title"]
        return
    _source_root(root)
    def stop(error):
        raise error
    for base, dirs, files in os.walk(root, onerror=stop, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (Path(base) / d).is_symlink())
        _source_dirs(dirs)
        for name in sorted(files):
            file = Path(base) / name
            if (name.startswith(".") or file.suffix.lower() != ".md" or file.is_symlink()):
                continue
            rel = file.relative_to(root).as_posix()
            yield rel, None, None, "/" + rel[:-3]


def _scan(root: Path, frozen: bool, previous: dict):
    oldpaths = {normalized_key(p["rel"]): p for p in previous.values()}
    oldhashes = defaultdict(list)
    for record in previous.values():
        oldhashes[record["content_hash"]].append(record)
    rows = []
    by_hash = Counter()
    paths = set()
    for rel, given_id, expected, title in _entries(root, frozen):
        path_key = normalized_key(rel)
        if path_key in paths:
            raise IntegrityError("duplicate path under NFC and case folding")
        paths.add(path_key)
        raw = note_bytes(root, rel)
        sha = digest(raw)
        if expected is not None and sha != expected:
            raise IntegrityError("frozen note changed: " + rel)
        meta, front = properties(raw.decode("utf-8"))
        meta["_front_end"] = front
        identity = "manifest" if given_id else ""
        if not given_id:
            for key in ("vaks_id", "siyuan_doc_id", "siyuan_document_id", "siyuan_id"):
                if key in meta:
                    given_id = simple_id(meta[key])
                    identity = key
                    break
        if not frozen and b".wav" in raw.lower():
            from .media_proof import media_binding
            old = previous.get(given_id) if given_id else oldpaths.get(path_key)
            binding = media_binding(root, rel, raw.decode("utf-8").splitlines()[front:], old)
            if binding is not None:
                meta["_vaks_media"] = binding
        by_hash[sha] += 1
        rows.append(dict(rel=rel, title=title, doc_id=given_id, identity=identity,
                         content_hash=sha, properties=canonical(meta), raw=raw))
    seen = set()
    for row in rows:
        if row["doc_id"] is None:
            pk = normalized_key(row["rel"])
            old = oldpaths.get(pk)
            h = row["content_hash"]
            same = oldhashes[h]
            if old and old["identity"] == "path":
                row["doc_id"] = old["doc_id"]
            elif (len(same) == by_hash[h] == 1 and same[0]["identity"] == "path"
                  and normalized_key(same[0]["rel"]) not in paths):
                row["doc_id"] = same[0]["doc_id"]
            else:
                row["doc_id"] = "p-" + digest(pk + "\n" + h)[:32]
            row["identity"] = "path"
        if row["doc_id"] in seen:
            raise IntegrityError("duplicate stable id: " + row["doc_id"])
        seen.add(row["doc_id"])
        yield row


def _fingerprint(rows) -> str:
    return digest(canonical(sorted((r["doc_id"], r["content_hash"], r["rel"], r["title"])
                                   for r in rows)))


def revision_text(row, *, historical=False):
    """Read exactly one index revision. Check archived and current bytes alike."""
    source = "历史原件" if historical else "当前原件"
    size = row["bytes"]
    if type(size) is not int or not 0 <= size <= MAX_SOURCE_BYTES:
        raise IntegrityError(source + "长度异常，保留暂停")
    try:
        stream = zlib.decompressobj()
        raw = stream.decompress(row["data"], size + 1)
        if not stream.eof or stream.unused_data or len(raw) != size or digest(raw) != row["content_hash"]:
            raise IntegrityError(source + "校验失败，保留暂停")
        return raw.decode("utf-8")
    except (zlib.error, UnicodeError, TypeError):
        raise IntegrityError(source + "损坏，保留暂停") from None


class Catalog:
    """Explicit sync. A failed scan leaves the last known-good snapshot in place."""

    def __init__(self, db: sqlite3.Connection, *, readonly=False):
        self.db = db
        if not readonly:
            db.executescript(SCHEMA_SQL)

    def setting(self, key: str):
        item = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return item[0] if item else None

    def _put(self, key: str, value):
        self.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, str(value)))

    def sync(self, folder: Path, *, space: str, frozen: bool = False,
             allow_large_removal: bool = False, expected_generation: int | None = None) -> dict:
        start = time.perf_counter()
        if not space.strip() or len(space) > 120:
            raise IntegrityError("vault namespace required")
        folder = Path(folder)
        if folder.is_symlink():
            raise IntegrityError("root must be a real folder")
        root = folder.resolve(strict=True)
        c = self.db
        with transaction(c):
            settings = {"schema": SCHEMA, "root": str(root), "space": space,
                        "source_kind": "frozen" if frozen else "folder"}
            for k, v in settings.items():
                if self.setting(k) not in (None, v):
                    raise IntegrityError("catalog scope mismatch: " + k)
                self._put(k, v)
            gen = int(self.setting("generation") or 0)
            if expected_generation is not None and expected_generation != gen:
                raise IntegrityError("concurrent catalog change")
            previous = {r["doc_id"]: dict(r) for r in c.execute("SELECT * FROM current_notes")}
            rows = {r["doc_id"]: r for r in _scan(root, frozen, previous)}
            missing = sorted(set(previous) - set(rows))
            if missing and not allow_large_removal and (not rows or len(missing) > max(3, len(previous) // 3)):
                raise IntegrityError("large removal requires explicit confirmation")
            fingerprint = _fingerprint(rows.values())
            if frozen and gen and self.setting("fingerprint") != fingerprint:
                raise IntegrityError("frozen export differs from original snapshot")
            changes: dict[str, list[str]] = {"added": [], "updated": [], "moved": [], "removed": missing}
            touched = {}
            for key, row in rows.items():
                old = previous.get(key)
                if not old:
                    op = "added"
                elif old["content_hash"] != row["content_hash"] or old["properties"] != row["properties"]:
                    op = "updated"
                elif (old["rel"], old["title"]) != (row["rel"], row["title"]):
                    op = "moved"
                else:
                    continue
                changes[op].append(key)
                touched[key] = op
            if touched or missing or not gen:
                # Scan and parse first. One transaction publishes the entire catalog.
                # Re-read modified notes to catch non-cooperating writers during indexing.
                for key in touched:
                    row = rows[key]
                    if digest(note_bytes(root, row["rel"])) != row["content_hash"]:
                        raise IntegrityError("source changed during import")
                gen += 1
                c.execute("INSERT INTO snapshots VALUES(?,?,?,?,?)",
                          (gen, utc(), fingerprint, len(rows), canonical(changes)))
                for key in [*missing, *touched]:
                    c.execute("DELETE FROM current_notes WHERE doc_id=?", (key,))
                for key in missing:
                    old = previous[key]
                    c.execute("INSERT INTO journal VALUES(?,?,?,?,?,?)",
                              (gen, key, "removed", old["rel"], old["content_hash"], old["identity"]))
                for key, op in touched.items():
                    row = rows[key]
                    raw = row["raw"]
                    c.execute("INSERT OR IGNORE INTO revision VALUES(?,?,?)",
                              (row["content_hash"], zlib.compress(raw, 2), len(raw)))
                    c.execute("INSERT INTO current_notes VALUES(:doc_id,:rel,:title,:content_hash,:properties,:identity)", row)
                    c.execute("INSERT INTO journal VALUES(?,?,?,?,?,?)",
                              (gen, key, op, row["rel"], row["content_hash"], row["identity"]))
                self._put("generation", gen)
                self._put("fingerprint", fingerprint)
        # Make migration from the older 258-line reader visible to the operator.
        lengthy=sum(json.loads(r["properties"]).get("_front_end",0)>258 for r in rows.values())
        diagnostics=([f"{lengthy} 篇文首属性超过旧版 258 行上限，已完整解析并与正文分离，按声明的范围和有效期筛选。"]
                     if lengthy else [])
        return dict(space=space, generation=gen, fingerprint=fingerprint, documents=len(rows),
                    warnings=diagnostics, changes=changes, counts={k: len(v) for k, v in changes.items()},
                    seconds=round(time.perf_counter()-start, 5))

    def load(self) -> Snapshot:
        c = self.db
        if c.in_transaction:
            raise RuntimeError("cannot read a partially staged catalog")
        c.execute("BEGIN")
        try:
            if self.setting("schema") != SCHEMA:
                raise IntegrityError("index not initialized")
            gen = int(self.setting("generation"))
            root = Path(self.setting("root"))
            ordinary = self.setting("source_kind") != "frozen"
            space = self.setting("space")
            fp = self.setting("fingerprint")
            rows = list(c.execute("""SELECT c.*, r.data, r.bytes FROM current_notes c
                                     JOIN revision r USING(content_hash) ORDER BY doc_id"""))
        finally:
            c.rollback()
        if fp != _fingerprint(rows):
            raise IntegrityError("catalog integrity check failed")
        # Earlier versions could have indexed the whole workbench. Do not
        # authorize those stored paths simply because no new sync was asked for.
        if ordinary:
            _source_root(root)
            _source_dirs(part for r in rows for part in r["rel"].split("/")[:-1])
        notes = {}
        for r in rows:
            text = revision_text(r)
            meta = json.loads(r["properties"])
            front_end = meta.pop("_front_end", 0)
            if not front_end and text.lstrip("\ufeff").startswith("---"):
                # A pre-2.2 snapshot may have treated an overlong header as prose.
                if properties(text)[1]:
                    raise IntegrityError("旧索引未识别文件属性，请先重新同步。")
            note = Note(r["doc_id"], r["rel"], r["title"], r["content_hash"],
                        tuple(text.splitlines()), MappingProxyType(meta), r["identity"], front_end)
            notes[note.doc_id] = note
        return Snapshot(root, space, gen, fp, MappingProxyType(notes))

    def history(self, doc_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("""SELECT j.*, s.created_at FROM journal j
           JOIN snapshots s USING(generation) WHERE j.doc_id=? ORDER BY generation""", (doc_id,))]

