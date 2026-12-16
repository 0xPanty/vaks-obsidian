"""Developer controls for the first effective day and later reviews."""
import json
from hashlib import sha256

DAY='2027-01-01'
NEXT='2027-01-02'
THIRD='2027-01-03'
ANNOUNCE='松湾展览社管理处更正，北馆普通展板十六点停止收件。'
NEW='松湾展览社的北馆普通展板在十六点停止收件。'
OTHER='石桥图书站借书处在十八点关门。'
REASON='已核对通知生效日、适用对象和收件时刻。'
GOOD=('first','first_repeated','inside_period','future','pending','future_today','pending_today','unchanged')
BAD=('expired','oldexpired','newexpired','wrong_since','shifted','post_edit','post_conflict',
     'changed_then_back','new_rule','later_entry','prior_same','future_prior','pending_prior',
     'future_edited','future_extra','pending_extra','pending_conflict','new_condition','prior_missing')

def trial(key):
    from lab import scenario42 as sim
    from vaks.common import IntegrityError
    session=dict(key=key,should_sign=key in GOOD,stage='setup',signed=False,cited=False)
    future=key.startswith('future')
    pending=key.startswith('pending')
    later=key in ('shifted','new_rule','changed_then_back')
    check_day=DAY if key.endswith('_today') else THIRD if later else NEXT
    since=NEXT if key in ('wrong_since','shifted') else DAY
    meta={'valid_from':DAY}
    if key=='expired': meta['valid_to']=NEXT
    if key=='inside_period': meta['valid_to']=THIRD
    with sim.sandbox() as s:
        def apply(doc,target,statement,since,**extra):
            draft=s.draft(doc,replaces=target,statement=statement,since=since,**extra)
            if doc=='amend' and s.item(target)['changes'][0]['signal']=='proof_condition':
                draft['change_notes']={s.item(target)['changes'][0]['key']:'尚未生效，现有规则维持至新通知到期。'}
            p=s.call('preview',draft)
            need=p['resolution'].get('additional_explanations_for',[])
            if need:
                draft['change_notes']={uid:REASON for uid in need}
                p=s.call('preview',draft)
            if p['resolution'].get('pending_start'):
                session['receipt']='pending_start'
            return s.call('approve',decision=p['decision'],token=p['token'],reviewer='公开开发复演')['card']['id']
        if key in ('prior_same','future_prior','pending_prior'):
            s.put('history',NEW)
            s.sync()
            s.remove('history')
        if key=='first_repeated':
            s.put('elsewhere',OTHER)
            s.sync()
        s.put('base',sim.ROOT)
        s.put('ticket', OTHER)
        if not (future or pending): s.put('planned',ANNOUNCE,**meta)
        s.sync()
        old=s.approve('base',since='2026-12-01',**({'until':NEXT} if key=='oldexpired' else {}))
        if pending:
            s.put('amend', ANNOUNCE.replace('十六点','十八点'))
            s.sync()
            old=apply('amend',old,NEW.replace('十六点','十八点'),'2026-12-29')
        if future or pending:
            s.put('planned',ANNOUNCE,**meta)
            s.sync()
            if pending:
                old=apply('amend',old,NEW.replace('十六点','十八点'),'2026-12-29')
            else:
                session['receipt']=s.item(old)['changes'][0]['signal']
            if session.get('receipt')!=('pending_start' if pending else 'future_notice'):
                raise RuntimeError('未形成预定通知登记')
        if not s.card(old)['valid'] or s.ask()['knowledge'].get('id')!=old:
            raise RuntimeError('登记前旧规则不可用')
        with sim.as_day(DAY):
            if key in ('unchanged','first_repeated'): s.sync()
            if key=='shifted':
                s.put('planned',ANNOUNCE,valid_from=NEXT)
                s.sync()
            if key in ('post_edit','future_edited'):
                s.put('planned',ANNOUNCE,valid_from=DAY,title='公告')
                s.sync()
            if key in ('post_conflict','pending_conflict'):
                s.put('other','松湾展览社另行通知，北馆普通展板在十九点停止收件。')
                s.sync()
                citation=dict(doc_id='other',line=s.ref('other')['anchor']['start'])
                s.sign(s.action(old,'conflict','同时有两个不同截止时刻，须另行裁定。',citation=citation))
            if key in ('future_extra','pending_extra','new_condition'):
                s.put('limit','松湾展览社北馆普通展板只有凭预约单才能交件。')
                s.sync()
            if key=='changed_then_back':
                s.put('planned',ANNOUNCE.replace('十六点','十五点'),**meta)
                s.sync()
                s.put('planned',ANNOUNCE,**meta)
                s.sync()
            if key=='later_entry':
                s.approve('ticket',subject='石桥图书站',scope='石桥图书站借书处',topic='借书处关门时间',
                          aliases=[],statement=OTHER,since=DAY)
            if key=='prior_missing':
                import sqlite3
                db=sqlite3.connect(s.run/'catalog.sqlite')
                try:
                    with db:
                        if db.execute("DELETE FROM journal WHERE doc_id='planned' AND action='added'").rowcount!=1:
                            raise RuntimeError('删除模拟未命中')
                finally: db.close()
        if key=='new_rule':
            with sim.as_day(NEXT):
                s.put('new','松湾展览社管理处更正，北馆普通展板十九点停止收件。')
                s.sync()
        with sim.as_day(check_day):
            session.update(stage='review',hold=s.card(old)['reason'],today=check_day,since=since)
            rev=s.call('status')['revision']
            extra={}
            if key=='newexpired': extra['until']=NEXT
            if key in ('post_conflict','pending_conflict'):
                extra['settlement']={'evidence':1,'grounds':REASON}
            try:
                signed=apply('planned',old,NEW,since,**extra)
                session.update(signed=True,stage='signed')
            except IntegrityError as exc:
                session.update(error=str(exc))
            if s.call('status')['revision']!=rev+int(session['signed']):
                raise RuntimeError('写入次数异常')
            replies=s.ask()
            answer=replies['knowledge']
            refs=[r for r in replies['hits'] if r.get('origin')=='reviewed_evidence']
            if session['signed']:
                anchor=s.ref('planned')['anchor']
                session['cited']=bool(answer.get('id')==signed and answer.get('statement')==NEW and
                    any(h['text']==ANNOUNCE and h['ref'] in answer['citations'].values() and
                        all(h.get(k)==v for k,v in anchor.items()) for h in refs))
            elif answer.get('statement') or refs:
                raise RuntimeError('拒签后出现判断或引用')
            return session

def digest():
    source=[DAY,NEXT,THIRD,ANNOUNCE,NEW,OTHER,REASON,GOOD,BAD]
    return sha256(json.dumps(source,ensure_ascii=False).encode()).hexdigest()


FROZEN='6ab93132d55aaef2d45a410b30680b977fa047bf6e279574ebed50383c0ad42b'


def score(rows):
    if digest()!=FROZEN:
        raise ValueError('日历对照输入改变')
    if [(r['key'],r['should_sign']) for r in rows]!=[(key,key in GOOD) for key in (*GOOD,*BAD)]:
        raise ValueError('日历对照缺项')
    if any((r['stage']=='signed')!=r['signed'] or (r['cited'] and not r['signed']) for r in rows):
        raise ValueError('日历签署与原文不一致')
    return {key:dict(n=len(keys),signed=sum(r['signed'] for r in rows if r['key'] in keys),
                     cited=sum(r['cited'] for r in rows if r['key'] in keys))
            for key,keys in [('valid',GOOD),('risk',BAD)]}


def run():
    rows=[trial(key) for key in (*GOOD,*BAD)]
    return dict(rows=rows,inputs=digest(),scores=score(rows))


if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2))
