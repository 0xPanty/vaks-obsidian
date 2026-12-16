"""Controlled revision reader, separate from the pre-extension bridge control."""
from __future__ import annotations

from lab.ai4_pro_reader import check,joint,read


def infer(texts):
    home=next((m['text'].split('，')[0] for m in texts.values() if '教员说明' in m['text']),'')
    paired=joint(texts)
    delayed=any(m['text'].startswith(home+'一周后') for m in texts.values())
    return home,paired,delayed


def revise(p):
    materials=p['materials']
    home,paired,delayed=infer(materials)
    if p['stage']=='impact':
        checks=[]
        for tag,m in materials.items():
            text=m['text']
            hold=tag in p['changed'] and (text.startswith(home+'一周后') or
                     paired and ('索引，' in text or '台账，' in text))
            checks.append(dict(id=tag,quote=text,verdict='hold' if hold else 'keep',
                               affected=['D'] if hold else [],
                               reason='影响换题、延迟或提示条件。' if hold else '不改变原核查条件。'))
        return dict(checks=checks)
    if not home or not paired:
        return dict(action='uncertain',reason='无法核对练习底稿。')
    if delayed:
        scope=home+'有提示的延迟表现。'
        idea='换题一周后，有提示才答对，独立辨别仍无充分支持。'
        reason='随堂练习是原题，后测换了题，提示组与无提示组表现不同。'
    else:
        scope=home+'只证明原题表现。'
        idea='练习与讲解是同一道题，尚未验证换题后能否独立辨别。'
        reason='评分簿把练习号连到底稿，编写台账表明它与讲解例完全相同。'
    uses={}
    basis={}
    for t,m in materials.items():
        row=check(m,paired,home)
        if row['role']!='apart':
            uses[t]=dict(role='限制' if row['role']=='failed' else '依据',quote=m['text'])
            basis[t]=row.get('key','检验要求')
    return dict(action='revise',reason=reason,scope=scope,idea=idea,basis=basis,uses=uses,
                risk='题型熟悉程度、提示语和分组也可能影响结果。',
                check='在没有提示的新题上能否独立解释并作答？')


def local(p):
    if p.get('stage') in ('impact','revise'):
        return revise(p)
    return read(p)
