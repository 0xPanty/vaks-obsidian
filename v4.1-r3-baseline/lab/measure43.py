"""Follow the extra hold measured in r3. The failing r2 contract remains in measure41.py."""
import json
import tempfile
import time
from pathlib import Path
from shutil import copyfile
from lab.demo4 import load,FIXTURE
from vaks.flow import sync,run_local
from vaks.workspace import Workspace
from vaks.common import canonical

def measure(root):
    records=[]
    run=root/'run'
    vault=root/'vault'
    vault.mkdir()

    def call(tag,operation,data=None):
        data=data or {}
        start=time.perf_counter()
        if operation=='sync':
            out=sync(vault,run,'社团','社团',**data)
        else:
            with Workspace.open(run,semantic='off') as ws:
                out=run_local(ws,'社团','pilot',operation,data)
        elapsed=round(1000*(time.perf_counter()-start),3)
        row=dict(step=tag,operation=operation,ms=elapsed,
                 request_bytes=len(canonical(data).encode())+1,
                 response_bytes=len(canonical({'ok':True,**out}).encode())+1)
        if operation=='sync':
            row.update(chars=out['metrics']['chars'],index_seconds=out['metrics']['index_seconds'],
                       held=len(out['affected']),context_chars=out['metrics']['fast_context'].get('read_chars',0))
        records.append(row)
        return out

    def put(key):
        copyfile(FIXTURE/(key+'.md'),vault/(key+'.md'))

    def release(label, name, **changes):
        body=load(name)|changes
        for item in body['sources']:
            item['anchor'].pop('doc_id',None)
        view=call(label+' preview','preview',body)
        result=call(label+' approve','approve',dict(decision=view['decision'],token=view['token'],
                                                    reviewer='虚构样本回放'))
        assert result['card']['valid']
        return result['card']['id']

    put('A')
    put('B')
    call('existing','sync')
    put('C')
    p,=call('arrival','sync')['proposals']
    key=release('old','decision',proposal=p['id'])
    f=vault/'无关.md'
    f.write_text('绘画兴趣小组使用赭石与群青色调创作油画。')
    automatic=call('separate','sync')['cards'][0]['valid']
    assert not automatic, 'r3 regression observation changed, recheck the original contract'
    first=call('unexpected hold','recheck',dict(target=key))
    assert call('unexpected restore','recheck',dict(target=key,token=first['token'],reviewer='虚构样本回放',
               reason='核过整份绘画记录，仅叙述油画配色，与观鸟活动及入场条件无关。'))['card']['valid']
    f.write_text('本月艺术社茶会安排另议。')
    assert not call('unclear','sync')['cards'][0]['valid']
    preview=call('held','recheck',dict(target=key))
    assert call('restored','recheck',dict(target=key,token=preview['token'],reviewer='虚构样本回放',
               reason='已查茶会原文，亦无涉及观察资格的更正。'))['card']['valid']
    put('E')
    assert not call('new rule','sync')['cards'][0]['valid']
    latest=release('new','revision',replaces=key)
    d=load('revision')
    k=call('read new','ask',load('request')|dict(topic=d['topic'],scope=d['scope']))['knowledge']
    assert k['id']==latest and len(k['roots'])==2 and not k['applicability_checked']
    return dict(steps=records,benign_automatic=automatic,extra_recheck_operations=2,review_ms=round(sum(r['ms'] for r in records
        if r['operation'] in ('approve','preview','recheck')),3),
        reviewer_minutes=None,selection='fixed reviewed demonstration',new_roots=len(k['roots']))

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(measure(Path(tmp)),indent=2))
