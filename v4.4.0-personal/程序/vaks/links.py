"""Read-only references within one immutable Snapshot. No path or URL dereferencing."""
from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass
from urllib.parse import unquote

from .common import IntegrityError, normalized_key
from .vault import Note, Snapshot

_ID_KEYS = ("vaks_id", "siyuan_id", "siyuan_doc_id", "siyuan_document_id",
            "siyuan_block_id", "source_id")
_STATUSES = ("resolved", "ambiguous", "broken", "external", "attachment", "invalid")
_BLOCK = re.compile(r"(?<!\S)\^([A-Za-z0-9-]+)[ \t]*$")
_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+)")
_FENCE = re.compile(r"^(?: {0,3}>[ \t]?)*+ {0,3}(?:(?:[-+*]|\d+[.)])\s+)?(`{3,}|~{3,})(.*)$")
_HIDE = re.compile(r"\\.|`+|<!--|%%")
_OPEN = re.compile(r"\\.|!?\[")
_WIKI = re.compile(r"\[\[((?:\\.|[^\[\]\\\x00]){1,4096})\]\]")
_LABEL = re.compile(r"\[(?:\\.|[^\[\]\\]|\[[^\[\]]*\])*\]\(")
_UNESCAPE = re.compile(r"\\([!-/:-@\[-`{-~])")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
_URI = re.compile(r"siyuan://blocks/([A-Za-z0-9_.:-]+)(?:\?[^#]*)?", re.I)
_ATTACHMENTS = frozenset(
    "base canvas avif bmp gif jpeg jpg png svg webp flac m4a mp3 ogg wav webm "
    "3gp mkv mov mp4 ogv pdf doc docx ppt pptx xls xlsx csv zip".split()
)
_TITLE = re.compile(r"""\s+(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\([^()]*\))$""")


def _values(note, keys):
    for key in keys:
        value = note.meta.get(key, ())
        for entry in ([value] if isinstance(value, str) else value):
            if entry.strip():
                yield key, entry.strip()


def _visible(note: Note):
    """Suppress code and comments without changing original line/column positions."""
    fence = comment = ""
    for line, raw in enumerate(note.lines, 1):
        if line <= note.front_end:
            continue
        text = raw.removeprefix("\ufeff") if line == 1 else raw
        f = _FENCE.match(text) if not comment else None
        if fence:
            if f and f[1][0] == fence[0] and len(f[1]) >= len(fence) and not f[2].strip():
                fence = ""
            continue
        if f:
            fence = f[1]
            continue
        if not comment and text.startswith(("    ", "\t")):
            continue
        if comment.startswith("`") and not text.strip():
            comment = ""
        i, chunks = 0, []
        while i < len(text):
            if comment:
                end = text.find(comment, i)
                while end >= 0 and comment.startswith("`") and (
                    (end > i and text[end-1] == "`") or text.startswith("`", end+len(comment))
                ):
                    end = text.find(comment, end+1)
                if end < 0:
                    chunks.append("\0" * (len(text)-i))
                    break
                end += len(comment)
                chunks.append("\0" * (end-i))
                i, comment = end, ""
            else:
                match = _HIDE.search(text, i)
                if not match:
                    chunks.append(text[i:])
                    break
                marker = match[0]
                i2 = match.end()
                if marker.startswith("\\") or (
                    marker == "%%" and text.find("%%", i2) < 0 and text[:match.start()].strip()
                ):
                    chunks.append(text[i:i2])
                else:
                    chunks.extend((text[i:match.start()], "\0"*len(marker)))
                    comment = "-->" if marker == "<!--" else marker
                i = i2
        yield line, "".join(chunks)


@dataclass(frozen=True, slots=True)
class _Ref:
    begin: int
    end: int
    syntax: str
    embed: bool
    target: str


def _markdown(text, start):
    """Find a single-line destination, allowing balanced and escaped parentheses."""
    i, depth = start, 1
    angle = text.startswith("<", start)
    while i < min(len(text), start + 8192):
        ch = text[i]
        if ch == "\0":
            break
        if ch == "\\":
            i += 2
            continue
        if angle:
            if ch == ">":
                angle = False
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                body = text[start:i].strip()
                if body.startswith("<"):
                    tail = body.find(">")
                    if tail < 0 or (body[tail+1:] and not _TITLE.fullmatch(body[tail+1:])):
                        break
                    body = body[1:tail]
                elif re.search(r"\s", body):
                    body = _TITLE.sub("", body, count=1)
                    if re.search(r"\s", body):
                        break
                return body, i+1
        i += 1


