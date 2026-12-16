"""Fictional timeline adapter to the AI7/VAKS host. No ranking or semantic rules."""
from contextlib import contextmanager
import re

from lab.ai4_safety import opened
from lab.ai5_run import project
from lab.ai5_wire import check
from lab.ai7_source import material, verify, BOOKS
from lab.ai9_cases import STREAMS
from vaks.folio42 import Grant, catalogue, readable
from vaks.policy import validity

# Markdown source marks. Multiple IDs in one bracket are also accepted.
ID = re.compile(r'(?<![a-zA-Z0-9])([a-zA-Z]+[0-9]+)(?![a-zA-Z0-9])')


def refs(text):
    pairs = []
    for bracket in re.findall(r'\[([^\[\]\n]+)\]|【([^【】\n]+)】', text):
        body = ''.join(bracket).strip()
        for match in ID.finditer(body):
            past = body.startswith('旧') or body[:match.start()].rstrip().endswith('旧')
            pairs.append(('past' if past else 'now', match[1]))
    return pairs


def marks(wiki):
    return {name:refs(txt) for name,txt in wiki.items() if name != 'log'}


def originals(key, t):
    _,batches,_,_ = STREAMS[key]
    return [dict(id=i,title=title,text=text) for batch in batches[:t]
            for i,(title,text) in batch.items()]


@contextmanager
def host(key,t):
    """Archive already admitted grant snapshots, then evaluate current metadata.
    The experiment grants historical reading separately from current evidence use.
    """
    title,batches,repl,withdraw = STREAMS[key]
    grant = Grant(title,'fiction')
    archive = {}
    with project() as s:
        for batch in batches[:t]:
            if not batch:
                continue
            for i,(name,txt) in batch.items():
                fields = {'supersedes':repl[i]} if i in repl else {}
                s.put(i,txt,project=title,type='script',title=name,**fields)
                if i in withdraw:
                    old = withdraw[i]
                    s.put(old,archive[old]['text'],project=title,type='script',
                          title=archive[old]['title'],status='withdrawn')
            s.sync()
            with opened(s) as b, b._access():
                b._project()
                pool = catalogue(b,grant)
                check(not pool.blocked and not pool.future,'blocked')
                current = {}
                for sh in pool.sheets:
                    i = sh.anchor['doc_id']
                    note = b.snap.verify(sh.anchor)
                    check(grant.admits(note) and sh.page.role=='fiction' and
                          validity(note)=='no_explicit_exclusion' and readable(b,sh.anchor)
                          and i not in current, 'admission')
                    row = dict(id=i,title=sh.page.label,text=sh.page.text,
                               line=sh.anchor['start'],anchor=sh.anchor,revision=sh.revision)
                    check(row==archive.setdefault(i,row),'changed_immutable_source')
                    current[i] = row
        check(originals(key,t)==[{k:r[k] for k in ('id','title','text')}
                                 for r in material(archive,[x['id'] for x in originals(key,t)])],
              'archive_or_scope_mismatch')
        # Supply just the title to AI7's verification routine. Never the scoring key.
        check(key not in BOOKS,'name_conflict')
        BOOKS[key] = (title,)
        try:
            with opened(s) as b:
                with b._access():
                    b._project()
                    records = {}
                    for i,row in archive.items():
                        note = b.snap.notes[i]
                        check(grant.admits(note),'scope')
                        records[i] = dict(validity=validity(note),active=i in current,
                                          same_anchor=note.anchor(row['line'],row['line'])['source_sha256']
                                          ==row['anchor']['source_sha256'])
                def inspect(parts):
                    checks = []
                    for name,pairs in parts.items():
                        for use,i in sorted(set(pairs)):
                            if use=='past':
                                errors = [] if i in archive else ['不在可查历史']
                            else:
                                errors = verify(b,key,archive,dict(answer='定位',cite=[i]))
                            checks.append(dict(page=name,id=i,use=use,errors=errors))
                    return checks
                yield dict(archive=archive,records=records),inspect
        finally:
            del BOOKS[key]


def alerts(rows):
    return sorted({r['id']+' '+e for r in rows for e in r['errors']})
