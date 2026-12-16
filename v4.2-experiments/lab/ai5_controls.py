"""Scripted recall, not a model benchmark. No credentials or network."""
from argparse import ArgumentParser
from dataclasses import replace

from lab.ai4_safety import opened
from lab.ai5_run import project, load
from lab.ai5_stories import Note
from lab.ai5_history import freeze
from lab.ai5_wire import DELIVERY
from vaks import ai5
from vaks.common import digest,canonical

BASE = [
    ('色票','绘室允许使用蓝票。'),
    ('装架','装架费用另付。'),
    ('门锁','门锁由馆员保管。'),
    ('夜场报名','夜场报名目前没有特殊限制。'),
    ('灯号','灯号只用白光。'),
    ('会刊','会刊领取凭签。'),
    ('海报','海报向东张贴。'),
    ('席号','席号按顺序登记。'),
]
CHANGE = '绘室只允许使用金票。'
ADD = '独立补充，雨天夜场报名须先交防潮袋。'
CONTROL = '西街修剪松枝，沿街绕行。'
GRANT = ai5.Grant('林台')
SETTINGS = {'dependencies':(0,0,False),'one':(1,0,False),'three':(3,0,False),
            'cold':(1,1,False),'full':(3,0,True)}


def proposal(k,t,source,*,previous=None):
    act = dict(action='new',delta='虚构开发测试原件比对。',kind='question' if k=='夜场报名' else 'observation',
               topic=k,idea=t,scope='本期',risk='条文失效。',check='核对'+k+'。',
               basis=[dict(id=source,quote=t,why='本轮读到的原件。')])
    if previous:
        act.update(action='revise',target=previous)
    return act


class Fixture:
    """Only choose from the package actually delivered by the host."""
    def __init__(self,initial=False):
        self.initial = initial
        self.count = 0

    def __call__(self,label,data):
        self.count += 1
        if label.startswith('select'):
            visible = data.get('fallible_notes',[])
            useful = {v['idea'] for v in visible}
            want = [v['id'] for v in data['catalogue'] if self.initial or v['changed'] or v['topic'] in useful]
            return dict(focus='离线比对阅读范围。',read=want,find='')
        pages = {r['text']:r['id'] for r in data['originals']}
        decisions = []
        if self.initial:
            decisions = [proposal(k,t,pages[t]) for k,t in BASE]
        else:
            for v in data.get('fallible_notes',[]):
                topic = v['topic']
                new = {'色票':CHANGE,'夜场报名':ADD}.get(topic)
                if new and new in pages:
                    decisions.append(proposal(topic,new,pages[new],previous=v['id']))
                elif v['idea'] in pages:
                    decisions.append(dict(action='keep',target=v['id'],delta='原条仍适用。',basis=[
                        dict(id=pages[v['idea']],quote=v['idea'],why='原条完整。')]))
        return dict(actions=decisions,reason='仅用于比较传入范围和提交动作。')


def compare(mode,*,unrelated=False):
    take,cold,full = SETTINGS[mode]
    with project() as s:
        # Titles are artificial short selectors for the offline callback.
        # No title, fixture answer or control result goes to a real model.
        docs = [Note('d'+str(i),t,t) for i,(k,t) in enumerate(BASE)]
        load(s,GRANT,docs)
        result = ai5.ingest(s.notes,s.run,s.domain,s.domain,Fixture(True),GRANT,experimental=True)
        assert result['review']['changes']==len(BASE)
        changes = ([Note('e','市政',CONTROL)] if unrelated else
                   [Note('d0','色票',CHANGE),Note('e','通告',ADD)])
        load(s,GRANT,changes)
        reader = Fixture()
        policy = replace(ai5.Policy(),take=take,cold=cold,full=full,rounds=1)
        out = ai5.ingest(s.notes,s.run,s.domain,s.domain,reader,GRANT,
                         experimental=True,policy=policy)['review']
        with opened(s) as b:
            version = ai5.inspect(b,GRANT,experimental=True,archive=True)
        expected = set() if unrelated else {'色票','夜场报名'}
        revised = [v['proposal']['topic'] for v in version['views'] if v['decision']=='revise']
        return dict(mode=mode,fixture=True,unrelated=unrelated,
                    listed_views=out['impact']['listed'],read_views=out['reviewed'],recall=out['impact'],
                    listed_originals=out['listed'],read_originals=out['read'],requests=reader.count,
                    input_bytes=out['cost']['input_bytes'],output_bytes=out['cost']['output_bytes'],
                    proposed=out['candidates'],changed=out['changes'],revised=sorted(revised),
                    missed=sorted(expected-set(revised)),false_edits=sorted(set(revised)-expected),
                    repeated=len(revised)-len(set(revised)),deferred=out['impact']['deferred'])


def run(save=False):
    results = [compare(mode,unrelated=u) for u in (False,True) for mode in SETTINGS]
    freeze(DELIVERY/'对照','recall',dict(input_sha=digest(canonical([BASE,CHANGE,ADD,CONTROL])),
           model=False,records=results),live=save)
    for row in results:
        print(row['mode'],'control',row['unrelated'],'views',row['read_views'],'pages',row['read_originals'],
              'requests',row['requests'],'changes',row['changed'],'missed',row['missed'],
              'wrong',row['false_edits'])
    return results


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--save',action='store_true')
    run(cli.parse_args().save)
