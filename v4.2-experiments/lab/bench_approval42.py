"""固定 R4 和 R5 的合成环境。只测两版均能签署并核引的预览，交错顺序。"""
import json
from pathlib import Path
import statistics
from hashlib import sha256
import subprocess, sys
from tempfile import TemporaryDirectory

def run():
    root=Path.cwd().resolve()
    out=Path(sys.argv[1])
    out.mkdir()
    def source(*args):
        return subprocess.check_output(['git',*args],cwd=root)
    engines={'R4':'b41468d54afa659c3b01a2947066fc3be95f469d','R5':'a088b440ea2a7a7e3ee1aa45bb81443d1b48c62e'}
    scripts=['lab/'+p+'.py' for p in ('catalogue42','verbatim42','scenario42')]
    matrix={}
    with TemporaryDirectory(prefix='vaks-r5-catalogue-timing-') as temp:
        for name,commit in engines.items():
            assert source('rev-parse',f'v4.2-{name.lower()}-engine^{{commit}}').decode().strip()==commit
            target=Path(temp)/name
            target.mkdir()
            archive=source('archive',commit,'--','settings.json','vaks')
            subprocess.run(['tar','-xf','-','-C',str(target)],input=archive,check=True)
            (target/'lab').mkdir()
            for p in scripts:
                (target/p).write_bytes(source('show',engines['R5']+':'+p))
        runs=[]
        for turn,order in enumerate((('R4','R5'),('R5','R4')),1):
            for name in order:
                target=Path(temp)/name
                print(turn,name,flush=True)
                script="""import sys
from pathlib import Path
import json
r=Path.cwd().resolve()
sys.path.insert(0,str(r))
from lab.catalogue42 import benchmark
import vaks.flow
assert Path(vaks.flow.__file__).resolve().parents[1]==r
print(json.dumps(benchmark(),ensure_ascii=False))"""
                result=json.loads(subprocess.check_output([sys.executable,'-I','-B','-c',script],cwd=target))
                assert len(result)==8
                runs.append(dict(turn=turn,tag=name,rows=result))
                (out/f'{turn}-{name}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
                for row in result:
                    assert row['signed'] and row['cited'] and len(row['preview_ms'])==7
                    key=row['key']+('/exact' if row['exact'] else '/short')+'/'+str(row['count'])
                    matrix.setdefault(key,{}).setdefault(name,[]).extend(row['preview_ms'])
        for group in matrix.values():
            for name,times in group.items():
                assert len(times)==14
                group[name]=round(statistics.median(times),3)
        combined=dict(commits=engines,workload={p:sha256((target/p).read_bytes()).hexdigest() for p in scripts},medians=matrix,runs=runs)
        (out/'merged.json').write_text(json.dumps(combined,ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(matrix,indent=2),flush=True)

if __name__=='__main__':
    run()
