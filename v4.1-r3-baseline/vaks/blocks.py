"""Lossless whole-line evidence coordinates, plus lossy search-only views."""
from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath

from .common import digest
from .vault import Note, Snapshot

UNIT_VERSION = "p1.480.65"
MAX_CHARS = 520
HEADER = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
URL = re.compile(r"(?:file:///|https?://|/Users/|siyuan://)[^\s)>\]]{14,}")
CTRL = re.compile(r"[\u200b\u200c\u200d\ufeff\xa0\u2060]")
FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})")
TIMECODE = re.compile(r"(?<!\d)\d{1,2}:\d\d:\d\d(?:[.,]\d+)?")


def search_text(s: str) -> str:
    """Only normalize retrieval text. Never apply to what is cited."""
    return " ".join(CTRL.sub(" ", URL.sub(" ", unicodedata.normalize("NFKC", s))).split())


def inferred_role(note: Note) -> str:
    name = PurePosixPath(note.path).stem
    role = note.meta.get("kind") or note.meta.get("type")
    if isinstance(role, str) and role in {"transcript", "original", "notice", "summary", "draft",
                                        "review", "work", "archive", "index", "decision"}:
        return role
    for tag, pattern in (
        ("index", r"导航|总览|索引|目录|清单|入口|地图|位置表|定位表|查閱指南"),
        ("archive", r"快照|旧版|作废|已废|封存"),
        ("review", r"核对|核实|核验|复核|校准|核查|对照|校正|查证"),
        ("summary", r"课堂笔记|温习|整理|复习|专题|笔记|总结|手册|导读|摘要|词表|题解|预习"),
        ("transcript", r"逐字|听记|转录|原声|录音|transcript|ASR"),
        ("draft", r"草稿|底稿|初稿|草案|讨论稿|建议稿|候选|方案|draft"),
        ("notice", r"通知|大纲|官网|规章|指南|电邮|邮件|要求|校历|评核|时间表|课表|Moodle|syllabus|outline|guideline|rubric|brief"),
        ("original", r"原文|原件|讲义|slide|ppt|课件|全文|lecture|codebook|提取|附件|原始"),
        ("work", r"进度|定稿|工作卡|最新|最终|当前|现行|接续|完成|跟进|团队"),
        ("decision", r"决议|决定|定案|纪要|会议结论"),
    ):
        if re.search(pattern, name, re.I):
            return tag
    return "note"


def headings(note: Note) -> list[str]:
    stack: list[tuple[int,str]] = []
    names = []
    fence = ""
    for i, line in enumerate(note.lines):
        f = FENCE.match(line)
        if i >= note.front_end:
            if f:
                if not fence:
                    fence = f[1]
                elif f[1][0] == fence[0] and len(f[1]) >= len(fence):
                    fence = ""
            elif not fence:
                if h := HEADER.match(line):
                    level = len(h[1])
                    while stack and stack[-1][0] >= level:
                        stack.pop()
                    stack.append((level, search_text(h[2])[:110]))
        names.append(" › ".join(t for _,t in stack[-2:]))
    return names


@dataclass(frozen=True, slots=True)
class Passage:
    doc_id: str
    start: int
    end: int
    head: str
    clean: str
    offset: int = 0

    def text_for_model(self, note: Note) -> str:
        title = search_text(PurePosixPath(note.path).stem)
        prefix = title[-65:]
        head = self.head[-64:]
        if head and head not in title:
            prefix += " · " + head
        return "passage: " + prefix + "\n" + self.clean

    def coordinate(self) -> tuple:
        return self.doc_id, self.start, self.end, self.offset


def passages(note: Note, *, limit: int = 480, overlap: int = 65):
    """Overlap nearby paragraphs. Split very long source lines for indexing only."""
    if not 0 <= overlap < limit <= MAX_CHARS:
        raise ValueError("invalid passage limits")
    ls = note.lines
    n = len(ls)
    heads = headings(note)
    i = note.front_end
    while i < n:
        if not ls[i].strip():
            i += 1
            continue
        if len(ls[i]) > MAX_CHARS:
            text = search_text(ls[i])
            for start in range(0, len(text), limit - overlap):
                yield Passage(note.doc_id, i+1, i+1, heads[i], text[start:start+limit], start)
                if start + limit >= len(text):
                    break
            i += 1
            continue
        start = i
        size = len(ls[i])
        i += 1
        while i < n:
            enlarged = size + len(ls[i]) + 1
            if enlarged > limit:
                break
            if size >= int(limit * .62) and HEADER.match(ls[i]):
                break
            size = enlarged
            i += 1
        end = i
        while end > start + 1 and not ls[end-1].strip():
            end -= 1
        clean = search_text("\n".join(ls[start:end]))
        if clean:
            yield Passage(note.doc_id, start+1, end, heads[start], clean)
        if i == n or HEADER.match(ls[i]):
            continue
        # Never repeat a whole window; at least one new source line must fit.
        carry = 0
        next_size = len(ls[i])
        while i > start + 1:
            step = len(ls[i-1]) + 1
            if carry + step > overlap or next_size + carry + step > limit:
                break
            i -= 1
            carry += step


def collect(snapshot: Snapshot) -> list[Passage]:
    return [p for note in snapshot.notes.values() for p in passages(note)]

