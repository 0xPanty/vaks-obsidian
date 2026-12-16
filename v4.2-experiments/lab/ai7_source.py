"""One-line, immutable fictional bodies. Preserve host anchors across ranking and citing."""
from dataclasses import replace
from contextlib import contextmanager

from lab.ai4_safety import opened
from lab.ai5_run import project
from lab.ai5_wire import check
from lab.ai6_select import rank
from lab.ai7_cases import BOOKS
from vaks.folio42 import Grant, catalogue, readable
from vaks.lens42 import validate_judgement
from vaks.policy import validity


def sync(s, key, version):
    title, before, delta, corrections, withdrawn = BOOKS[key]
    for i in (list(delta)+withdrawn if version else list(before)):
        label, text = (before | delta)[i]
        fields = {}
        if version and i in withdrawn:
            fields['status'] = 'withdrawn'
        if i in corrections:
            fields['supersedes'] = corrections[i]
        s.put(i, text, project=title, type='script', title=label, **fields)
    s.sync()


@contextmanager
def current(b, key):
    grant = Grant(BOOKS[key][0], 'fiction')
    with b._access():
        b._project()
        cat = catalogue(b, grant)
        sheets = {sh.anchor['doc_id']: sh for sh in cat.sheets}
        check(not cat.blocked and len(sheets) == len(cat.sheets)
              and all(sh.page.role == 'fiction' for sh in cat.sheets), 'ambiguous_source')
        yield sheets


def inventory(b, key, version):
    _, before, delta, replacements, withdrawn = BOOKS[key]
    expected = dict(before)
    if version:
        expected.update(delta)
        for old in list(replacements.values())+withdrawn:
            del expected[old]
    with current(b, key) as sheets:
        check(expected == {i:(s.page.label,s.page.text) for i,s in sheets.items()}, 'fixture_changed')
        return {i:dict(id=i, title=s.page.label, text=s.page.text, line=s.anchor['start'],
                       anchor=s.anchor) for i,s in sheets.items()}


@contextmanager
def edition(key, version):
    with project() as s:
        for v in range(version+1):
            sync(s, key, v)
        with opened(s) as b:
            yield b, inventory(b, key, version)


def material(pool, ids):
    return [{k:v for k,v in pool[i].items() if k!='anchor'} for i in ids]


def shortlist(pool, query):
    from vaks.lens42 import Page
    # Stable mNN or sNN sorts in document order. For exact AI6 tie-breaks
    # use the in-snapshot rN and translate back only at the boundary.
    keys = {'r'+str(n):i for n,i in enumerate(pool,1)}
    pages = [Page(tag,pool[i]['title'],pool[i]['text'],'fiction') for tag,i in keys.items()]
    hits = [keys[r] for r in rank(pages,query)]
    return list(dict.fromkeys(hits+list(pool)))[:5]


def verify(b, key, delivered, answer):
    """Check the cited physical lines, never guess what a claim means."""
    refs = answer.get('cite')
    errors = []
    with current(b, key) as sheets:
        if not isinstance(refs,list) or not refs or not all(type(i) is str for i in refs):
            return ['缺少原件编号']
        pages = []
        for i in refs:
            if i not in sheets:
                errors.append(i+' 不在有效目录')
                continue
            if i not in delivered:
                errors.append(i+' 未读原件')
                continue
            sh, row = sheets[i], delivered[i]
            if sh.anchor != row['anchor'] or row['text'] != sh.page.text:
                errors.append(i+' 原件版本或位置改变')
                continue
            note = b.snap.verify(row['anchor'])
            if validity(note) != 'no_explicit_exclusion' or not readable(b,sh.anchor):
                errors.append(i+' 当前不可用')
                continue
            pages.append(replace(sh.page,id=i))
        if not errors:
            # A citation to one atomic document expands to its entire physical line.
            try:
                validate_judgement(pages,dict(decision='value',answer=answer.get('answer'),
                    quotes=[dict(id=p.id,quote=p.text) for p in pages]))
            except (ValueError, TypeError):
                errors.append('回答或原文定位无效')
    return errors
