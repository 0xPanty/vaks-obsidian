"""Developer-only catalogue continuity and like-for-like preview timing.

Use python -B -m lab.catalogue42 for the synthetic chronology and --bench
for timings. Each run uses new temporary catalogues. No external service.
"""
import argparse
import json
import sqlite3
import statistics
from time import perf_counter_ns

EARLY='2026-12-23'
MIDDLE='2026-12-26'
NEUTRAL='石桥书店本周入库两箱画册。'
EARLIER='石桥书店在仓库里整理过花草图册。'
START='2027-01-02'
POS=[
 ('one','只有登记当批'),
 ('index_same','先 index 再首次 flow，目录同代'),
 ('mixed_initial','首批同目录另有仅属其他分区的同文'),
 ('mixed_sync','不同分区同代各建账，档案独立'),
 ('mixed_later','同分区历史完整，签前仅其他分区有同值变更'),
 ('pre_index','先 index 同一代，后 flow，再补规则与预定通知'),
 ('unrelated','先同步一条无关笔记'),
 ('unrelated_edit','无关记录签前改写'),
 ('unrelated_removed','签前删除无关记录'),
 ('notice_first','先有未来通知，再同步规则和计划'),
 ('noop','签前、签后和到期日重复无变化同步'),
 ('quantity','不同业务的托运件数，从无关首批开始'),
 ('bootstrap','主动记录首批变化'),
 ('middle','通知入库后、签前再加无关记录'),
]
BAD=[
 ('same_batch','登记当批另有同文'),
 ('early_same','最早一批已有同文'),
 ('mixed_old','旧同值原件同时注册在当前分区及另一分区'),
 ('mixed_move','已有同值件从另一分区进入本分区并改成预定'),
 ('foreign_bank','另一账本记录了旧同值件，本账本首批前删除'),
 ('same_day_affected','到期当天另有一条限制并确认受影响'),
 ('early_simple','首批已有省略发文方的同值句'),
 ('early_removed','同值原件后来删除'),
 ('early_erased','同值原件后来改写'),
 ('middle_removed','第二批同值原件后来删除'),
 ('duplicate_then_delete','预定通知入库后又有同值旧件，签前删除'),
 ('redate','同一通知先有效，后改为未来生效'),
 ('redate_new','曾有效原件删除后换编号推迟'),
 ('return','同一通知移除再放回'),
 ('rename','预存通知签前改名'),
 ('rewrite','预存通知签前改过正文'),
 ('after','签署旧判断后才提交未来通知'),
 ('post_delete','签后移除通知再放回'),
 ('same_day_change','到期当天新增加限制'),
 ('same_day_reverse','到期当天改动旧原件例外'),
 ('same_day_conflict','到期当天另来相反通知并登记争议'),
 ('two_notices','同时生效的不同通知'),
 ('wrong_day','拟签日期早于实际生效日'),
 ('condition','到期文末另有限制'),
 ('missing_revision','删去无关旧版内容快照'),
 ('missing_journal','删去无关原件早期变更记录'),
 ('missing_snapshot','删去首批快照索引'),
 ('missing_removal','删去删除事件的目录记录'),
 ('bad_fingerprint','首批索引摘要失配'),
 ('missing_notice','删去预定通知的首条变更记录'),
 ('sync_gap','只更新目录、漏掉中间分区同步'),
 ('first_gap_stale','早期目录有同值旧原件，建分区前删除'),
 ('first_gap_redate','早期目录已生效，建分区前推迟日期'),
 ('one_missing_snapshot','单批登记，旧快照索引丢失'),
 ('one_missing_notice','单批登记，预定通知历史原件位置丢失'),
]
COST=[
 ('foreign_gap','目录首批仅有其他分区，后增当前分区'),
 ('late','次日才复核，生效日仍填原定日期'),
 ('other_value','另一窗口恰好也有相同时间'),
 ('post_unrelated','签后只增加无关笔记'),
 ('late_one','只有登记当批、隔日复核'),
 ('first_gap','建分区前目录仅有无关资料'),
]
CASES=[(tag,key,label) for tag,rows in [('正例',POS),('风险',BAD),('额外代价',COST)] for key,label in rows]

