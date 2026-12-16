"""Supplemental scope/edition probes that run both before and after the repair.

These are synthetic development cases. The callbacks know only the grammar of
these notes. Clock changes are confined to lab.scenario42.
"""
from __future__ import annotations

from time import perf_counter_ns

from lab.ai4_safety import sandbox,opened
from lab.scenario42 import ROOT,as_day
from vaks import ai4
from vaks.common import canonical
from vaks.ideas42 import Experiment


def query(s,reader,project,question=None,*,world='real',**dates):
    timer=perf_counter_ns()
    with opened(s) as b:
        request=dict(operation='ask',question=question or project+'，具体条件如何？',
                     scope=dict(project=project,world=world,**dates))
        row=ai4.run(b,request,reader)
        shown=ai4.present(b,row)
    control=row.get('inspection',{})
    return dict(status=shown.get('status'),answer=shown.get('answer'),result=shown.get('result'),
                gaps=shown.get('gaps'),seen=[a['doc_id'] for a in row.get('anchors',{}).values()],
                sources=[dict(doc=x['anchor']['doc_id'],line=x['anchor']['start'],
                              quoted=x.get('quote')) for x in shown.get('sources',[])],
                families=control.get('source_families'),folded=control.get('retired_copies'),
                context_hash=control.get('context_hash'),authority=shown.get('fact_authority'),
                calls=row['cost']['calls'],input_bytes=row['cost']['input_bytes'],
                output_bytes=row['cost']['output_bytes'],elapsed_us=(perf_counter_ns()-timer)//1000)


def copy_reader(p,*,wrong=False):
    checks={}
    for tag,m in p['materials'].items():
        text=m['text']
        item=dict(quote=text)
        if text.startswith('章程'):
            item.update(role='rule',needs=['甲','乙'])
        elif text.startswith('乙'):
            item.update(role='met',key='乙')
        elif text.startswith('收回'):
            item.update(role='withdraw',replaces=m['replaces'])
        else:
            item.update(role='met',key='乙' if wrong and
                        any(c.get('key')=='甲' for c in checks.values()) else '甲')
            if m.get('replaces'):
                item.update(replaces=m['replaces'])
        checks[tag]=item
    return dict(checks=checks)


def copies():
    with sandbox() as s:
        p='青堤作坊'
        body='甲入口条件已满足。'
        for k,t in [('a',body),('copy',body),('rule','章程要求甲乙同时满足才可以入内。')]:
            s.put(k,t,project=p)
        s.sync()
        out=dict(only_copy=query(s,copy_reader,p),inconsistent=query(s,lambda r:copy_reader(r,wrong=True),p))
        s.put('b','乙入口条件已满足。',project=p)
        s.sync()
        out['both']=query(s,copy_reader,p)
        s.put('notice','收回甲条件原确认，此前结果不再适用。',project=p,supersedes='a')
        s.sync()
        out['retired']=query(s,copy_reader,p)
        s.put('old_again',body,project=p)
        s.sync()
        out['reimport']=query(s,copy_reader,p)
        s.put('later','甲入口已重新独立核验，确认条件满足。',project=p,supersedes='notice')
        s.sync()
        out['restored']=query(s,copy_reader,p)
        return out


def alternatives():
    """Explicitly simulated local human approvals, never a promoted AI view."""
    with sandbox() as s:
        for k,t in [('base',ROOT),('aux','另一份明细显示普通展板的收件时间同为十七点。'),
                    ('bridge','松湾展览社工作人员在收件台移交登记簿。'),
                    ('south','松湾展览社南馆接待台每天中午休息。')]:
            s.put(k,t)
        s.sync()
        top=s.approve('base','aux',branches=[['S1'],['S2']])
        joint=s.approve('base','aux',topic='交接需双证',branches=[['S1','S2']])
        child=s.approve('bridge',topic='展板交接安排',branches=[[top,'S1']])
        independent=s.approve('south',topic='休息安排',statement='松湾展览社南馆接待台每天中午休息。')
        def state():
            return {name:s.card(x)['valid'] for name,x in zip(
                ('alternate','joint','pinned','other'),(top,joint,child,independent))}|dict(
                    active_roots=len(s.card(top)['roots']))
        before=state()
        root=next(v['leaf'] for v in s.call('trace',target=top)['items'][0]
                  ['historical']['evidence'] if v['doc_id']=='base')
        s.call('withdraw',target=root,revision=s.call('status')['revision'],reason='收回原件')
        after=state()
        s.put('copy',ROOT,source_id='base')
        s.sync()
        # A new arrival can put a signed opinion on hold. It cannot restore
        # the stopped original or the dependent previously signed with it.
        return dict(before=before,after=after,copy_supports_joint=s.card(joint)['valid'],
                    exposed=any(ROOT in str(r) for r in (s.ask(),s.call('history'),s.call('trace',target=top))))


def literal(p):
    checks={}
    for k,m in p['materials'].items():
        text=m['text']
        if '20,000' in text:
            checks[k]=dict(role='value',quote='20,000',value='20,000')
        else:
            checks[k]=dict(role='apart',quote=text.strip())
    return dict(checks=checks)


def amounts():
    table='| 范围 | 上限（枚） |\n| --- | --- |\n| 每次 | 20,000 |'
    versions=[('title_per_time','每次上限','20,000'),('title_per_year','每年上限','20,000'),
              ('table','展券',table),('units','展券',table.replace('枚','包')),
              ('header','展券',table.replace('枚','包').replace('每次','每年')),
              ('footnote','展券',table+'\n\n说明，团队共用。'),
              ('moved','展券','展券汇总\n\n'+table+'\n\n说明，团队共用。'),
              ('repeated','展券',table+'\n\n'+table)]
    with sandbox() as s:
        p='蒲帆社额度'
        out={}
        old=None
        for name,title,body in versions:
            s.put('item',body,title=title,project=p)
            s.sync()
            out[name]=query(s,literal,p)
            with opened(s) as b:
                if old:
                    out[name]['prior_display']=ai4.present(b,old)['status']
                old=ai4.run(b,dict(operation='ask',question='蒲帆社额度是多少？',
                                  scope=dict(project=p)),literal)
        return out


def value_reader(p):
    checks={}
    for t,m in p['materials'].items():
        row=dict(role='value',quote=m['text'],value=m['text'])
        if m.get('replaces'):
            row.update(replaces=m['replaces'])
        checks[t]=row
    return dict(checks=checks)


def value_history():
    """The printed figure is unchanged. Recompute on a new table heading."""
    with sandbox() as s:
        s.put('a','苇桥社登记凭证使用说明，按本期的上限核对。',project='苇桥社')
        s.sync()
        def reader(p):
            m=p['materials']
            t=next(k for k in m if k!='C')
            return dict(action='propose',basis={'C':'数值记录。',t:'核对计量条件。'},
                        idea='核对计量范围。',risk='计量单位可能改变。',scope='苇桥社。',
                        check='查哪一期的记录？',
                        uses={k:dict(role='依据',quote=m[k]['text']) for k in ('C',t)})
        prev=None
        for title in ('每次上限','每年上限'):
            s.put('quota','苇桥社记录，20,000。',title=title,project='苇桥社')
            rev=s.sync()['revision']
            with opened(s,write=True) as b:
                xp=Experiment(b,enabled=True)
                if not prev:
                    first=ai4.run(b,dict(operation='discover',revision=rev),reader)
                    prep=xp.prepare(literal,project='苇桥社',report=first['report'])
                else:
                    prep=xp.prepare(literal,chain=prev['chain'],parent=prev['version'])
                prev=xp.commit(prep['ticket'])
                history=xp.history(prev['chain'])
                with b._access():
                    raw=any('20,000' in row[0] for row in b.db.execute('SELECT data FROM trial_views'))
        s.remove('quota')
        s.sync()
        with opened(s) as b:
            exported=Experiment(b,enabled=True).export(prev['chain'])
        return dict(substantive=prev['changed'],stored_body=raw,
                    views=[v['conclusion'] for v in history['items']],leak='20,000' in exported)


def dated():
    with sandbox() as s:
        project='澄潭车棚'
        s.put('future','庚门取车。',valid_from='2026-12-31',project=project,supersedes='older')
        s.put('other','柳桥取书。',project='书铺')
        s.sync()
        with as_day('2026-12-30'):
            s.put('older','辛门取车。',project=project)
            revision=s.sync()['revision']
            earlier=query(s,value_reader,project)
            prior=query(s,value_reader,project,known_on='2026-12-29',effective_on='2026-12-30')
            other=query(s,value_reader,'书铺')
        with as_day('2026-12-31'):
            return dict(before=earlier,known_before=prior,after=query(s,value_reader,project),
                        old_effective=query(s,value_reader,project,effective_on='2026-12-30'),
                        old_knowledge_new_effect=query(s,value_reader,project,
                            effective_on='2026-12-31',known_on='2026-12-29'),
                        same_revision=s.call('status')['revision']==revision,
                        control_before=other,control_after=query(s,value_reader,'书铺'))


def worlds():
    with sandbox() as s:
        p='晴炭邮局'
        s.put('real','蓝门。',project=p)
        s.put('script','金门。',project=p,kind='script')
        s.put('generated','银门。',project=p,kind='generated')
        s.put('summary','玉门。',project=p,kind='summary')
        s.sync()
        first=query(s,value_reader,p)
        fictional=query(s,value_reader,p,world='fiction')
        s.put('paste','银门。',project=p)
        s.sync()
        return dict(real=first,fiction=fictional,unlabelled=query(s,value_reader,p))


def results():
    return dict(copies=copies(),alternatives=alternatives(),amounts=amounts(),value_history=value_history(),
                dated=dated(),worlds=worlds())


if __name__=='__main__':
    print(canonical(results()))