def _refs(text):
    i = 0
    while match := _OPEN.search(text, i):
        i = match.end()
        if match[0].startswith("\\"):
            continue
        embed = match[0][0] == "!"
        if wiki := _WIKI.match(text, i-1):
            i = wiki.end()
            yield _Ref(match.start(), i, "wiki", embed, wiki[1])
        elif label := _LABEL.match(text, i-1):
            if dest := _markdown(text, label.end()):
                target, i = dest
                yield _Ref(match.start(), i, "markdown", embed, target)


def _heading_key(name):
    return normalized_key(" ".join(name.split()))


def _join(base, path):
    """Purely lexical POSIX paths. Never let '..' remove the root."""
    parts = base.split("/") if base else []
    for item in path.split("/"):
        if item == "..":
            if not parts:
                return None
            parts.pop()
        elif item and item != ".":
            parts.append(item)
    return "/".join(parts)


class LinkGraph:
    """Build once per snapshot. Only unambiguous cross-note links create neighbors."""

    def __init__(self, snapshot: Snapshot):
        self.snapshot = snapshot
        self._names = defaultdict(set)
        self._aliases = defaultdict(set)
        self._paths = defaultdict(set)
        self._suffixes = defaultdict(set)
        self._ids = defaultdict(set)
        self._siyuan = defaultdict(set)
        self._headings = defaultdict(list)
        self._blocks = defaultdict(list)
        self._sections = {}
        self._markers = {}
        self._first = {}
        self._adj = defaultdict(set)
        self._links = []
        pending = []
        for doc_id, note in snapshot.notes.items():
            path = normalized_key(note.path)[:-3]
            self._paths[path].add(doc_id)
            segments = path.split("/")
            self._names[segments[-1]].add(doc_id)
            for i in range(len(segments)-1):
                self._suffixes["/".join(segments[i:])].add(doc_id)
            for _, alias in _values(note, ("aliases", "alias")):
                self._aliases[normalized_key(alias)].add(doc_id)
            self._ids[doc_id].add(doc_id)
            if note.identity == "manifest":
                self._siyuan[doc_id].add(doc_id)
            for key, raw_id in _values(note, _ID_KEYS):
                self._ids[raw_id].add(doc_id)
                if key.startswith("siyuan_"):
                    self._siyuan[raw_id].add(doc_id)
            self._scan(note, pending)
        last = source = None
        for origin, line, ref in pending:
            if (origin, line) != last:
                last = (origin, line)
                source = snapshot.notes[origin].anchor(line, line)
            resolved = self._resolve(origin, ref)
            bom = line == 1 and snapshot.notes[origin].lines[0].startswith("\ufeff")
            self._links.append({"origin_id": origin, "origin_anchor": source,
                                "line": line, "column": ref.begin+1+bom,
                                "syntax": ref.syntax, "embed": ref.embed, **resolved})
            if resolved["status"] == "resolved" and (other := resolved["doc_id"]) != origin:
                self._adj[origin].add(other)
                self._adj[other].add(origin)

    def _scan(self, note, pending):
        doc = note.doc_id
        levels, rows, names = [], [], []
        markers = self._markers[doc] = {}
        self._sections[doc] = (rows, names)
        self._first[doc] = next((i for i, s in enumerate(note.lines, 1)
                                 if i > note.front_end and s.strip()), None)
        prev = group = None
        for line, text in _visible(note):
            if not text.strip("\0 \t"):
                continue
            if "[" in text:
                pending.extend((doc, line, ref) for ref in _refs(text))
            if "^" in text and (match := _BLOCK.search(text)):
                tag = match[1]
                before = text[:match.start()].strip()
                standalone = (not before and prev is not None and
                              all(not s.strip() for s in note.lines[prev:line-1]))
                if standalone or (before and not before.startswith((">", "|"))):
                    start = group if standalone else line
                    self._blocks[doc, tag].append((start, line))
                    for n in range(start, line+1):
                        if note.lines[n-1].strip():
                            markers[n] = tag
                text = text[:match.start()]
            heading_match = _HEADING.match(text)
            if prev is None or prev != line - 1 or heading_match:
                group = line
            if heading_match:
                level = len(heading_match[1])
                heading = re.sub(r"\s+#+$", "", heading_match[2].strip())
                while levels and levels[-1][0] >= level:
                    levels.pop()
                levels.append((level, heading if "\0" not in heading else ""))
                path = tuple(t for _, t in levels)
                rows.append(line)
                names.append(path)
                keys = tuple(map(_heading_key, path))
                for pos in range(len(keys)):
                    if all(keys[pos:]):
                        self._headings[doc, keys[pos:]].append(line)
            prev = line if text.strip("\0 \t") and not heading_match else None

    def resolve(self, origin_id: str, target: str) -> dict:
        """Accept a raw destination or a whole Wiki/Markdown link."""
        if (not isinstance(origin_id, str) or origin_id not in self.snapshot.notes
                or not isinstance(target, str)):
            return dict(status="invalid", reason="invalid_input")
        target = target.strip()
        if not target or len(target) > 8192 or "\n" in target or "\r" in target:
            return dict(status="invalid", reason="invalid_target")
        if target.startswith(("[", "![")):
            ref = next(_refs(target), None)
            if ref is None or ref.begin or ref.end != len(target):
                return dict(status="invalid", reason="invalid_syntax")
        else:
            ref = _Ref(0, len(target), "raw", False, target)
        return {"syntax": ref.syntax, "embed": ref.embed, **self._resolve(origin_id, ref)}

    def _resolve(self, origin, ref):
        raw = ref.target
        if ref.syntax != "markdown" and "|" in raw:
            raw = raw.partition("|")[0].removesuffix("\\")
        path, sep, fragment = raw.strip().partition("#")
        try:
            path, fragment = (unquote(_UNESCAPE.sub(r"\1", s), errors="strict").strip()
                              for s in (path, fragment))
        except UnicodeError:
            return dict(status="invalid", reason="invalid_encoding")
        if re.search(r"[\x00-\x1f\x7f]", path + fragment):
            return dict(status="invalid", reason="control_character")
        if not path and not fragment:
            return dict(status="invalid", reason="empty_target")
        if uri := _URI.fullmatch(path):
            candidates = self._siyuan.get(uri[1])
            if not candidates:
                return dict(status="external", reason="unindexed_id")
        elif _SCHEME.match(path) or path.startswith(("/", "~", "\\")):
            return dict(status="external", reason="outside_snapshot")
        elif sep and not fragment:
            return dict(status="invalid", reason="empty_heading")
        elif "\\" in path or path.endswith(("/", "/.", "/..")) or path in {".", ".."}:
            return dict(status="invalid", reason="invalid_path")
        elif not path:
            candidates = {origin}
        else:
            key = normalized_key(path)
            md = key.endswith(".md")
            if "." in key and key.rpartition(".")[2] in _ATTACHMENTS:
                return dict(status="attachment", reason="unverified_file")
            key = key.removesuffix(".md")
            if "/" not in key:
                candidates = set(self._names.get(key, ()))
                if not md:
                    candidates.update(self._aliases.get(key, ()))
                    candidates.update(self._ids.get(path, ()))
            else:
                base = normalized_key(self.snapshot.notes[origin].path).rpartition("/")[0]
                local = _join(base, key)
                if local is None:
                    return dict(status="external", reason="outside_snapshot")
                if key.startswith(("../", "./")):
                    candidates = self._paths.get(local)
                else:
                    root = _join("", key)
                    if root is None:
                        return dict(status="external", reason="outside_snapshot")
                    candidates = set(self._paths.get(root, ()))
                    if ref.syntax != "wiki":
                        candidates.update(self._paths.get(local, ()))
                    if not candidates:
                        candidates.update(self._suffixes.get(root, ()))
            if not candidates:
                if not md and re.search(r"\.[a-z0-9]{1,12}$", key):
                    return dict(status="attachment", reason="unverified_file")
                return dict(status="broken", reason="missing_note")
        if len(candidates) > 1:
            return dict(status="ambiguous", reason="duplicate_note", candidates=sorted(candidates))
        doc = next(iter(candidates))
        note = self.snapshot.notes[doc]
        if sep:
            kind = "block" if fragment.startswith("^") else "heading"
            if kind == "block":
                if not re.fullmatch(r"\^[A-Za-z0-9-]+", fragment):
                    return dict(status="invalid", reason="invalid_block")
                positions = self._blocks.get((doc, fragment[1:]), ())
            else:
                trail = tuple(map(_heading_key, fragment.split("#")))
                if not all(trail):
                    return dict(status="invalid", reason="empty_heading")
                positions = [(n, n) for n in self._headings.get((doc, trail), ())]
            if not positions:
                if kind == "heading" and not path and self._ids.get(fragment):
                    return dict(status="broken", reason="missing_heading", legacy_id_match=True)
                return dict(status="broken", reason="missing_" + kind)
            if len(positions) > 1:
                return dict(status="ambiguous", reason="duplicate_" + kind,
                            candidate_lines=[end for _, end in positions])
            start, end = positions[0]
        else:
            kind = "file"
            start = end = self._first[doc]
        return dict(status="resolved", doc_id=doc, relative_path=note.path, kind=kind,
                    start=start, end=end, anchor=note.anchor(start, end) if start else None)

    def audit(self) -> dict:
        """No raw URL, attachment, or external path is returned."""
        counts = Counter(item["status"] for item in self._links)
        return dict(documents=len(self.snapshot.notes), total=len(self._links),
                    edges=sum(map(len, self._adj.values())) // 2,
                    counts={s: counts[s] for s in _STATUSES}, links=deepcopy(self._links),
                    fingerprint=self.snapshot.fingerprint)

    def visible_targets(self,hits):
        """Only direct unique links physically present in the supplied evidence."""
        by_doc=defaultdict(list)
        for hit in hits:
            by_doc[hit["doc_id"]].append((hit["start"],hit["end"],hit["ref"]))
        for item in self._links:
            if item["status"]!="resolved" or not item.get("start"):
                continue
            for a,b,ref in by_doc.get(item["origin_id"],()):
                if a<=item["line"]<=b:
                    raw=self.snapshot.notes[item["origin_id"]].lines[item["line"]-1]
                    if "~~" not in raw:
                        yield (item["doc_id"],item["kind"],item["start"],ref)
                    break

    def heading_path(self, doc: str, line: int) -> tuple[str, ...]:
        rows, names = self._sections[doc]
        i = bisect_right(rows, line) - 1
        return names[i] if i >= 0 else ()

    def target_span(self, link: dict) -> tuple[int, int]:
        """Extent for impact review, not a claim about what the citation proves."""
        doc = link["doc_id"]
        last = len(self.snapshot.notes[doc].lines)
        if link["kind"] == "file":
            return 1, last
        start = link["start"]
        if link["kind"] == "block":
            # For review only, include preceding soft-wrapped paragraph lines.
            lines = self.snapshot.notes[doc].lines
            while start > self.snapshot.notes[doc].front_end + 1:
                prev = lines[start - 2]
                if not prev.strip() or _HEADING.match(prev) or _BLOCK.search(prev):
                    break
                start -= 1
            return start, link["end"]
        rows, names = self._sections[doc]
        i = bisect_right(rows, start) - 1
        for j in range(i + 1, len(rows)):
            if len(names[j]) <= len(names[i]):
                return start, rows[j] - 1
        return start, last

    def neighbors(self, doc_id: str) -> list[str]:
        return sorted(self._adj.get(doc_id, ()))

    def location(self, doc_id: str, start: int) -> dict:
        """A navigation aid for a source line. The hit's anchor remains authoritative."""
        note = self.snapshot.notes.get(doc_id)
        if not note or type(start) is not int or not 1 <= start <= len(note.lines):
            raise IntegrityError("unknown note or invalid line")
        rows, names = self._sections[doc_id]
        i = bisect_right(rows, start) - 1
        trail = names[i] if i >= 0 else ()
        block = self._markers[doc_id].get(start)
        link = None
        suffix = "#^" + block if block else "".join("#" + s for s in trail)
        if not re.search(r"[#\[\]|^%:]", note.path) and all(
            s and not re.search(r"[#\[\]|^%:]", s) for s in trail
        ):
            attempt = "[[" + note.path + suffix + "]]"
            result = self.resolve(doc_id, attempt)
            if result.get("doc_id") == doc_id:
                link = attempt
        return dict(doc_id=doc_id, relative_path=note.path, line=start, identity=note.identity,
                    heading=" › ".join(trail), heading_line=rows[i] if i >= 0 else None,
                    block_id=block, wikilink=link,
                    aliases=list(dict.fromkeys(v for _, v in _values(note, ("aliases", "alias")))),
                    source_ids={k: deepcopy(note.meta[k]) for k in _ID_KEYS if k in note.meta})
