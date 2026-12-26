"""Domain-independent I/O. Text from notes stays data throughout the pipeline."""
from __future__ import annotations
import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
import time
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

VAULT_TIMEZONE = "Asia/Shanghai"
VAULT_TZ = ZoneInfo(VAULT_TIMEZONE)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data/snapshot"
DEFAULT_RUN = ROOT / "run"
MAX_SOURCE_BYTES = 16 * 1024 * 1024


class IntegrityError(ValueError):
    """The caller can show this message and request re-index or review."""


def digest(data: bytes | str) -> str:
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def canonical(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate JSON member")
    return value


def _invalid_number(_):
    raise ValueError("non-JSON number")


def parse_message(raw):
    """Reject ambiguous item IDs before ordinary dict conversion erases them."""
    return json.loads(raw, object_pairs_hook=_object, parse_constant=_invalid_number)


def normalized_key(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def read_json(path: Path | str):
    return json.loads(Path(path).read_bytes())


def write_json(path: Path | str, obj: Any) -> None:
    atomic_write(Path(path), (json.dumps(obj, ensure_ascii=False, indent=2,
                                         allow_nan=False) + "\n").encode())


def atomic_write(path: Path, raw: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise IntegrityError("refusing to replace symbolic link")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def note_bytes(root: Path, rel: str) -> bytes:
    """Read only a regular, in-vault Markdown file. Never follow any path component."""
    if (not rel or not isinstance(rel, str) or "\x00" in rel or "\\" in rel or
            any(part.startswith(".") or not part for part in rel.split("/")) or
            not rel.lower().endswith(".md")):
        raise IntegrityError("requires a normal relative Markdown path")
    parts = rel.split("/")
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(root, directory)
    try:
        for part in parts[:-1]:
            nxt = os.open(part, directory, dir_fd=parent)
            os.close(parent)
            parent = nxt
        fd = os.open(parts[-1], os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY, dir_fd=parent)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_SOURCE_BYTES:
                raise IntegrityError("only regular Markdown up to 16 MiB is supported")
            data = f.read(MAX_SOURCE_BYTES + 1)
            now = os.fstat(f.fileno())
            if (len(data) != st.st_size or now.st_size != st.st_size or
                    now.st_mtime_ns != st.st_mtime_ns or now.st_ctime_ns != st.st_ctime_ns):
                raise IntegrityError("file changed while being read")
            return data
    finally:
        os.close(parent)


def open_db(path: Path | str, *, readonly: bool = False) -> sqlite3.Connection:
    if str(path) == ":memory:":
        db = sqlite3.connect(":memory:", isolation_level=None)
    else:
        path = Path(path)
        if path.is_symlink():
            raise IntegrityError("refusing linked database")
        if not readonly:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            os.close(fd)
        target = path.resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw")
        db = sqlite3.connect(target, uri=True, timeout=20, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=20000")
    db.execute("PRAGMA trusted_schema=OFF")
    if not readonly:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
    return db


@contextmanager
def transaction(db: sqlite3.Connection):
    if db.in_transaction:
        raise RuntimeError("nested transactions are not supported")
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def span(lines: list[str] | tuple[str, ...], start: int, end: int) -> str:
    if type(start) is not int or type(end) is not int or not (1 <= start <= end <= len(lines)):
        raise IntegrityError("line range outside source")
    return "\n".join(lines[start - 1:end])


def simple_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value):
        raise IntegrityError("invalid stable identifier")
    return value


def separate(run:Path,source:Path):
    raw,root=Path(run),Path(source)
    if raw.is_symlink() or root.is_symlink():
        raise IntegrityError("资料夹和索引目录都需要使用真实目录。")
    target=raw.resolve()
    root=root.resolve(strict=True)
    if not root.is_dir() or root==target or root in target.parents or target in root.parents:
        raise IntegrityError("索引和笔记必须使用独立目录。")
    return target,root
