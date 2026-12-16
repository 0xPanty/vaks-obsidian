"""Paired development probes. Only temporary fictitious notes are indexed.

From project root, run .venv/bin/python -B lab/relations41.py
Print JSON to stdout; caller may save a new copy for comparison.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from reports.negative.probe import BUDGET, CASES, DOMAIN, Case
from vaks.arrival_context import supplement
from vaks.association import discover
from vaks.common import canonical, digest
from vaks.indexing import index
from vaks.learning import text_of
from vaks.planning import Request
from vaks.relations import assess
from vaks.reviewed import ReviewMap
from vaks.workspace import Workspace, state

# Development contrasts, not a blind test. Missing, wrong or merely suggestive
# fragments cannot replace required material. In the correction control the
# same organisation intentionally speaks about a different activity.
NEW = (
    Case('机构', '松波协会周末开放的入场规定与门票价格。',
         '松波协会周末开放须出示会员证。','松波协会周末开放门票三元。',
         '银穗协会周末开放门票三元。','银穗协会周末开放须出示会员证。'),
    Case('事项编号', '事项编号：M30。漂流营每日开放时段及年龄限制。[[a]] [[b]]',
         '事项编号：M30。漂流营每日开放十小时。','事项编号：M30。漂流营参加者需年满十岁。',
         '事项编号：M31。漂流营参加者需年满十岁。'),
    Case('不同班别', '飞桨队甲班周二集合地点和寄存地点。',
         '飞桨队甲班周二集合地点为东门。','飞桨队甲班周二寄存地点为山脚。',
         '飞桨队乙班周二寄存地点为山脚。','飞桨队乙班周二集合地点为东门。'),
    Case('版别', '白石票价表第三版。查票价和入场年龄。[[a]] [[b]]',
         '白石票价表第三版，门票九元。','白石票价表第三版，六岁起可入场。',
         '白石票价表第二版，六岁起可入场。'),
    Case('罕见例外', '鹦鹉园通行证用于进门和免票。[[a]] [[b]]',
         '鹦鹉园持证者凭卡入场。','仅限蓝羽义工使用。夜宿免票是例外。',
         '鹦鹉园夜宿免票参阅附件，附件遗失。'),
    Case('同主体更正', '冰花社课后讲评的日期和场地。[[a]] [[b]]',
         '冰花社课后讲评周日举行。','冰花社课后讲评场地更正为大楼前庭。',
         '冰花社自行车赛场地更正为大楼前庭。'),
    Case('跨期对照', '比较港湾展东区和西区的接待方式。[[a]] [[b]]',
         '港湾展东区可自行入内。','港湾展西区集合后进场。',None),
    Case('课号', 'ZZA3120 reading period and allowed tools.',
         'ZZA3120 reading period is ten minutes.', 'ZZA3120 allowed tools include a ruler.',
         'ZZB3120 allowed tools include a ruler.', 'ZZB3120 reading period is ten minutes.'),
    Case('双语近词', '彩石街花店课程提交个人报告有截止日期和字数要求。',
         'Gem Florists individual report submission deadline is July.',
         'Gem Florists individual report length is 90 words.',
         'River Transit individual report length is 90 words.',
         'River Transit individual report submission deadline is July.'),
    Case('误链接', '茶苗馆访客需准备什么衣物和证件？[[a]] [[b]]',
         '访客须穿长袖。','出示身份证明。','游泳班提供毛巾。'),
    Case('限定年度', '2027年绿梅之夜儿童折扣票领取地点和时段。',
         '绿梅之夜儿童折扣票每日十点发放。','绿梅之夜儿童折扣票在剧场领取，仅限2027年有效。',
         '绿梅之夜儿童折扣票在剧场领取，仅限2024年有效。'),
    Case('季别', '岩画课程夏季班的签到规则和课次安排。',
         '岩画课程夏季班每周上课两次。','岩画课程夏季班上课前签到。',
         '岩画课程秋季班上课前签到。','岩画课程秋季班每周上课两次。'),
)


def run(case, negative):
    bodies = {'seed':case.c, 'a':(case.a_negative if negative else None) or case.a,
              'b':case.b_negative if negative else case.b}
    needed = {'a','b'} if not negative else (set() if case.a_negative else {'a'})
    row = dict(case=case.label,negative=negative,required=sorted(needed))
    with TemporaryDirectory(prefix='vaks-rel41-') as tmp:
        notes = Path(tmp)/'notes'
        notes.mkdir()
        for key,body in bodies.items():
            if body is not None:
                domain = case.negative_domain if key=='b' and negative else DOMAIN
                (notes/(key+'.md')).write_text(
                    f'---\nvaks_id: {key}\ndomain: {domain}\n---\n{body}\n',encoding='utf-8')
        path = Path(tmp)/'db'
        index(notes,path,space=DOMAIN,semantic=False,frozen=False)
        with Workspace.open(path,semantic='off',read_only=True) as ws:
            results = discover(ws,DOMAIN,['seed'],max_chars=BUDGET)
            assert len(results['proposals'])<=1
            p = next(iter(results['proposals']),None)
            def stats(p):
                if not p:
                    return dict(got=[],wrong=[],chars=0,packet=0,bytes=0)
                got = {r['doc_id'] for r in p['related']}
                assert got <= {'a','b'}
                shown = deepcopy(p)
                for r in [shown['trigger'],*shown['related']]:
                    ws.snapshot.verify(r)
                    r['text'] = text_of(ws.snapshot,r)
                    assert bodies[r['doc_id']] == r['text']
                chars = sum(len(r['text']) for r in [shown['trigger'],*shown['related']])
                assert chars<=BUDGET
                serialized = canonical(shown)
                return dict(got=sorted(got),wrong=sorted(got-needed),chars=chars,
                            packet=len(serialized),bytes=len(serialized.encode('utf-8')))
            row.update(primary=stats(p),fast_read_chars=0,checked_chars=0,kind=None,decisions=[],withheld_bytes=0)
            if p:
                with state(ws.run,ws.snapshot) as (_,history):
                    view = ReviewMap(history,Request(question='现行记录', mode='requirements', domain=DOMAIN))
                    audit = supplement(ws,DOMAIN,view,p,BUDGET)
                row['fast_read_chars'] = audit['read_chars']
            row['before'] = stats(p)
            if p:
                result = assess(ws,DOMAIN,p)
                assert result['read_chars']==row['before']['chars']
                assert p['primary_count']==sum(r['keep'] and r['doc_id'] in row['primary']['got']
                                               for r in result['links'])
                assert result['emit']==bool(p['related'])
                row.update(checked_chars=result['read_chars'],kind=result['kind'],decisions=result['links'])
                if result['emit']:
                    p['assessment'] = result
                else:
                    row['withheld_bytes']=len(canonical(dict(doc_id='seed',assessment=result)).encode())
                    p=None
            row['after'] = stats(p)
    return row


def summarize(rows):
    pos = [r for r in rows if not r['negative']]
    neg = [r for r in rows if r['negative']]
    out = dict(positives=len(pos), negatives=len(neg), no_support=sum(not r['required'] for r in neg),
               fast_read_chars=sum(r['fast_read_chars'] for r in rows),
               checked_chars=sum(r['checked_chars'] for r in rows),
               withheld_bytes=sum(r['withheld_bytes'] for r in rows),
               categories=dict(Counter(r['kind'] or 'absent' for r in rows)))
    for stage in ['primary','before','after']:
        out[stage] = dict(positive_pairs=sum(len(r[stage]['got'])==2 for r in pos),
                          negative_pairs=sum(len(r[stage]['got'])==2 for r in neg),
                          any_wrong=sum(bool(r[stage]['wrong']) for r in neg),
                          no_support_emit=sum(not r['required'] and bool(r[stage]['got']) for r in neg),
                          valid_single=sum('a' in r[stage]['got'] and bool(r['required']) for r in neg),
                          positives_chars=sum(r[stage]['chars'] for r in pos),
                          negatives_chars=sum(r[stage]['chars'] for r in neg),
                          packet_chars=sum(r[stage]['packet'] for r in rows),
                          packet_bytes=sum(r[stage]['bytes'] for r in rows))
    return out


if __name__=='__main__':
    data={'sha256':{f:digest((ROOT/f).read_bytes()) for f in (
        'vaks/relations.py','lab/relations41.py','reports/negative/probe.py',
        'vaks/association.py','vaks/arrival_context.py')}}
    for name,cases in [('development40',CASES),('development41',NEW)]:
        items=[run(c,n) for c in cases for n in [False,True]]
        data[name] = dict(summary=summarize(items),rows=items)
    print(json.dumps(data,ensure_ascii=False,indent=2))
