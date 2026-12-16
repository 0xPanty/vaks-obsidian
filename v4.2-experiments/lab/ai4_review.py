"""Fictional, local rule reader for mechanism tests. Never a system policy.

Only the current packet reaches this adapter. It has no fixture/scoring import.
It recognises a small controlled vocabulary, not arbitrary Chinese.
"""
from __future__ import annotations


def verdict(source):
    text = source['text']
    last = next(l for l in reversed(text.splitlines()) if l.strip())
    row = dict(quote=last[-90:], role='unknown')
    if '另验' in last:
        row.update(role='limit')
    elif '统一取消' in last or '全场暂停' in last:
        row.update(role='cancel')
    elif '取件点设在' in last:
        row.update(role='value',value=last.split('设在')[-1].strip('。'))
    elif '须同时满足' in last or '两项' in last and '开放' in last:
        row.update(role='rule' if '即可' in last else 'necessary',
                   needs=['开放','凭证'])
    elif '恢复开放' in last or '展室开放' in last:
        row.update(role='met',key='开放')
    elif '闭门' in last:
        row.update(role='failed',key='开放')
    elif '名册生效' in last or '预约有效' in last:
        row.update(role='met',key='凭证')
    elif '名册尚待核实' in last or '预约尚待核实' in last:
        row.update(role='missing',key='凭证')
    elif '票务附页' in last or '将带' in last:
        row.update(role='apart')
    elif '撤去' in last:
        row.update(role='withdraw')
    if 'replaces' in source and row['role'] not in ('apart','unknown','missing'):
        row['replaces']=source['replaces']
    return row


def inspect(p):
    if p.get('stage')!='inspect':
        raise ValueError('只接收核对请求。')
    checks={t:verdict(m) for t,m in p['materials'].items()}
    for t,r in checks.items():
        if '现已恢复开放' in r['quote'] and not r.get('replaces'):
            old=[u for u,v in checks.items() if '展室闭门' in v['quote']]
            if old:
                r.update(replaces=old,transition='现已恢复开放')
    return dict(checks=checks)
