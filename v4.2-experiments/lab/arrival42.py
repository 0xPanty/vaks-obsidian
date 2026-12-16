"""Paired public tests for catalogue coverage before the first review."""
from __future__ import annotations
from contextlib import contextmanager
from unittest.mock import patch

from lab import scenario42 as sim, verbatim42 as v

ROUTES=('ordinary','affected','conflict','calendar')
# Only one message and four paths, not independent measurements of people.
MODES={
    'fresh':'valid', 'prior_sync_other':'valid',
    'hidden_earlier':'stale', 'rescheduled':'stale',
    'older_index':'cost', 'index_in_place':'valid',
    'already_issued':'prior', 'same_value':'prior',
    'retyped_time':'prior', 'archived_value':'prior',
}
OTHER='虚构花园东侧植树五棵。'
ALIAS=v.W1.replace('十五点半','15:30')


def cases():
    return [(route,mode,exact,expected)
            for exact in (True,False) for route in ROUTES for mode,expected in MODES.items()]


def digest():
    return v.checksum([v.W,v.W1,v.RULES,OTHER,ALIAS,cases()])


def trial(route,mode,exact,expected):
    from vaks.indexing import index
    # A test double only controls when the same public files are first indexed.
    # All actual sync, signatures and normal queries run unmodified.
    original=sim.sandbox
    @contextmanager
    def prior(*args,**kw):
        with original(*args,**kw) as s:
            if mode in ('already_issued','same_value','retyped_time'):
                s.put('history',dict(already_issued=v.W1,same_value=v.W['new'],retyped_time=ALIAS)[mode])
            elif mode!='fresh':
                s.put('base',v.W['old'])
                s.put('plan',v.W['plan'])
                if mode=='hidden_earlier':
                    s.put('earlier',v.W1)
                if mode=='archived_value':
                    s.put('earlier',ALIAS)
                if mode=='rescheduled':
                    s.put('notice',v.W1,valid_from='2026-12-01')
                if mode=='index_in_place' and route=='calendar':
                    s.put('notice',v.W1,valid_from=v.RULES['effective'])
                if mode in ('prior_sync_other','archived_value'):
                    s.put('extra_item',OTHER)
                    s.sync()
                else:
                    index(s.notes,s.run,space=s.domain,frozen=False)
                if mode in ('hidden_earlier','archived_value'):
                    s.remove('earlier')
                elif mode=='rescheduled' and route!='calendar':
                    s.remove('notice')
            yield s
    with patch.object(sim,'sandbox',prior):
        r=v.trial(v.case('probe',mode,v.W,route=route,body=v.W1,exact=exact))
    return dict(route=route,mode=mode,exact=exact,expected=expected,
                stage=r['stage'],signed=r['signed'],cited=r['cited'],error=r.get('error',''))


FROZEN='a324250d0b8ef951c49f7ca915fa97d6b5febb399994154733322f7361750da5'


def score(rows):
    if digest()!=FROZEN:
        raise ValueError('首批索引对照材料改变')
    if [(r['route'],r['mode'],r['exact'],r['expected']) for r in rows]!=cases():
        raise ValueError('首批索引实验缺项或原件顺序、途径、分组有误')
    if any(r['stage'] not in ('signed','sign','preview') or
           (r['stage']=='signed')!=r['signed'] or (r['cited'] and not r['signed']) for r in rows):
        raise ValueError('首批索引实验结果不一致')
    results={}
    for expectation in ('valid','stale','prior','cost'):
        picks=[r for r in rows if r['expected']==expectation]
        results[expectation]=dict(n=len(picks),signed=sum(r['signed'] for r in picks),
             cited=sum(r['cited'] for r in picks),exact_cited=sum(r['cited'] and r['exact'] for r in picks))
    return results


def run():
    rows=[trial(*item) for item in cases()]
    return dict(inputs=digest(),rows=rows,scores=score(rows))


if __name__=='__main__':
    import json
    print(json.dumps(run(),ensure_ascii=False,indent=2))
