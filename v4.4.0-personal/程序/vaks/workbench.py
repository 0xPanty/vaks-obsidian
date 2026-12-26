"""Opt-in local review of a personal Wiki. Only init writes into a vault."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import zlib
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .source_signals import document_withdrawn, kind
from .common import (IntegrityError, VAULT_TZ, canonical, digest, normalized_key,
                     note_bytes, open_db, separate, transaction, utc)
from .policy import validity
from .vault import (Note, Snapshot, SOURCE_FOLDER, WORKBENCH_DIRS, properties,
                    revision_text, _source_dirs)
from .wiki_impact import Edition, compare, role
from .wiki_start import FEEDBACK_FOLDER, init_vault

# The inbox and operational history are not automatically included.
AREAS = (*WORKBENCH_DIRS[:3], SOURCE_FOLDER, FEEDBACK_FOLDER, *WORKBENCH_DIRS[5:])
SCHEMA = """
CREATE TABLE IF NOT EXISTS wiki_revision(
    content_hash TEXT PRIMARY KEY, data BLOB NOT NULL, bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS wiki_checkpoint(
    generation INTEGER PRIMARY KEY, root TEXT NOT NULL, created TEXT NOT NULL,
    reason TEXT NOT NULL, fingerprint TEXT NOT NULL, manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wiki_review(
    generation INTEGER PRIMARY KEY REFERENCES wiki_checkpoint(generation),
    pending TEXT NOT NULL, reviewed TEXT NOT NULL, checksum TEXT NOT NULL);
"""


def _paths(root):
    def stop(error):
        raise error

    seen = set()
    for area in AREAS:
        folder = root / area
        if folder.is_symlink() or folder.parent.is_symlink() or not folder.is_dir():
            raise IntegrityError('工作台目录缺失或为链接，检查并恢复后再继续。' + area)
        for base, dirs, files in os.walk(folder, onerror=stop):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
            if area == SOURCE_FOLDER:
                _source_dirs(dirs)
            for name in dirs + files:
                if not name.startswith('.') and (Path(base) / name).is_symlink():
                    raise IntegrityError('工作台内不支持软链接。')
            for name in sorted(files):
                if name.startswith('.') or not name.lower().endswith('.md'):
                    continue
                rel = (Path(base) / name).relative_to(root).as_posix()
                if normalized_key(rel) in seen:
                    raise IntegrityError('重复路径。' + rel)
                seen.add(normalized_key(rel))
                yield rel


def _edition(root, gen, bodies, saved=None):
    notes, states = {}, {}
    today = datetime.now(VAULT_TZ).date()
    for path, text in sorted(bodies.items()):
        meta, offset = properties(text)
        note = Note(path, path, Path(path).stem, digest(text), tuple(text.splitlines()),
                    meta, 'path', offset)
        notes[path] = note
        if saved is not None:
            states[path] = saved[path][1]
        elif role(path) != 'source':
            states[path] = role(path)
        else:
            state = kind(note)
            if state == 'original':
                state = validity(note, today)
                if state == 'no_explicit_exclusion':
                    state = 'retracted' if document_withdrawn(note) else 'source_candidate'
            states[path] = state
    if saved is None:
        _check_replacements(notes, states)
    stamp = digest(canonical({p: [n.sha, states[p]] for p, n in notes.items()}))
    return Edition(Snapshot(root, 'workbench', gen, stamp, notes), states, bodies)


def _check_replacements(notes, states):
    """A declared successor invites review. It cannot establish truth or priority."""
    by_id = {}
    for path, note in notes.items():
        if role(path) == 'source' and note.meta.get('vaks_id'):
            by_id.setdefault(note.meta['vaks_id'], []).append(path)
    eligible = {p for p, state in states.items() if state == 'source_candidate'}
    for path, note in notes.items():
        if path not in eligible:
            continue
        prior = note.meta.get('supersedes', [])
        for key in prior if isinstance(prior, list) else [prior]:
            candidates = by_id.get(key, ())
            if len(candidates) != 1 or path in candidates:
                states[path] = 'unresolved_supersedes'
            for earlier in candidates:
                if states[earlier] == 'source_candidate':
                    states[earlier] = 'supersession_review'


def _capture(root):
    bodies = {p: note_bytes(root, p).decode('utf-8') for p in _paths(root)}
    return _edition(root, 0, bodies)


def _manifest(row, root):
    if row['root'] != str(root):
        raise IntegrityError('该检查目录属于另一个库。')
    data = json.loads(row['manifest'])
    if digest(canonical(data)) != row['fingerprint']:
        raise IntegrityError('检查点清单校验失败。')
    return data


def _body(db, sha):
    rev = db.execute('SELECT * FROM wiki_revision WHERE content_hash=?', (sha,)).fetchone()
    if not rev:
        raise IntegrityError('历史版本缺失。')
    return revision_text(rev, historical=True)


def _saved(db, root, generation=None):
    if db is None:
        return _edition(root, 0, {})
    row = (db.execute('SELECT * FROM wiki_checkpoint ORDER BY generation DESC LIMIT 1')
           if generation is None else
           db.execute('SELECT * FROM wiki_checkpoint WHERE generation=?', (generation,))).fetchone()
    if not row:
        if generation is not None:
            raise IntegrityError('检查点不存在。')
        return _edition(root, 0, {})
    manifest = _manifest(row, root)
    bodies = {path: _body(db, sha) for path, (sha, _) in manifest.items()}
    return _edition(root, row['generation'], bodies, manifest)


def _location(vault, state):
    state, root = separate(Path(state), Path(vault))
    path = state / 'workbench.sqlite'
    if path.is_symlink():
        raise IntegrityError('检查记录必须使用独立的本地文件。')
    return root, path


def _token(before, current, pending):
    return digest(canonical(['wiki-review-v2', str(current.snapshot.root), pending,
                             before.snapshot.generation, before.snapshot.fingerprint,
                             current.snapshot.fingerprint]))


def _has_reviews(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='wiki_review'").fetchone()


def _checksum(gen, fingerprint, pending, reviewed):
    return digest(canonical([gen, fingerprint, pending, reviewed]))


def _carry(pending, impacts, generation, reviewed=()):
    rows = pending + [dict(row, generation=generation) for row in impacts]
    done = set(reviewed)
    if not done.issubset({r['path'] for r in rows}):
        raise IntegrityError('只能确认本次列出的引用影响或未完成的复核。')
    return [r for r in rows if r['path'] not in done]


def _pending(db, latest):
    """Replay only the gap left by legacy saves. A save reason never means reviewed."""
    gen = latest.snapshot.generation
    if not gen:
        return []
    entry = None
    if _has_reviews(db):
        entry = db.execute('''SELECT r.*, c.fingerprint FROM wiki_review r
            JOIN wiki_checkpoint c USING(generation) WHERE generation<=?
            ORDER BY generation DESC LIMIT 1''', (gen,)).fetchone()
    start, pending = 1, []
    if entry:
        start = entry['generation']
        if entry['checksum'] != _checksum(start, entry['fingerprint'], entry['pending'], entry['reviewed']):
            raise IntegrityError('待复核记录校验失败，请检查备份。')
        pending = json.loads(entry['pending'])
    if start < gen:
        root = latest.snapshot.root
        older = _saved(db, root, start)
        for number in range(start+1, gen+1):
            newer = latest if number == gen else _saved(db, root, number)
            pending = _carry(pending, compare(older, newer)['impacts'], number)
            older = newer
    return pending


def review(vault, state):
    """No auto-ack. Repeated inspections compare to the last explicit checkpoint."""
    root, path = _location(vault, state)
    if path.exists():
        with closing(open_db(path, readonly=True)) as db:
            db.execute('BEGIN')
            previous = _saved(db, root)
            pending = _pending(db, previous)
    else:
        previous = _saved(None, root)
        pending = []
    current = _capture(root)
    return dict(generation=previous.snapshot.generation, pending=pending,
                review_id=_token(previous, current, pending), **compare(previous, current))


def checkpoint(vault, state, review_id, reason, *, reviewed=()):
    """Save exact bytes outside the vault. A checkpoint is not a fact approval."""
    if not reason.strip() or len(reason) > 500:
        raise IntegrityError('请给出本次保存的简短原因。')
    if not isinstance(reviewed, (tuple, list)) or not all(isinstance(p, str) for p in reviewed):
        raise IntegrityError('请逐页指定已复核的相对路径。')
    root, path = _location(vault, state)
    with closing(open_db(path)) as db:
        db.executescript(SCHEMA)
        with transaction(db):
            previous = _saved(db, root)
            pending = _pending(db, previous)
            current = _capture(root)
            gen = previous.snapshot.generation
            if _token(previous, current, pending) != review_id:
                raise IntegrityError('文件、有效期或检查点已变化。请重新 review。')
            if gen and current.snapshot.fingerprint == previous.snapshot.fingerprint and not reviewed:
                return dict(generation=gen, saved=False)
            impacts = compare(previous, current)['impacts']
            remaining = canonical(_carry(pending, impacts, gen+1, reviewed))
            completed = canonical(sorted(set(reviewed)))
            for rel, text in current.bodies.items():
                key = current.snapshot.notes[rel].sha
                if rel in previous.bodies and previous.snapshot.notes[rel].sha == key:
                    continue
                raw = text.encode('utf-8')
                inserted = db.execute('INSERT OR IGNORE INTO wiki_revision VALUES (?,?,?)',
                                      (key, zlib.compress(raw, 2), len(raw)))
                if not inserted.rowcount:
                    _body(db, key)  # Do not resurrect a damaged, deduplicated revision.
            db.execute('INSERT INTO wiki_checkpoint VALUES (?,?,?,?,?,?)',
                       (gen + 1, str(root), utc(), reason, current.snapshot.fingerprint,
                        canonical(current.manifest())))
            db.execute('INSERT INTO wiki_review VALUES (?,?,?,?)',
                       (gen+1, remaining, completed,
                        _checksum(gen+1, current.snapshot.fingerprint, remaining, completed)))
            if _capture(root).snapshot.fingerprint != current.snapshot.fingerprint:
                raise IntegrityError('记录期间文件发生变化，本次保存已取消。')
            return dict(generation=gen + 1, saved=True)


def history(vault, state):
    root, path = _location(vault, state)
    if not path.exists():
        return []
    with closing(open_db(path, readonly=True)) as db:
        rows = db.execute('SELECT root,generation,created,reason,fingerprint FROM wiki_checkpoint '
                          'ORDER BY generation').fetchall()
        if any(r['root'] != str(root) for r in rows):
            raise IntegrityError('该检查目录属于另一个库。')
        done = {}
        if _has_reviews(db):
            done = {r['generation']: json.loads(r['reviewed'])
                    for r in db.execute('SELECT generation,reviewed FROM wiki_review')}
        return [dict({k: r[k] for k in r.keys() if k != 'root'},
                     reviewed=done.get(r['generation'], [])) for r in rows]


def saved_paths(vault, state, generation):
    root, location = _location(vault, state)
    if not location.exists():
        raise IntegrityError('尚未留档。')
    with closing(open_db(location, readonly=True)) as db:
        row = db.execute('SELECT * FROM wiki_checkpoint WHERE generation=?', (generation,)).fetchone()
        if not row:
            raise IntegrityError('检查点不存在。')
        return sorted(_manifest(row, root))


def show(vault, state, generation, path):
    root, location = _location(vault, state)
    with closing(open_db(location, readonly=True)) as db:
        row = db.execute('SELECT * FROM wiki_checkpoint WHERE generation=?', (generation,)).fetchone()
        if not row:
            raise IntegrityError('检查点不存在。')
        manifest = _manifest(row, root)
        if path not in manifest:
            raise IntegrityError('该版没有这份笔记。')
        return _body(db, manifest[path][0])


def reuse(vault, state, path):
    """Compare an unchanged release or method with its earliest saved context."""
    root, location = _location(vault, state)
    current = _capture(root)
    if path not in current.bodies or role(path) not in ('release', 'skill'):
        raise IntegrityError('请选择现有成品或方法的相对路径。')
    if not location.exists():
        raise IntegrityError('尚未留档，无法复查依据。')
    with closing(open_db(location, readonly=True)) as db:
        db.execute('BEGIN')
        pending = [i for i in _pending(db, _saved(db, root)) if i['path'] == path]
        for row in db.execute('SELECT * FROM wiki_checkpoint ORDER BY generation'):
            old = _manifest(row, root).get(path)
            if old and old[0] == current.snapshot.notes[path].sha:
                baseline = _saved(db, root, row['generation'])
                result = compare(baseline, current)
                result['impacts'] = [i for i in result['impacts'] if i['path'] == path]
                return dict(observed_at=row['generation'], pending=pending,
                            **{role(path): path}, **result)
    raise IntegrityError('未保存过此版本的成品或方法，无法还原当时可见的材料。')


def render(report):
    lines = [f"相对第 {report['generation']} 版 · 仅供复核，不能作为事实依据"]
    if not report['generation']:
        lines.append('首次盘点。保存参考版后才会比较影响。')
    if not report['changes']:
        lines.append('本次未发现文件或已声明有效状态的变化。')
    if report['changes']:
        lines.append('\n文件与状态变化')
    for c in report['changes']:
        state = c['after'] or '已移除'
        action = {'added': '新增', 'updated': '改变', 'removed': '移除'}[c['op']]
        lines.append(f"· {action}  {c['path']}  [{state}]")
    if report['impacts']:
        lines.append('\n按引用复核 · 不代表原判断已错')
    for i in report['impacts']:
        action = '复用前检查，保留成品原版' if i['role'] == 'release' else '核对相关段落'
        version = '旧版' if i['location_version'] == 'previous' else '当前'
        lines.append(f"· {action}  {i['path']}（{version}第 {i['line']} 行）引用 {i['via']}")
    if report['pending']:
        lines.append('\n以前留档后仍待核对的引用 · 仅确认指定页面可关闭')
    for item in report['pending']:
        origin = item['generation'] - int(item['location_version'] == 'previous')
        lines.append(f"· 第 {item['generation']} 版触发  {item['path']} "
                     f"（第 {origin} 版第 {item['line']} 行）经 {item['via']}  触发源 {item['trigger']}")
    if report['leads']:
        lines.append('\n可选探索 · 仅有用词重合，无需据此改稿')
    for item in report['leads']:
        lines.append(f"· 另查线索  {item['path']}  {' / '.join(item['terms'])}")
    if report['omitted_leads']:
        lines.append(f"另有 {report['omitted_leads']} 条词面线索未展开。")
    if report['warnings']:
        lines.append('\n需留意的来源或链接')
    for item in report['warnings']:
        lines.append(f"· 注意  {item['path']}  {item['status']}  {item.get('line', '')}")
    lines.append(f"复核编号  {report['review_id']}")
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description='VAKS 个人知识工作台 · 本地版')
    commands = parser.add_subparsers(dest='action', required=True)
    for name in ('init', 'review', 'checkpoint', 'history', 'show', 'reuse'):
        command = commands.add_parser(name)
        command.add_argument('vault', type=Path)
        if name != 'init':
            command.add_argument('--state', required=True, type=Path, help='库外独立目录')
        if name == 'review':
            command.add_argument('--json', action='store_true')
        if name == 'checkpoint':
            command.add_argument('--expect', required=True)
            command.add_argument('--reason', required=True)
            command.add_argument('--reviewed', action='append', default=[], metavar='PATH',
                                 help='仅关闭点名页面的全部已核对引用，可重复指定。默认全部保留。')
        if name == 'show':
            command.add_argument('--generation', type=int, required=True)
        if name in ('show', 'reuse'):
            command.add_argument('--path', required=True)
    a = parser.parse_args()
    try:
        if a.action == 'init':
            init_vault(a.vault)
            print('已新建工作台。请从首页.md 开始。')
        elif a.action == 'review':
            report = review(a.vault, a.state)
            print(canonical(report) if a.json else render(report))
        elif a.action == 'checkpoint':
            print(canonical(checkpoint(a.vault, a.state, a.expect, a.reason, reviewed=a.reviewed)))
        elif a.action == 'reuse':
            print(canonical(reuse(a.vault, a.state, a.path)))
        elif a.action == 'history':
            print(canonical(history(a.vault, a.state)))
        else:
            sys.stdout.buffer.write(show(a.vault, a.state, a.generation, a.path).encode('utf-8'))
    except (OSError, ValueError, sqlite3.Error) as e:
        parser.error(str(e))


if __name__ == '__main__':
    main()
