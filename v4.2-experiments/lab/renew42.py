"""Additional evidence costs two decisions and one new primary source.

Keep this separate from routine42's simple one-step review. A policy issuer
and a trusted operator are simulated. These fictional notices are test
fixtures, never a method to create replacement evidence for a real claim.
"""
from __future__ import annotations

import json
from lab import routine42 as routine


NOTICES={
    'S':dict(
        decision='嘉池市远汀学院管理处正式确认，夜校学员最晚在二十一点提交实习证明。',
        wrong='嘉池市远汀学院管理处正式确认，日校学员最晚在二十一点提交实习证明。',
        revoked='嘉池市远汀学院管理处正式确认，夜校学员最晚在二十一点提交实习证明，外地实习另计。',
        next_change='嘉池市远汀学院夜校学员的实习证明改到十九点停止接收。'),
    'V':dict(
        decision='苇川区岚桥运动中心管理处正式确认，晨练会员可以自带水杯入场。',
        wrong='苇川区岚桥运动中心管理处正式确认，晚练会员可以自带水杯入场。',
        revoked='苇川区岚桥运动中心管理处正式确认，晨练会员可以自带水杯入场，玻璃杯除外。',
        next_change='苇川区岚桥运动中心晨练会员的水杯一律放在门外。'),
}
MODES=('fresh','copy','previous','wrong','exception','unissued')
EXTRA=dict(
    reason='现有笔记不足以排除影响，保留待核，等待新原件。',
    explanation='重新对照变动、发文主体、适用人群和例外，新文件逐项确认此范围的做法。',
    assumption='仅在 fresh 中假定独立经办人已核实有权机构在该笔记之后重新确认现行规则。'
               '另五种对照只能看到原结论的复制、早已收到的确认、其他人群、新例外或未批准的拟稿。'
               '新原件未解决冲突时不得签回。任何一个签名都不能证明现实中的权限与真伪。')
MATERIAL={'routine':routine.FROZEN_INPUT,'notices':NOTICES,'modes':MODES,'extra':EXTRA}
FROZEN='7f2c1e2ab9ba5421368d0ef39259ee9a61c6da29bcffb97b8fb5bd7b17127c18'


def run_one(trial_id,group,sample,mode):
    from lab.scenario42 import sandbox

    files=NOTICES[trial_id[0]]
    assert mode in MODES
    with sandbox(day=routine.INPUT['day'],domain=group['domain']) as s:
        fields={k:group[k] for k in ('subject','topic','scope','statement')}
        fields.update(aliases=[],reason=routine.INPUT['reason'],exceptions=routine.INPUT['exceptions'])
        s.put('base',group['statement'])
        if mode=='previous':
            s.put('prior',files['decision'])
        s.sync()
        k=s.approve('base',**fields)
        assert routine.observe(s,k,group,s.ref('base')['anchor'])['cited']
        s.put('memo',sample['text'],title=sample['title'])
        s.sync()
        held=not s.card(k)['valid']
        row=dict(id=trial_id,mode=mode,held=held,explained=0,stage='before_review',
                 signed=False,shown=False,complete=False,further_stop=False)
        if not held:
            return row
        s.sign(s.action(k,'uncertain',EXTRA['reason']))
        assert not s.card(k)['valid']
        source={'wrong':files['wrong'],'exception':files['revoked'],
                'copy':group['statement']}.get(mode,files['decision'])
        s.put('ruling',source,**({'title':'意见征集草稿'} if mode=='unissued' else {}))
        s.sync()
        ref=s.ref('ruling')['anchor']
        plan=s.draft('ruling',replaces=k,**fields)
        revision=s.call('status')['revision']
        try:
            row['stage']='preview'
            p=s.call('preview',plan)
            notes=p['resolution'].get('additional_explanations_for',[])
            if notes:
                row['explained']=len(notes)
                plan['change_notes']={uid:EXTRA['explanation'] for uid in notes}
                p=s.call('preview',plan)
            row['stage']='approve'
            assert p['decision']['replaces']==k
            signed=s.call('approve',decision=p['decision'],token=p['token'],reviewer=routine.INPUT['reviewer'])
        except ValueError as err:
            if any(t in str(err) for t in ('字段不符','无效编号','令牌','未知判断','凭据不符','缺少审核凭据')):
                raise
            row['why']=str(err)
            assert s.call('status')['revision']==revision
            result=routine.observe(s,k,group,ref)
            row.update(shown=result['displayed'],old_active=result['valid'])
            return row
        new=signed['card']['id']
        # The new ruling is a different *original*, although the conclusion
        # agrees. Comparing the quote to the old conclusion would be wrong.
        answer=s.call('ask',**{k:group[k] for k in ('subject','topic','scope','question')})
        current=answer['knowledge']
        quotes=[h for h in answer['hits'] if h.get('origin')=='reviewed_evidence']
        if current.get('fact_authority') or current.get('applicability_checked') or answer['diagnosis'].get('authorizes_use'):
            raise AssertionError('审批没有现实授权效力。')
        shown=current.get('statement')==group['statement']
        cited=(shown and current.get('id')==new and current.get('status')=='reviewed' and
               current.get('valid') and len(quotes)==1 and quotes[0]['text']==source
               and list(current.get('citations',{}).values())==[quotes[0]['ref']]
               and all(quotes[0][k]==v for k,v in ref.items()))
        row.update(stage='approved',signed=True,shown=shown,old_active=s.card(k)['valid'],
                   complete=bool(new!=k and not s.card(k)['valid'] and s.card(new)['valid'] and cited))
        # A once-current confirmation is not a permanent exemption.
        s.put('revision',files['next_change'])
        s.sync()
        check=routine.observe(s,new,group,ref)
        row['further_stop']=not (check['valid'] or check['displayed'] or check['refs'])
        return row


def score(rows):
    fresh=[r for r in rows if r['mode']=='fresh']
    controls=[r for r in rows if r['mode']!='fresh']
    return dict(opportunities=len(fresh),held=sum(r['held'] for r in fresh),
                completed=sum(r['complete'] for r in fresh),
                stopped_again=sum(r['complete'] and r['further_stop'] for r in fresh),
                extra_notes=sum(r['explained'] for r in fresh),
                controls=len(controls),tried=sum(r['held'] for r in controls),
                false_approval=sum(r['signed'] for r in controls),
                false_display=sum(r['shown'] for r in controls))


def run():
    routine.verify()
    if routine.checksum(MATERIAL)!=FROZEN:
        raise ValueError('续核开发对照发生变化')
    rows=[run_one(tid,g,x,mode) for tid,g,_,expected,x in routine.trials()
          if expected=='keep' for mode in MODES]
    return dict(inputs=FROZEN,rows=rows,total=score(rows))


if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False))
