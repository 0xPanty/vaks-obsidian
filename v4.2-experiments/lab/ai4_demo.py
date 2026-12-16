"""One-command, disposable, offline AI4 demonstration. All people and events invented."""
from __future__ import annotations

from lab.scenario42 import sandbox
from lab.ai4_safety import opened
from lab.ai4_review import inspect
from vaks import ai4
from vaks.ideas42 import Experiment
from vaks.learning import require

PROJECT='青岚馆周六甲组'
DESK='溪帆社寄件'
REQUEST=dict(operation='ask_many',items=[
    dict(question='青岚馆本周六能保证甲组入馆吗？', scope=dict(project=PROJECT)),
    dict(question='溪帆社在哪里取件？',scope=dict(project=DESK))])


def discover(p):
    m=p['materials']
    rule=next(k for k,row in m.items() if '两项齐备' in row['text'])
    return dict(action='propose',basis={'C':'场馆的开放状态。',rule:'章程列明入馆前提。'},
                idea='开馆与甲组的预约要分别核实，不能互相替代。',
                scope='本周六青岚馆甲组。',risk='另行发布的例外或取消可能改变判断。',
                check='场馆与该组的凭证各有哪份原件可核？',
                uses={k:dict(role='依据',quote=m[k]['text']) for k in ('C',rule)})


def stage(s, name, saved=None, *, first=None):
    with opened(s,write=True) as b:
        xp=Experiment(b,enabled=True)
        args=(dict(project=PROJECT,report=first) if first else
              dict(chain=saved['chain'],parent=saved['version']))
        preview=xp.prepare(inspect,**args)
        if preview['status']=='unchanged':
            updated=saved
        else:
            require(preview['status']=='prepared','没有可供保存的新视图。')
            updated=xp.commit(preview['ticket'])
            require(updated['status']=='saved','版本已变化。')
        answer=ai4.present(b,ai4.run(b,REQUEST,inspect))
        current,other=answer['items']
        require('柳桥' in other['answer'],'无关对照丢失。')
        history=xp.history(updated['chain'])
        last=history['items'][-1]
        require(current['result']==last['result'],'查原件和历史终点不符。')
        exit_quotes=[history['items'][-2]['proof'][t]['quote'] for t in last['delta']['retired']]
        return updated,dict(name=name,view=last,step=len(history['items']),current=current,exits=exit_quotes,
                            other=other['answer'],change=preview['status']!='unchanged')


def replay():
    with sandbox() as s:
        s.put('charter','青岚馆章程。周六甲组须同时满足展室开放和预约有效，两项齐备即可入馆。',
              project=PROJECT)
        s.put('awaiting','甲组周六的预约尚待核实。',project=PROJECT)
        s.put('desk','溪帆社取件点设在柳桥。',project=DESK)
        s.sync()
        s.put('door','青岚馆周六展室闭门。',project=PROJECT)
        rev=s.sync()['revision']
        with opened(s) as b:
            first=ai4.run(b,dict(operation='discover',revision=rev),discover)['report']
        saved,initial=stage(s,'初始登记',first=first)
        rows=[initial]
        for name,doc,text,meta in [
            ('另一家分馆开放','branch','青岚分馆周六展室开放。',dict(project='青岚分馆')),
            ('本馆开放','opening','青岚馆周六展室现已恢复开放。',dict(supersedes='door')),
            ('甲组确认','receipt','青岚馆周六甲组预约有效。',dict(supersedes='awaiting')),
            ('主办方取消','cancel','青岚馆周六所有预约统一取消，甲组也不例外。',{})]:
            s.put(doc,text,**({'project':PROJECT}|meta))
            s.sync()
            saved,x=stage(s,name,saved)
            rows.append(x)
        with opened(s) as b:
            gate=ai4.run(b,dict(operation='history',chain=saved['chain'],experimental=True),inspect)
            s.remove('receipt')
            s.sync()
            require(ai4.present(b,gate)['status']=='unavailable','旧回执意外复活。')
        with opened(s) as b:
            history=Experiment(b,enabled=True).history(saved['chain'])
            require(history.get('omitted')==2 and 'receipt.md' not in str(history),'受限版本仍可见。')
            independent=ai4.present(b,ai4.run(b,REQUEST,inspect))
            require(independent['items'][0]['result']=='deny' and 'receipt.md' not in str(independent)
                    and '柳桥' in str(independent['items'][1]),'收回后未能独立查证。')
            require(not s.call('status')['cards'],'试验产生了已审事实。')
        return rows,history['omitted']


def main():
    rows,omitted=replay()
    print('AI4 离线演示 · 虚构原件 · 确定性本地回调 · 全程未签署事实')
    print('青岚馆本周六能保证甲组入馆吗？另查溪帆社的取件地点。')
    for row in rows:
        view,now=row['view'],row['current']
        print(f"\n{row['name']}　D{row['step']}　{now['answer']}")
        if not row['change']:
            print('  同名分馆属于另一范围，保留原判断，无需重复核读观点。')
        else:
            if '开放' in now['gaps']:
                print('  未满足　展室仍然闭门。')
            if '凭证' in now['gaps']:
                print('  待核　还没有甲组的有效预约确认，不能据此判定预约已被拒绝。')
            if (now['result']=='pending' and any('闭门' in q for q in row['exits'])):
                print('  变化　展室已重开，闭门不再是理由。')
            elif now['result']=='allow':
                print('  变化　章程明列两项齐备即可入馆，本次两项均有原件支持。')
            elif now['result']=='deny':
                print('  变化　统一取消适用于甲组，旧的预约确认已不能用于放行。')
            delta=view['delta']
            print(f"  依据　新增 {len(delta['added'])}，退出 {len(delta['retired'])}，保留 {len(delta['kept'])}")
            for item in now['sources']:
                a=item['anchor']
                print(f"  {a['relative_path']} 第 {a['start']} 行　{item['quote']}")
        print('  无关对照　'+row['other'])
    print(f'\n收回回执读权后，历史隐藏了 {omitted} 个曾读取该回执的版本，旧展示凭据失效。')
    print('从仍获准的取消通知重新核读后，甲组仍不能入馆，溪帆社取件地点不变。')
    print('程序能核对位置和版本。语义判读、原件权威和适用对象仍须由阅读者核实。')


if __name__=='__main__':
    main()
