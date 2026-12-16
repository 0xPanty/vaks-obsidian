"""Measure local orchestration and request size. No language model is called here."""
from collections import Counter
from time import monotonic

from lab.scenario42 import sandbox
from vaks.common import canonical
from vaks.initiative42 import follow_sync
from vaks.learning import require

A='星河社在陶艺馆本周六下午的参观预约已成功。'
B='陶艺馆因设备检修，本周六全部参观预约取消，包含星河社此前成功的预约。'
RULE='陶艺馆周末只接待有效预约的社团。'
PLAN='星河社计划周六参观陶艺馆。'
UPDATE='陶艺馆修复设备，可重新申请，原预约不恢复。'


def measure(n,method='fixed'):
    """Two connected inputs and n-2 unrelated receipts. Fixed replies test plumbing only."""
    require(2<=n<=50,'请给出 2 至 50 份新文。')
    total=Counter()
    calls=Counter()
    skip=dict(action='skip',reason='本组在做机械分页检查。')
    def fixed(p):
        stage=p['stage']
        calls[stage]+=1
        total[stage]+=len(canonical(p).encode())
        if stage=='screen':
            return dict(checks={k:dict(quote=row['text'],role='apart',reason='借阅书签，与陶艺预约无关。')
                                for k,row in p['extra'].items()})
        rows=p['materials']
        if rows['C']['text'] not in (A,B):
            return skip
        tags=[k for k,row in rows.items() if row['text']==RULE] if stage=='source' else [
            k for k in rows if k!='C']
        if not tags:
            return skip
        action=dict(action='propose',basis={'C':'核对本次变化。',**{k:'逐项检查。' for k in tags}},
                    idea='仅作分页测试。',scope='指定预约。',risk='后续更正。',check='查看新公告。')
        if stage=='joint':
            action['apart']={}
        return action

    with sandbox(domain='书院') as s:
        s.put('plan',PLAN)
        s.put('rule',RULE)
        s.sync()
        s.put('a',A)
        s.put('z',B)
        for i in range(n-2):
            s.put(f'm{i:02d}',f'图书角的第{i}组把自己用的书签放进了柜子。')
        begin=monotonic()
        out=follow_sync(s.notes,s.run,s.domain,s.domain,fixed,method=method)
        seconds=round(monotonic()-begin,3)
        require(out['status']=='complete' and not out['deferred'] and len(out['groups'])==1,
                '缺少对照组或未能读完。')
        d=out['groups'][0]
        require(d['status']=='pending_review' and not d['usable_now'] and not d['fact_authority']
                and d['coverage']['unaccounted']==0 and not s.call('status')['cards'],'分页验算失败。')
        s.put('change',UPDATE)
        s.sync()
        review=s.call('draft-impact',draft=d)
        require(review['status']=='awaiting_reader','下次原件无法重新核验。')
        return dict(files=n,stages=dict(calls),calls=sum(calls.values()),input_bytes=sum(total.values()),
                    seconds_no_model=seconds,separate=len(d['screen_quotes']))


if __name__=='__main__':
    for k in ('fixed','wide'):
        for n in (9,17,32,50):
            print(k,measure(n,k),flush=True)
