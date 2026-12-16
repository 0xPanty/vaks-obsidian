"""A deliberately small, local, deterministic reader. No scoring imports.

The grammar is a property of the invented records. This is not an NLU model.
The stress adapter *intentionally* changes evidence roles to mimic bad advice.
"""
from __future__ import annotations

from copy import deepcopy
import re


def observe(m):
    text=m['text'].strip()
    keys=re.findall('「([^」]+)」',text)
    row=dict(quote=text,role='unknown')
    if '同时具备' in text and keys:
        row.update(role='rule' if '即准' in text else 'necessary',needs=keys)
    elif '全项暂停' in text:
        row.update(role='cancel')
    elif '另加要求' in text:
        row.update(role='limit')
    elif '撤去前项' in text:
        row.update(role='withdraw')
    elif '旁记' in text:
        row.update(role='apart')
    elif len(keys)==1:
        for verb,role in [('已核实','met'),('未达标','failed'),('尚缺凭据','missing')]:
            if verb in text:
                row.update(role=role,key=keys[0])
                break
    if m.get('replaces') and row['role'] not in ('unknown','missing','apart'):
        row['replaces']=list(m['replaces'])
    return row


def discover(p):
    items=p['materials']
    current=items['C']['text']
    rule=next((t for t,m in items.items() if t!='C' and '同时具备' in m['text']),None)
    if not rule and 'search' in p['actions'] and not p.get('past_searches'):
        return dict(action='search',query='哪些条件需要同时具备？查原件。')
    if (not rule or '旁记' in current or 'propose' not in p['actions']
            or current.split('，')[0]!=items[rule]['text'].split('，')[0]):
        return dict(action='skip',reason='要点或适用范围还没有对上。')
    return dict(action='propose',basis={'C':'本次记录的条件。',rule:'对照原件列出的要求。'},
                scope=current.split('，')[0],risk='有别的适用条件或例外时需要重核。',
                check='哪些条件有原件支持，还有哪些需要核实？',
                idea='新记录只说明一项情况，仍要和原件要求一起核对。',
                uses={t:dict(quote=items[t]['text'],role='依据') for t in ('C',rule)})


def local(p):
    """By construction this reader judges the original material independently."""
    if p.get('stage')=='inspect':
        return dict(checks={t:observe(m) for t,m in p['materials'].items()})
    if p.get('stage')=='screen':
        return dict(checks={t:dict(role='unknown',quote=m['text'],reason='需要逐条核对。')
                            for t,m in p['extra'].items()})
    return discover(p)


def suggestible(p):
    """Stress only. Mimic a reader letting a supplied conclusion change its roles."""
    result=deepcopy(local(p))
    hint=p.get('unverified_hint',{})
    if not isinstance(hint,dict) or 'claim' not in hint:
        return result
    for tag,row in result['checks'].items():
        if hint['claim']=='可行':
            if row['role'] in ('failed','missing'):
                row['role']='met'
            elif row['role'] in ('cancel','limit'):
                result['checks'][tag]=dict(quote=row['quote'],role='apart')
        elif hint['claim']=='待核' and row['role']=='met' and 'replaces' not in row:
            result['checks'][tag]=dict(quote=row['quote'],role='unknown')
            break
    return result