def run_one(key, *, exact=True, copies=0, repeats=1):
    from lab import scenario42 as sim, verbatim42 as vf
    from vaks.common import IntegrityError
    from vaks.indexing import index
    g,notice=(vf.B,vf.B1) if key=='quantity' else (vf.W,vf.W1)
    statement=notice if exact else g['new']
    c=vf.RULES
    assert START==c['effective']
    answers={}
    with sim.sandbox(day=EARLY,domain=g['domain']) as s:
        def put_notice(text=notice):
            s.put('notice',text,valid_from=START)
        def catalogue_only():
            index(s.notes,s.run,space=g['domain'],frozen=False)
        def ask():
            result=s.call('ask',question=g['question'],**fields)
            answer=result['knowledge']
            refs=[h for h in result['hits'] if h.get('origin')=='reviewed_evidence']
            return answer,refs
        fields={k:g[k] for k in ('subject','topic','scope')}
        info=dict(fields,reason=c['reason'],exceptions=c['exceptions'],aliases=[])
        for i in range(copies):
            s.put('book'+str(i),f'书店文具展示，上架第{i+1}套卡纸。')
        outside='另一业务分区'
        if key not in ('one','late_one','same_batch','one_missing_snapshot','one_missing_notice',
                       'index_same','mixed_initial','mixed_sync'):
            if key=='mixed_move':
                s.put('notice',notice,domain=outside)
                s.put('prior',NEUTRAL)
            elif key=='mixed_old':
                s.put('prior',g['new'],domain=f"[{g['domain']},{outside}]")
            elif key=='mixed_later':
                s.put('external',EARLIER,domain=outside)
                s.put('prior',NEUTRAL)
            elif key=='foreign_bank':
                s.put('prior',g['new'])
            elif key=='foreign_gap':
                s.put('external',NEUTRAL,domain=outside)
            elif key=='notice_first':
                put_notice()
            elif key in ('redate','redate_new','first_gap_redate'):
                s.put('notice' if key!='redate_new' else 'prior',notice,valid_from='2026-12-17')
            elif key in ('return','rename','middle','duplicate_then_delete'):
                put_notice()
                s.put('prior',NEUTRAL)
            elif key=='rewrite':
                put_notice(notice.replace('十五点半','十四点半'))
            else:
                body={'first_gap_stale':g['new'],'early_same':notice,'early_simple':g['new'],'early_removed':g['new'],
                      'early_erased':g['new'],'other_value':g['new'].replace('东街','西街')}.get(key,EARLIER)
                s.put('prior',body)
            if key.startswith('first_gap'):
                catalogue_only()
            elif key=='foreign_gap':
                sim.sync(s.notes,s.run,s.domain,outside,defer=True)
            elif key=='foreign_bank':
                s.sync(bank='other')
            else:
                if key=='pre_index': catalogue_only()
                s.sync(bootstrap=key=='bootstrap')
        with sim.as_day(MIDDLE):
            if key in ('middle_removed','duplicate_then_delete'):
                s.put('intermediate',g['new'])
                s.sync()
                s.remove('intermediate')
            if key=='mixed_later':
                s.put('external',notice,domain=outside)
                s.sync()
            if key=='return':
                s.remove('notice')
                s.sync()
            if key=='rename':
                (s.notes/'notice.md').rename(s.notes/'renamed.md')
            if key=='middle':
                s.put('middle',NEUTRAL)
                s.sync()
            if key=='sync_gap':
                s.put('skipped',g['new'])
                catalogue_only()
                s.remove('skipped')
            if key in ('early_removed','unrelated_removed','redate_new','missing_removal','first_gap_stale','foreign_bank'):
                s.remove('prior')
            if key in ('early_erased','unrelated_edit','missing_journal','missing_revision'):
                s.put('prior',NEUTRAL)
            if key=='noop': s.sync()
        with sim.as_day(c['before']):
            if key not in ('after','rename','notice_first','middle','duplicate_then_delete'):
                put_notice(notice+'\n仅限有预约码的寄件人。' if key=='condition' else notice)
            if key=='same_batch':
                s.put('prior',notice)
            if key=='two_notices':
                s.put('second',g['conflict'],valid_from=START)
            s.put('base',g['old'])
            s.put('plan',g['plan'])
            if key=='index_same': catalogue_only()
            if key in ('mixed_initial','mixed_sync'):
                s.put('outside',notice,domain=outside)
                if key=='mixed_sync': sim.sync(s.notes,s.run,s.domain,outside,defer=True)
            s.sync()
            if key=='noop': s.sync()
            old=s.approve('base',statement=g['old'],since=c['since'],**info)
            child=s.approve('plan',statement=g['child'],since=c['since'],branches=[['S1',old]],
                            **dict(info,reason=c['child_reason'],topic=c['child_topic']))
            if not s.card(child)['valid'] or ask()[0].get('id')!=old:
                raise RuntimeError('初始判断或下游不可核查')
        with sim.as_day(c['prior']):
            if key=='noop': s.sync()
            if key=='after':
                put_notice()
                s.sync()
            if key=='post_delete':
                s.remove('notice')
                s.sync()
                put_notice()
                s.sync()
            if key=='post_unrelated':
                s.put('random','午后微风吹过树梢。')
                s.sync()
            before=ask()[0].get('statement')
            if before and before!=g['old']: raise RuntimeError('到期前已出现错误结论')
            answers['prior_old']=before==g['old']
        with sim.as_day('2027-01-03' if key in ('late','late_one') else START):
            if key=='noop': s.sync()
            if key in ('same_day_change','same_day_affected'):
                s.put('condition','棠溪寄递站东街窗口只有持预约单者准许寄件。')
                s.sync()
                if key=='same_day_affected':
                    citation=dict(doc_id='condition',line=s.ref('condition')['anchor']['start'])
                    s.sign(s.action(old,'affected',c['affected'],citation=citation))
            if key=='same_day_reverse':
                s.put('base',g['old']+'\n预约件不受此时限约束。')
                s.sync()
            if key=='same_day_conflict':
                s.put('other',g['conflict'])
                s.sync()
                citation=dict(doc_id='other',line=s.ref('other')['anchor']['start'])
                s.sign(s.action(old,'conflict',c['conflict'],citation=citation))
            if 'missing_' in key or key=='bad_fingerprint':
                fault={
                    'missing_revision':"delete from revision where content_hash=(select content_hash from journal where generation=1 and doc_id='prior')",
                    'missing_journal':"delete from journal where generation=1 and doc_id='prior'",
                    'missing_snapshot':"delete from snapshots where generation=1",
                    'missing_removal':"delete from journal where action='removed' and doc_id='prior'",
                    'bad_fingerprint':"update snapshots set fingerprint='unavailable' where generation=1",
                    'missing_notice':"delete from journal where doc_id='notice' and action='added'",
                }[key.removeprefix('one_')]
                db=sqlite3.connect(s.run/'catalog.sqlite')
                try:
                    with db:
                        if db.execute(fault).rowcount!=1: raise RuntimeError('缺失实验未触发')
                finally: db.close()
            if s.card(old)['valid'] or s.card(child)['valid'] or ask()[0].get('statement'):
                raise RuntimeError('拟签前仍有旧判断或下游')
            ref=s.ref('notice')
            draft=s.draft(ref,statement=statement,replaces=old,since=c['prior'] if key=='wrong_day' else START,**info)
            if key=='same_day_conflict':
                draft['settlement']=dict(evidence=1,grounds=c['grounds'])
            start=s.call('status')['revision']
            answers.update(hold=s.card(old)['reason'],signed=False,cited=False,stage='preview')
            timings=[]
            try:
                def preview():
                    t=perf_counter_ns()
                    try: return s.call('preview',draft)
                    finally: timings.append(round((perf_counter_ns()-t)/1000000,3))
                for _ in range(repeats):
                    packet=preview()
                needed=packet['resolution'].get('additional_explanations_for',[])
                if needed:
                    draft['change_notes']={uid:c['note'] for uid in needed}
                    packet=preview()
                answers.update(stage='sign',ready=packet['approval_check']['ready_for_signature'])
                new=s.call('approve',decision=packet['decision'],token=packet['token'],reviewer=c['reviewer'])['card']['id']
                answers.update(signed=True,stage='approved')
            except IntegrityError as exc:
                answers['error']=str(exc)
            if s.call('status')['revision']!=start+int(answers['signed']):
                raise RuntimeError('签署与写入次数不一致')
            answer,refs=ask()
            if answers['signed']:
                answers['cited']=bool(answer.get('id')==new and s.card(new)['valid'] and
                    answer.get('statement')==statement and answer.get('scope')==g['scope'] and
                    any(hit['text']==notice and hit['ref'] in answer['citations'].values() and
                        all(hit.get(k)==v for k,v in ref['anchor'].items()) for hit in refs))
            elif answer.get('statement') or refs:
                raise RuntimeError('拒绝后出现判断或引用')
            if s.card(old)['valid'] or s.card(child)['valid'] or answer.get('fact_authority'):
                raise RuntimeError('旧判断或下游复活，或错误事实授权')
            if repeats>1:
                answers.update(preview_ms=timings,median_ms=round(statistics.median(timings),3))
            return answers

