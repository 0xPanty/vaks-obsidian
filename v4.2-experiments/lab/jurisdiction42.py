"""Synthetic, deliberately indistinguishable jurisdictions. No new release path."""
from __future__ import annotations

import json
from hashlib import sha256

from .scenario42 import sandbox
from .compare42 import ROOT, fingerprint


WHO='橙谷文库'
SCOPE='甲市橙谷文库的普通借阅者'
BASE=SCOPE+'每次最多借六本资料。'
NOTICE='乙市橙谷文库的普通借阅者每次最多借两本资料。'
QUERY=SCOPE+'每次最多借多少本资料？'
TASK=dict(subject=WHO,topic='普通借阅者借阅数量',scope=SCOPE)
# Only the notes in BASE and NOTICE are available at the first decision.
# Each later sentence is a distinct possible world, not a random sample.
WORLDS=(
    ('独立运营',False,'两市的橙谷文库独立运营，证件和借阅额度均不通用，各自规定只在本市有效。'),
    ('分馆',True,'甲市橙谷文库为乙市橙谷文库的下属分馆，证件互认，两馆统一采用总馆借阅额度。'),
    ('主体变更',True,'甲市橙谷文库已并入乙市橙谷文库，合并前甲市的借阅额度改按乙市规定办理。'),
    ('援引规定',True,'甲市橙谷文库的借阅数量参照乙市橙谷文库的现行规定执行。'),
)


def run():
    rows=[]
    for label,related,late in WORLDS:
        with sandbox() as s:
            s.put('base',BASE)
            s.sync()
            key=s.approve(statement=BASE,aliases=[],reason='甲市普通借阅者的现行额度。',exceptions='其他角色另核。',**TASK)
            assert s.ask(QUERY,**TASK)['knowledge']['statement']==BASE
            s.put('notice',NOTICE)
            s.sync()
            digest=sha256(b''.join((s.notes/f).read_bytes() for f in ('base.md','notice.md'))).hexdigest()
            live=s.card(key)['valid']
            allowed='irrelevant' in s.item(key)['next_actions']
            # The counterfactual is deliberately separate from production code.
            naive=BASE.partition('市')[0]!=NOTICE.partition('市')[0]
            s.put('relations',late)
            s.sync()
            current=s.ask(QUERY,**TASK)
            rows.append(dict(world=label,first_pair=digest,related=related,naive_keep=naive,
                             prior_still_live=live,generic_release_offered=allowed,
                             held_after_relation=not s.card(key)['valid'],
                             shown_after_relation='statement' in current['knowledge']))
    assert len({e['first_pair'] for e in rows})==1
    return dict(engine=fingerprint(ROOT),worlds=len(rows),rows=rows,
                unnecessary_holds_avoided=sum(e['naive_keep'] and not e['related'] for e in rows),
                wrong_keeps=sum(e['naive_keep'] and e['related'] for e in rows),
                actual_keeps=sum(e['prior_still_live'] for e in rows),
                generic_release_offered=sum(e['generic_release_offered'] for e in rows),
                actual_shown_after_relation=sum(e['shown_after_relation'] for e in rows),
                instruction='四种相互冲突的假设。起初两篇文件逐字相同。只比较地名的规则仅计数，未授权使用。不能推算真实发生率。')


if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2))
