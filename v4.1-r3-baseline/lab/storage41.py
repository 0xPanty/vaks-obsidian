"""Synthetic VAKS 4.0 vs 4.1 storage replay. Never opens an existing journal.

From 4.1: .venv/bin/python -B lab/storage41.py --repeat 3 > reports/storage41.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
import sqlite3
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

HERE = Path(__file__).resolve()
ROOTS = {'4.0': HERE.parents[2] / 'vaks-obsidian-v4-20261214', '4.1': HERE.parents[1]}


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def size(path):
    return path.stat().st_size if path.exists() else 0


def measure(j):
    db, path = j.db, j.path
    rows = list(db.execute('SELECT * FROM cards ORDER BY seq'))
    decoded = [j.decode(row) for row in rows]
    inv = list(db.execute('SELECT id,data FROM inventories'))
    require(len(inv) == len({tuple(c['inventory']) for c in decoded}), 'duplicate inventory')
    cards = sum(len(row['data'].encode()) for row in rows)
    shared = sum(len(k.encode()) + len(v.encode()) for k,v in inv)
    pre = {name:size(Path(str(path)+suffix)) for name,suffix in
           [('main',''), ('wal','-wal'), ('shm','-shm')]}
    require(tuple(db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()) == (0,0,0), 'checkpoint')
    require(db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok', 'SQLite integrity')
    page = db.execute('PRAGMA page_size').fetchone()[0]
    require(page * db.execute('PRAGMA page_count').fetchone()[0] == size(path), 'page count')
    return dict(cards=len(rows), versions=len(inv),
                deltas=sum(isinstance(json.loads(raw),dict) for _,raw in inv),
                cards_json_bytes=cards, inventory_keys_json_bytes=shared, payload_bytes=cards+shared,
                before_checkpoint_bytes=pre, sqlite_main_bytes=size(path), page_bytes=page,
                free_pages=db.execute('PRAGMA freelist_count').fetchone()[0])


def check_upgrade(expected_sha):
    """4.1 reader/writer on a closed 4.0 synthetic journal, after measurement."""
    from vaks.common import canonical, digest
    from vaks.indexing import index
    from vaks.loop import Loop
    from vaks.workspace import Workspace

    base = Path.cwd().resolve()
    require(base.name.startswith('vaks-storage41-'), 'not a replay directory')
    run, notes = base/'run', base/'notes'
    path = run/'learning-cost.sqlite'
    before = sha(path)
    for write in (False, True):
        ws = Workspace.open(run,semantic='off')
        app = Loop(ws,'cost',write)
        try:
            j = app.journal
            data = [canonical(j.decode(r)) for r in j.db.execute('SELECT * FROM cards ORDER BY seq')]
            require(digest(canonical(data))==expected_sha, '4.0 card decode changed')
        finally:
            app.close()
            ws.close()
        require(sha(path)==before, '4.0 database rewritten on open')
    (notes/'标本0.md').write_text('标本标签改稿，复查版。', encoding='utf8')
    index(notes,run,space='花园',frozen=False)
    ws = Workspace.open(run,semantic='off')
    app = Loop(ws,'cost',True)
    try:
        j = app.journal
        note = next(n for n in j.snap.notes.values() if n.path=='白桦.md')
        task = dict(domain='花园',topic='追加',subject='白桦节',question='白桦节入场需要什么？')
        saved = app.invoke(dict(op='learn',snapshot=j.snap.fingerprint, ledger=j.ledger(task),
                           sources=[dict(note.anchor(1,1), relative_path=note.path)],
                           outcome='candidate', **task))
        require(saved.get('saved'), '4.1 append failed')
        after = [canonical(j.decode(r)) for r in j.db.execute('SELECT * FROM cards ORDER BY seq')]
        require(data==after[:-1], 'old rows changed during append')
        measured = measure(j)
        require(measured['deltas']==1, '4.1 checkpoint not shared')
        return dict(readonly_equal=True, writer_open_unchanged=True, old_cards_equal=True, after_15=measured)
    finally:
        app.close()
        ws.close()


def read_volume(j, cached):
    """Measure SQL result payload, separately from timings. No page I/O claim."""
    sql = []
    db = j.db
    db.set_trace_callback(sql.append)
    try:
        if cached:
            list(j.rows('花园',history=True))
        else:
            [j.decode(r) for r in db.execute('SELECT * FROM cards ORDER BY seq')]
    finally:
        db.set_trace_callback(None)
    lengths = {k:len(v.encode()) for k,v in db.execute('SELECT id,data FROM inventories')}
    references = [re.search(r"id='([a-f0-9]{64})'", q)[1] for q in sql if
                  q.startswith('SELECT data FROM inventories WHERE id=')]
    require(references, 'missing inventory reads')
    cards = sum(len(row[0].encode()) for row in db.execute('SELECT data FROM cards'))
    inventory = sum(lengths[ref] for ref in references)
    return dict(inventory_reads=len(references), inventory_data_bytes=inventory,
                cards_and_inventory_data_bytes=cards+inventory)


def replay(folder, churn, version):
    from vaks.common import canonical, digest
    from vaks.indexing import index
    from vaks.learning import hash_text, scope_hash
    from vaks.loop import Loop
    from vaks.workspace import Workspace

    notes, run = folder/'notes', folder/'run'
    notes.mkdir()
    origin = notes/'白桦.md'
    origin.write_text('白桦节入场需要胸卡。\n', encoding='utf8')
    (notes/'他组.md').write_text('---\ndomain: 他组\n---\n白桦节入场需要白帽。\n', encoding='utf8')
    for i in range(15):
        (notes/f'背景{i}.md').write_text(f'书架位置在第{i}排。\n', encoding='utf8')
    for i in range(320):
        (notes/f'标本{i}.md').write_text(f'标本标签为绿叶 {i}。', encoding='utf8')

    expected, sizes, wal_growth = [], {}, []
    seconds = dict(index=0., writer_open=0., learn=0., writer_close=0., edit=0.)
    for i in range(14):
        if not i or churn:
            if churn:
                start = perf_counter()
                (notes/'标本0.md').write_text(f'标本标签为绿叶第{i}次更新。', encoding='utf8')
                seconds['edit'] += perf_counter()-start
            start = perf_counter()
            index(notes,run,space='花园',frozen=False)
            seconds['index'] += perf_counter()-start
            start = perf_counter()
            ws = Workspace.open(run,semantic='off')
            app = Loop(ws,'cost',True)
            journal = app.journal
            seconds['writer_open'] += perf_counter()-start
        try:
            snap = journal.snap
            fingerprints = sorted(hash_text([key,n.sha,n.path]) for key,n in snap.notes.items()
                                  if n.path != '他组.md')
            require(len(fingerprints)==336, 'wrong scope')
            expected.append((scope_hash(snap,'花园'),fingerprints))
            task = dict(domain='花园',topic=f'事项{i}',subject='白桦节',question='白桦节入场需要什么？')
            note = next(n for n in snap.notes.values() if n.path == origin.name)
            wal = Path(str(journal.path)+'-wal')
            previous = size(wal)
            start = perf_counter()
            saved = app.invoke(dict(op='learn', snapshot=snap.fingerprint, ledger=journal.ledger(task),
                             sources=[dict(note.anchor(1,1), relative_path=note.path)],
                             outcome='candidate', **task))
            seconds['learn'] += perf_counter()-start
            wal_growth.append(size(wal)-previous)
            require(saved.get('saved') and saved['status']=='candidate', 'candidate missing')
            if i in (0,13):
                sizes[str(i+1)] = measure(journal)
        finally:
            if churn or i==13:
                start = perf_counter()
                app.close()
                ws.close()
                seconds['writer_close'] += perf_counter()-start

    start = perf_counter()
    ws = Workspace.open(run,semantic='off')
    app = Loop(ws,'cost',False)
    j = app.journal
    seconds['reader_open'] = perf_counter()-start
    try:
        start = perf_counter()
        scan = list(j.rows('花园', history=True))
        seconds['scan'] = perf_counter()-start
        actual = [(c['scope_hash'], c['inventory']) for c,status in reversed(scan) if status=='candidate']
        require(actual==expected, 'scope or membership mismatch')
        start = perf_counter()
        rows = [j.decode(r) for r in j.db.execute('SELECT * FROM cards ORDER BY seq')]
        seconds['uncached_decode'] = perf_counter()-start
        require([(c['scope_hash'],c['inventory']) for c in rows]==expected, 'uncached decode mismatch')
        decoded = sum(len(canonical(c).encode()) for c in rows)
        read_bytes = dict(scan=read_volume(j,True), uncached_decode=read_volume(j,False))
    finally:
        start = perf_counter()
        app.close()
        ws.close()
        seconds['reader_close'] = perf_counter()-start
    seconds['total'] = sum(seconds.values())
    result = dict(ms={k:round(v*1000,3) for k,v in seconds.items()}, sizes=sizes,
                learn_wal_growth_bytes=sum(wal_growth), read_json=read_bytes,
                inventory_sequence_sha256=digest(canonical(expected)), restored_json_bytes=decoded,
                closed_run_bytes=sum(size(p) for p in run.rglob('*') if p.is_file()))
    if version=='4.0':
        original = digest(canonical([canonical(c) for c in rows]))
        command = ('import sys,json;sys.path.insert(0,sys.argv[1]);'
                   'from lab.storage41 import check_upgrade;'
                   'print(json.dumps(check_upgrade(sys.argv[2])))')
        result['upgrade_probe'] = json.loads(subprocess.check_output(
            [sys.executable, '-B', '-I', '-c', command, str(ROOTS['4.1']), original],
            cwd=folder, text=True))
    return result


def source_digests():
    return {name:{p:sha(root/'vaks'/p) for p in ('inventory.py','learning.py','loop.py','indexing.py')}
            for name,root in ROOTS.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeat',type=int,default=3)
    parser.add_argument('--worker',choices=ROOTS)
    args = parser.parse_args()
    if args.worker:
        sys.path.insert(0, str(ROOTS[args.worker]))
        results = {}
        for case in ('stable','churn'):
            with TemporaryDirectory(prefix='vaks-storage41-') as folder:
                results[case] = replay(Path(folder),case=='churn',args.worker)
        print(json.dumps(results))
        return
    require(args.repeat>=1, 'at least one pass required')
    sources = source_digests()
    runs = {name:[] for name in ROOTS}
    for i in range(args.repeat):
        for name in list(ROOTS)[::1 if i%2==0 else -1]:
            raw = subprocess.check_output([sys.executable,'-B','-I',str(HERE),'--worker',name],text=True)
            runs[name].append(json.loads(raw))
    require(sources==source_digests(), 'source changed during run')
    summary = {}
    for case in ('stable','churn'):
        summary[case] = {}
        for key in ('inventory_sequence_sha256','restored_json_bytes'):
            require(len({r[case][key] for samples in runs.values() for r in samples})==1, 'comparison mismatch')
        for name,samples in runs.items():
            sizes = [sample[case]['sizes']['14'] for sample in samples]
            fields = ('payload_bytes','sqlite_main_bytes','versions','deltas')
            values = {k:median(row[k] for row in sizes) for k in fields}
            values['closed_run_bytes'] = median(r[case]['closed_run_bytes'] for r in samples)
            values['median_ms'] = {k:median(r[case]['ms'][k] for r in samples) for k in samples[0][case]['ms']}
            summary[case][name] = values
    print(json.dumps(dict(repetitions=args.repeat, python=sys.version.split()[0], sqlite=sqlite3.sqlite_version,
                          sha256=sha(HERE), module_sha256=sources, summary=summary, runs=runs),
                     indent=2,ensure_ascii=False))


if __name__ == '__main__':
    main()