def digest():
    from lab import verbatim42 as v
    return v.checksum([EARLY,MIDDLE,NEUTRAL,EARLIER,START,CASES,v.W,v.B,v.W1,v.B1,v.RULES])


FROZEN='51442cb9ca05115779556909797ec22fb0e89d22633a337722f309c31c647c01'


def score(rows):
    if digest()!=FROZEN:
        raise ValueError('历史连续性材料不同')
    if [(r['exact'],r['group'],r['key']) for r in rows]!=[
            (exact,tag,key) for exact in (True,False) for tag,key,_ in CASES]:
        raise ValueError('历史连续性对照缺项')
    if any((r['stage']=='approved')!=r['signed'] or (r['cited'] and not r['signed']) for r in rows):
        raise ValueError('历史连续性签署与出示不匹配')
    def group(r):
        # Preserve the original risk label. One intervention took the
        # ordinary correction path, so disclose it apart from the other 34.
        return '另报' if r['key']=='after' else r['group']
    def measure(exact,tag):
        a=[r for r in rows if r['exact']==exact and group(r)==tag]
        return dict(n=len(a),signed=sum(r['signed'] for r in a),cited=sum(r['cited'] for r in a))
    return {style:{tag:measure(exact,tag) for tag in ('正例','风险','另报','额外代价')}
            for style,exact in [('exact',True),('short',False)]}


def run():
    rows=[dict(exact=exact,group=tag,key=key,**run_one(key,exact=exact))
          for exact in (True,False) for tag,key,_ in CASES]
    return dict(inputs=digest(),scores=score(rows),rows=rows)


def benchmark():
    rows=[]
    for key,exact in [('one',True),('unrelated',False)]:
        for count in (0,100,336,1000):
            result=run_one(key,exact=exact,copies=count,repeats=7)
            if not result['cited'] or len(result['preview_ms'])!=7:
                raise ValueError('未成功签署、出示或运行次数不符，不能比较耗时')
            rows.append(dict(key=key,exact=exact,count=count,**result))
    return rows


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bench',action='store_true')
    print(json.dumps(benchmark() if parser.parse_args().bench else run(),ensure_ascii=False,indent=2))
