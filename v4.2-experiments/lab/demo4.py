"""Replay the two independently reviewed fictional packets, in a disposable vault."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
FIXTURE=HERE/'relay4'


def load(name):
    return json.loads((FIXTURE/(name+'.json')).read_text(encoding='utf-8'))


def main():
    for row in (FIXTURE/'originals.sha256').read_text().splitlines():
        sha,name=row.split()
        if hashlib.sha256((FIXTURE/name).read_bytes()).hexdigest()!=sha:
            raise ValueError('演示样本已变化')
    print('青岚观鸟社 · 虚构样本 · 复演两次已有审核')
    print('每步启动新的本地进程。临时目录在退出时清除。')
    with TemporaryDirectory(prefix='vaks-demo-') as tmp:
        vault=Path(tmp)/'notes'
        vault.mkdir()
        run=Path(tmp)/'run'
        def command(name,payload=None,*args):
            p=subprocess.run([sys.executable,'-B','-m','vaks.flow','--run',str(run),'--domain','社团',
                              name,*args],input=json.dumps(payload),cwd=HERE.parent,text=True,capture_output=True)
            if p.returncode:
                raise RuntimeError(p.stdout or p.stderr)
            return json.loads(p.stdout)

        def put(*files):
            for letter in files:
                shutil.copyfile(FIXTURE/(letter+'.md'),vault/(letter+'.md'))
            return command('sync',None,'--folder',str(vault),'--space','社团')

        def replay(stem,prior=None,proposal=None):
            # Only rebind this fixture's versions inside this throwaway folder.
            d=load(stem)
            archive=load('review2' if prior else 'preview')['decision']
            assert all(d[key]==archive[key] for key in d if key!='sources')
            for old,item in zip(archive['sources'],d['sources'],strict=True):
                ref=item['anchor']
                assert all(ref[k]==v for k,v in old['anchor'].items())
                ref.pop('doc_id',None)
            if prior:
                d['replaces']=prior
            else:
                d['proposal']=proposal
            view=command('preview',d)
            assert view['decision']['statement']==archive['statement']
            approval=command('approve',dict(decision=view['decision'],token=view['token'],
                                              reviewer='虚构固定样本复演'))
            return approval['card']['id']

        def ask(task):
            result=command('ask',task)
            k=result['knowledge']
            assert not k.get('fact_authority')
            return k,[h['relative_path'] for h in result['hits'] if h['origin']=='reviewed_evidence']

        assert put('A','B')['initial']
        third=put('C')
        candidate,=third['proposals']
        assert not third['cards'] and candidate['status']=='candidate'
        assert {r['relative_path'] for r in candidate['related']}=={'A.md','B.md'}
        print('\n1　无人提问时，新入库的 C 找到 A 和 B。当前仅有待核线索。')
        for item in [candidate['trigger'],*candidate['related']]:
            print('   ',item['relative_path'],item['text'])
        original=replay('decision',proposal=candidate['id'])
        q=load('request')
        print('\n2　复演第一次审核后，换进程提问。')
        print('   ',q['question'])
        k,_=ask(q)
        assert 'statement' not in k and len(k['options'])==1
        selection=q|k['options'][0]
        k,files=ask(selection)
        assert k['id']==original and sorted(files)==['A.md','B.md','C.md']
        print('   ',k['statement'])
        print('   ',k['exceptions'])
        fourth=put('E')
        k,_=ask(selection)
        assert original in fourth['affected'] and k['status']=='suspended' and 'statement' not in k
        print('\n3　未链接旧卡的 E 到达，旧判断自动暂停。')
        print('   ',(vault/'E.md').read_text().strip())
        new=replay('revision',prior=original)
        assert 'statement' not in ask(selection)[0]
        k,_=ask(q)
        k,files=ask(q|k['options'][0])
        assert k['id']==new and sorted(files)==['A.md','E.md']
        print('\n4　复演独立修订复核后，只需 A 和 E 就能支持当前推断。')
        print('   ',k['statement'])
        print('   ',k['exceptions'])
        status=command('status')
        assert [card['status'] for card in status['cards']]==['suspended','reviewed']
        print('\n通过。旧版留在历史里，旧范围无法取回旧判断。')
        print('归纳和审阅来自这次独立助手实验。演示只重放固定样本。')


if __name__=='__main__':
    main()
