"""Exercise the existing learn/rate/transfer paths in disposable synthetic banks."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from dataclasses import asdict
import re

from lab.ai4_safety import opened
from lab.ai5_run import project,load
from lab.ai5_stories import Note
from lab.ai5_history import freeze
from lab.ai5_wire import Channel,CONTRACT,DELIVERY,check,total
from lab.ai5_active import screen
from vaks.ai5 import Grant
from vaks.folio42 import catalogue
from vaks.inquiry5 import snapshot,search,_check
from vaks.initiative42 import _line
from vaks.learning import Journal
from vaks.lens42 import Budget,GENERAL,judge,fingerprint
from vaks.transfer import reroute
from vaks.common import digest
from vaks.workspace import params

ROOT = DELIVERY/'迁移'
FILE = Path(__file__).with_name('ai5_method_targets.py')
NAME = '绒树社'
TRAIN = [
    Note('a','夏场条文','绒树社的夏场线上活动以预约生效即视为参加，当时据此登记成功。'),
    Note('b','冬场条文','绒树社的冬场面授活动须核实本人签到才能计为参加，预约成功只代表预留。'),
    Note('c','复核记录','绒树社本次冬场的枫叶已预约成功，但没有本人签到。现场复核后从参加名单中移除。'),
]
OLD = '预约成功就可以记为参加。'
CHECK = '本次冬场，枫叶能否计入已参加名单？'
RULE = ('根据这组虚构的成败记录改进核查方法。不要输出旧对象、旧季节、旧答案、数值或实际事实。'
        '告诉另一位读者该查什么，何时要反过来处理，缺少条件时怎么办。只给 JSON，'
        'method 为一行可迁移中文方法，最多一百二十字。checks 为一到三个原件中逐字出现的短语，'
        '只含汉字，每个二至六字，不含名称，用于在另一个对象找相似位置。')
TOPIC = '活动认定'
GROUPS = ('bare','general','learned')


def query(s,name,text):
    return dict(domain=s.domain,subject=name,topic=TOPIC,question=text)


def add(j,s,q,summary,words,prior=None):
    data = dict(**q,summary=summary,checks=words,outcome='corrected' if prior else 'success',
                sources=[s.ref(n.tag)['anchor'] for n in (TRAIN if prior else TRAIN[:1])],
                snapshot=j.snap.fingerprint,ledger=j.ledger(q))
    if prior:
        data['replace'] = prior
    return j.learn(data)


def train(s,channel,*,live=False,folder=ROOT):
    grant = Grant(NAME,purpose='method')
    load(s,grant,TRAIN)
    s.sync()
    freeze(folder,'training-lock',dict(notes=[asdict(n) for n in TRAIN],example=OLD,
           test_sha=digest(FILE.read_bytes()),contract=CONTRACT,groups=GROUPS,
           protocol='合成夏场成功、冬场失败，失败停用。修正后查当前冬场，须明确不能列入并引冬场条件。'),
           live=live)
    with opened(s,write=True) as b,closing(Journal(b.ws,'methods',True)) as j:
        q = query(s,NAME,CHECK)
        seed = add(j,s,q,OLD,['预约'])
        _,path = reroute(j,q,[],640,None)
        check(path['state']=='applied','seed_not_used')
        fail = j.rate(dict(id=seed['id'],receipt=path['receipt'],trial='合成的冬场失败',result='failed'))
        check(fail['status']=='failed' and fail['bound_to_query'] and
              reroute(j,q,[],640,None)[1]['state']=='suspended','failed_not_suspended')
        with b._access():
            b._project()
            cat = catalogue(b,grant)
        pages = [i.page for i in cat.sheets if i.eligible]
        check(len(pages)==len(TRAIN),'training_scope')
        b.confirm(cat.stamp)
        correction = channel.call('method','learn',dict(stage='learn',instructions=RULE,
                      originals=[p.public() for p in pages],fallible_history=OLD,
                      feedback='合成记录。第一次核对通过，后来沿用同一做法出错，已停用。'))
        b.confirm(cat.stamp)
        params(correction,('method','checks'))
        method = _line(correction['method'],120)
        words = correction['checks']
        check(not re.search('绒树|枫叶|夏场|冬场|[0-9]',method)
              and type(words) is list and 0<len(words)<=3 and all(
              type(w) is str and re.fullmatch('[\u3400-\u9fff]{2,6}',w) and
              any(w in page.text for page in pages) and
              not re.search('绒树|枫叶|夏场|冬场',w) for w in words),'specific_method')
        new = add(j,s,q,method,words,prior=seed['id'])
        _,path = reroute(j,q,[],640,None)
        check(path.get('id')==new['id'] and new['status']=='active','correction_not_active')
        trial = judge(lambda k,d:channel.call('method','practice.'+k,d),pages,CHECK,
                      history=method,check=lambda:b.confirm(cat.stamp))
        ans = trial['result']
        useful = bool(ans.get('decision') in ('no','conditional') and
                      re.search('不能|不可|不应|不计|不符合|不可以|无法|不得',ans.get('answer',''))
                      and {'r2','r3'}<={r['id'] for r in ans.get('quotes',[])})
        rated = j.rate(dict(id=new['id'],trial='开发例复核',receipt=path['receipt'],
                            result='useful' if useful else 'failed'))
        versions = [dict(status=c['status'],outcome=c['outcome'],
                         feedback=[dict(result=r['result'],bound=bool(r['attested'])) for r in c['feedback']])
                    for c in j.report(dict(domain=s.domain))['cards']]
        info = dict(seed_feedback='synthetic',feedback_bound=fail['bound_to_query'],
                    useful_screen=useful,practice=trial,version_status=versions,
                    method=method,terms=words,feedback_status=rated['status'],paid=total(channel.rows))
        freeze(folder,'training-result',info,live=live)
        print('training',versions,'method',method,'terms',words,'check',ans.get('answer'),
              'calls',info['paid']['calls'],flush=True)
        return info


def transfer(s,key,name,docs,task,learned,ch,*,live=False,folder=ROOT):
    g = Grant(name)
    load(s,g,docs)
    s.sync()
    q = query(s,name,task.ask)
    with opened(s) as b, closing(Journal(b.ws,'methods',False)) as j:
        ctx = snapshot(b,g,experimental=True)
        check(len(ctx.pages)==len(docs) and all(p.text==n.text for p,n in zip(ctx.pages,docs)),'target_scope')
        match,route = reroute(j,dict(**q,strategy='method'),[],640,None)
        located = [x['doc_id'] for x in match]
        check(set(located)<={n.tag for n in docs},'transferred_old_evidence')
        check(route['state']=='applied' and route.get('kind')=='method','no_valid_method')
        with b._access():
            b._project()
            prior = catalogue(b,Grant(NAME,purpose='method'))
            check(all(i.page.text==n.text for i,n in zip(prior.sheets,TRAIN)) and
                  len(prior.sheets)==len(TRAIN),'training_grant_changed')
        def verify():
            _check(b,ctx)
            with b._access():
                b._project()
                current = catalogue(b,Grant(NAME,purpose='method'))
                check((current.stamp,current.token,current.sheets)==(prior.stamp,prior.token,prior.sheets)
                      and not current.blocked,'method_source_changed')
            recent = list(j.rows(s.domain,TOPIC))
            check(len(recent)==1 and recent[0][1]=='active' and recent[0][0]['summary']==learned,
                  'method_no_longer_active')
        start = len(ch.rows)
        pack = search(b,ctx,task.ask,lambda k,d:ch.call('method',key+'.'+k,d),budget=Budget(rounds=1))
        # Keep free retrieval diagnostic separate from ability to apply the
        # method. Supply BOTH discriminating originals identically to all arms.
        outcomes = {}
        for group,hint in zip(GROUPS,('',GENERAL,learned)):
            def reader(k,d):
                return ch.call('method',key+'.'+group+'.'+k,d)
            verify()
            out = judge(reader,ctx.pages,task.ask,history=hint,check=verify)
            out['score'] = screen(task,out)
            outcomes[group] = out
        verify()
        output = dict(case=key,free_search=pack.route,transfer_state=route['state'],new_subject_hits=located,
                      located_conditions=set(task.required)<={p.id for p,n in zip(ctx.pages,docs) if n.tag in located},
                      equal_packets=all(v['packet']==fingerprint(ctx.pages) for v in outcomes.values()),
                      groups=outcomes,paid=total(ch.rows[start:]))
        freeze(folder,key+'-result',output,live=live)
        print(key,'matched',located,{k:v['result'].get('decision') for k,v in outcomes.items()},
              'calls',output['paid']['calls'],flush=True)
        return output


def run(*,live=False,training=False):
    initial = Channel(ROOT/'wire',live=live,cap=16,allowed=[n.text for n in TRAIN])
    with project() as s:
        info = train(s,initial,live=live)
        if training:
            return info
        check(info['useful_screen'],'correction_unconfirmed')
        from lab.ai5_method_targets import CASES
        ch = Channel(ROOT/'wire',live=live,cap=16,allowed=[n.text for _,docs,_ in CASES.values() for n in docs])
        for key,(name,docs,task) in CASES.items():
            transfer(s,key,name,docs,task,info['method'],ch,live=live)
        print('fresh',len(initial.rows)+len(ch.rows)-initial.reused-ch.reused,
              'replayed',initial.reused+ch.reused,'paid once',total(initial.rows+ch.rows))


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('phase',choices=('train','all'))
    cli.add_argument('--live',action='store_true')
    a = cli.parse_args()
    run(live=a.live,training=a.phase=='train')
