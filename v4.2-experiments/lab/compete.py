"""Race four real local reviewers holding the same preview. Never use a live vault."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from lab.demo4 import FIXTURE, HERE, load

def main():
    with TemporaryDirectory() as tmp:
        vault=Path(tmp)/'notes'
        vault.mkdir()
        prefix=[sys.executable,'-B','-m','vaks.flow','--run',str(Path(tmp)/'db'),'--domain','社团']
        def run(command,args=None,*extra):
            p=subprocess.run([*prefix,command,*extra],cwd=HERE.parent,input=json.dumps(args),
                             text=True,capture_output=True,timeout=25)
            out=json.loads(p.stdout)
            assert p.returncode==(0 if out['ok'] else 1)
            return out
        def sync():
            return run('sync',None,'--space','社团','--folder',str(vault))
        for letter in 'AB':
            shutil.copyfile(FIXTURE/(letter+'.md'),vault/(letter+'.md'))
        assert sync()['ok']
        shutil.copyfile(FIXTURE/'C.md',vault/'C.md')
        proposal,=sync()['proposals']
        decision=load('decision')
        decision['proposal']=proposal['id']
        for item in decision['sources']:
            item['anchor'].pop('doc_id',None)
        preview=run('preview',decision)
        packet=dict(decision=preview['decision'],token=preview['token'])
        gate=Barrier(4,timeout=10)
        def approve(i):
            gate.wait()
            return run('approve',dict(packet, reviewer='核对员'+str(i)))
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(approve,range(4)))
        status=run('status')
        assert len(status['cards'])==sum(r['ok'] for r in results)==1
        errors=[r['error'] for r in results if not r['ok']]
        assert all(msg=='需指明这项判断的上一版' for msg in errors),errors
        print(json.dumps(dict(attempts=4,committed=1,refused=errors,
                              current_cards=len(status['cards'])),ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
