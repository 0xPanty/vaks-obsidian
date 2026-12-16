"""Public invented examples supplied through the ordinary note/sync path."""
from __future__ import annotations

GROUPS=('棠露组','雨檐组','石湾组','柳帆组','芦洲组','雪雁组',
        '琼树组','枫塔组','浦桥组','蓝鲸组','风筝组','溪月组')
MAIN=GROUPS[0]
E1='评分簿索引，虹七登记在青石卷第四页。'
E2='编写台账，青石卷第四页与讲解用的白藤例完全同题。'
F='棠露组一周后换新题，有提示组答对，无提示组答错。'
Z='灰鸽邮局从明天起改用椭圆形的邮戳。'


def first(group=MAIN):
    tooth='白藤' if group==MAIN else group[:2]+'纸'
    label='虹七' if group==MAIN else group[:2]+'六'
    return [group+'，教员说明以无提示新题的表现检验独立辨别。',
            group+'，错因讲解使用'+tooth+'例，学员自行解释两个术语的区别。',
            group+'，随后学员在随堂练习'+label+'答对了辨别题。']


def start(s,group=MAIN):
    a,b,c=first(group)
    code='vol'+str(GROUPS.index(group))
    s.put(code+'a',a,project=group)
    s.put(code+'b',b,project=group)
    s.sync()
    s.put(code+'c',c,project=group)
    return s.sync()['revision']


def add(s,*texts):
    """No parent, project, change type, answer or relation supplied."""
    for text in texts:
        name={E1:'gloss',E2:'folio',F:'garden',Z:'stamp'}.get(text)
        if name is None:
            raise ValueError('该材料不在公开样本内。')
        s.put(name,text)
    return s.sync()['revision']
