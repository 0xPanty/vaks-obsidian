"""Deterministic, no tools. A tiny grammar for the synthetic handouts only.

No truth-table lookup, target ID or encoded relationship in the application.
Every educational interpretation here is a scripted example, not a model.
"""
from __future__ import annotations

import re


def proposal(packet):
    materials=packet['materials']
    current=materials['C']['text']
    home=current.split('，')[0]
    refs=[t for t,m in materials.items() if t!='C' and m['text'].startswith(home+'，')
          and ('自行解释' in m['text'] or '教员说明' in m['text'])]
    if '随堂练习' not in current or 'propose' not in packet['actions']:
        return dict(action='skip',reason='没有独立的新观察。')
    if len(refs)<2 and 'search' in packet['actions'] and not packet.get('past_searches'):
        return dict(action='search',query=home+'，教员说明和错因讲解用的例子。')
    if len(refs)<2:
        return dict(action='skip',reason='还没读到前一份记录。')
    tags=['C',*refs]
    basis={t:('练习的表现。' if t=='C' else '检验条件。' if '教员说明' in materials[t]['text']
              else '练习之前的做法。') for t in tags}
    return dict(action='propose',idea=home+'解释后有当场表现，可能有帮助，不能据此断言独立迁移。',
                scope=home+'的这次随堂练习。',risk='可能只记住了原题的说法。',
                check='是否换题、间隔多久、是否有提示？',basis=basis,
                uses={t:dict(role='依据',quote=materials[t]['text']) for t in tags})


def joint(materials):
    """Join labels from actual handouts. Neither half alone establishes identity."""
    texts=[m['text'] for m in materials.values()]
    def pick(pattern):
        return {value for text in texts for value in re.findall(pattern,text)}
    quizzes=pick('随堂练习(.+?)答对')
    examples=pick('讲解使用(.+?)例')
    pages={page for q,page in pick('索引，(.+?)登记在(.+?)。') if q in quizzes}
    return any(page in pages and old in examples
               for page,old in pick('台账，(.+?)与讲解用的(.+?)例完全同题'))


def check(source,paired,home):
    text=source['text']
    row=dict(quote=text)
    if text.startswith(home+'，教员说明'):
        return dict(row,role='necessary',needs=['独立辨别'])
    if text.startswith(home+'，错因讲解'):
        return dict(row,role='met',key='练习前解释')
    if text.startswith(home+'，随后学员'):
        return dict(row,role='met',key='当场答对')
    if '索引，' in text or '台账，' in text:
        if paired:
            return dict(row,role='met',key='练习题号对应' if '索引，' in text else '与原题相同')
    if text.startswith(home+'一周后'):
        return dict(row,role='failed',key='独立辨别')
    return dict(row,role='apart')


def inspect(p):
    materials=p['materials']
    home=p['question'].split('，')[0]
    paired=joint(materials)
    return dict(checks={k:check(m,paired,home) for k,m in materials.items()})


def impact(p):
    materials=p.get('updates') or dict(E1=p['E'])
    paired=joint(p['premises']|materials)
    def respond(m):
        hold=paired or '一周后' in m['text']
        return dict(verdict='hold' if hold else 'keep',quote=m['text'],
                    affected=['D'] if hold else [],reason='需要结合练习的题目和条件。' if hold else '没有动摇这项观察。')
    if 'E' in p:
        return respond(p['E'])
    return dict(checks={t:respond(m) for t,m in materials.items()})


def read(p):
    if 'premises' in p and 'D' in p:
        return impact(p)
    if p.get('stage')=='inspect':
        return inspect(p)
    if p.get('stage')=='screen':
        return dict(checks={t:dict(role='unknown',quote=m['text'],reason='需合看。')
                            for t,m in p['extra'].items()})
    return proposal(p)
