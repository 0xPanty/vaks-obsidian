"""Select the current changed lines, without exposing archived text to a reader."""
from __future__ import annotations

from .learning import hash_text, require

EDIT_NOTE = ('这是本次编辑后包含改动的连续原文。未提供旧版或其他上下文，'
             '勿推断删改原因或把改动段当成全文。')
EXCERPT_NOTE = '这里只读到当前文档的一段，其他段落可能含有限制或反例。'


def edit_window(book, event, doc):
    """Find the narrowest window covering *all* edits in the current body.

    A missing old hash means admission to the current domain. Never fall
    back to an unchanged part of a previously indexed document. One pass
    over each end is enough, even for long or repetitive inputs.
    """
    note = book.snap.notes[doc]
    old_hash, current = event['change_hashes'][doc]
    require(hash_text([note.sha, note.path]) == current, '本次原件与登记不一致')
    if not old_hash:
        return None
    old = book.archive.original(doc, event['previous_generation'], old_hash)
    before, after = old.lines[old.front_end:], note.lines[note.front_end:]
    start = 0
    while start < min(len(before), len(after)) and before[start] == after[start]:
        start += 1
    left, right = len(before), len(after)
    while min(left, right) > start and before[left-1] == after[right-1]:
        left -= 1
        right -= 1
    require(start < right and any(v.strip() for v in after[start:right]),
            '只有删除、属性或路径变化，没有可逐字引用的新正文。')
    return dict(note.anchor(note.front_end+start+1, note.front_end+right), relative_path=note.path)


def context(note, ref, *, edited):
    if edited:
        return dict(reading_limit=EDIT_NOTE)
    if any(t.strip() for t in note.lines[note.front_end:ref['start']-1]) or any(
            t.strip() for t in note.lines[ref['end']:]):
        return dict(reading_limit=EXCERPT_NOTE)
    return {}
