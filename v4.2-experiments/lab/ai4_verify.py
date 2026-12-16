"""Offline recording, independent arithmetic replay and local manifest checks.

No archives leave this machine. Run from the AI4 Git root. A complete run
creates a new directory. Never overwrite an earlier run to make it pass.
"""
from __future__ import annotations

from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import subprocess
import sys

from lab.ai4_balance import balance
from lab.ai4_plan import BASE,DIGEST,PLAN
from lab.ai4_pro_plan import DIGEST as SUPPLEMENT
from vaks.common import parse_message
from vaks.learning import require

ROOT=Path(__file__).resolve().parents[1]
SOURCE=('vaks/*','settings.json','lab/scenario42.py','lab/ai4*.py','tests/test_ai4*.py',
        'README.md','docs/AI4*.md','dev/check.py','dev/test_check.py','dev/hooks/pre-commit','AGENTS.md')
RUNS=(
    ('plan.json','lab.ai4_plan'),
    ('pro-plan.json','lab.ai4_pro_plan'),
    ('ai3.json','lab.ai4_safety --base --json'),
    ('ai4.json','lab.ai4_safety --json'),
    ('matrix.json','lab.ai4_matrix'),
    ('compare.json','lab.ai4_compare'),
    ('surfaces.json','lab.ai4_surfaces'),
    ('edges.json','lab.ai4_edges'),
    ('demo.txt','lab.ai4_demo'),
    ('trial.txt','lab.ai4_trials --out'),
    ('legacy-bridge.json','lab.ai4_pro_bridge'),
    ('pro.json','lab.ai4_pro'),
    ('opening.json','lab.ai4_pro_faults'),
    ('pro-demo.txt','lab.ai4_pro_demo'))
MANIFEST='交付.sha256'
RUNTIME='运行.sha256'


def git(*args):
    return subprocess.check_output(['git','--no-optional-locks',*args],cwd=ROOT).decode().strip()


def head():
    require(Path(git('rev-parse','--show-toplevel'))==ROOT and
            not git('status','--porcelain','--untracked-files=normal'),
            '请从已核验、无未提交开发文件的 AI4 副本运行。')
    current=git('rev-parse','HEAD')
    git('merge-base','--is-ancestor',BASE,current)
    return current


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def manifest(folder,paths):
    lines=[]
    for rel in sorted(paths):
        f=folder/rel
        require('\n' not in rel and '\r' not in rel and '\\' not in rel and
                f.is_relative_to(folder) and f.resolve()==f and f.is_file(),
                '路径必须是交付目录内独立的普通文件。')
        lines.append(sha(f)+'  '+rel+'\n')
    return ''.join(lines)


def runtime():
    # Only the named development runtime, replay drivers, tests and new notes.
    names=git('ls-files','-z','--',*SOURCE).rstrip('\0').split('\0')
    require('vaks/ai4.py' in names and 'vaks/inspection42.py' in names and
            'lab/ai4_pro.py' in names and 'settings.json' in names,'运行材料缺失。')
    return manifest(ROOT,names)


def load(path):
    return parse_message(path.read_bytes())


def validate_blanks(blank,diagnostics):
    from lab.ai4_account import checksum
    expected={}
    for row in diagnostics:
        for group,tag in [('diagnostic',[]),('edits',['edit'])]:
            for method,entry in row[group].items():
                ident=checksum([row['id'],row['related'],*tag,method])
                expected[ident]=entry['wire_input']
    require(len(blank)==len(expected)==288 and all(r['response'] is None for r in blank)
            and {r['id']:checksum(r['request']) for r in blank}==expected,
            '待测阅读输入与实际控制组读包不一致或已有回答。')


def validate_cells(packet,score):
    expected=[(x['id'],x['case']['affected'],x['case']['access']) for x in PLAN['cells']]
    require(packet['plan']==DIGEST and
            [(r['id'],r['affected'],r['access']) for r in packet['rows']]==expected,
            '更正场景与分母不一致。')
    require(json.loads(json.dumps(score(packet['rows'])))==packet['total'],'三十格汇总复算不一致。')


def replay_arithmetic(out):
    from lab.ai4_trials import CASES,priors,read
    from lab.ai4_score import summarise
    from lab.ai4_pro import score
    from lab.ai4_matrix import totals
    from lab.ai4_safety import summary
    from lab.ai4_surfaces import summarise as surfaces
    from lab.ai4_compare import score as paired
    from lab.ai4_pro_plan import PLAN as pro_plan
    require(load(out/'plan.json')==json.loads(json.dumps(dict(freeze=DIGEST,**PLAN))) and
            load(out/'pro-plan.json')==json.loads(json.dumps(dict(sha256=SUPPLEMENT,plan=pro_plan))),
            '实际事前约定与快照不同。')
    experiment=out/'experiment'
    diagnostics=read(experiment/'B.jsonl')
    trial=summarise(priors(experiment),diagnostics,read(experiment/'C.jsonl'),CASES)
    require(json.loads(json.dumps(trial))==load(experiment/'summary.json'),'六路得分复算不一致。')
    blank=read(experiment/'reader-blank.jsonl')
    validate_blanks(blank,diagnostics)
    pro=load(out/'pro.json')
    require(score(pro['trace'])==pro['summary'],'连续修订得分复算不一致。')
    matrix=load(out/'matrix.json')
    validate_cells(matrix,totals)
    for name,fn in [('ai3.json',summary),('ai4.json',summary),('surfaces.json',surfaces)]:
        validate_cells(load(out/name),fn)
    comparison=load(out/'compare.json')
    require(paired(deepcopy(comparison['rows']))==comparison,'同批留问或送达结果复算不一致。')
    return dict(cells=len(matrix['rows']),chains=trial['independent_chains'],answers=trial['outputs'],
                supplement=pro['summary']['passed'],blank=len(blank))


def record(folder):
    revision=head()
    source=runtime()
    folder.mkdir()
    info=dict(head=revision,base=BASE,tree=git('rev-parse','HEAD^{tree}'),
              python=platform.python_version(),plan=DIGEST,supplement=SUPPLEMENT,
              external_model=None,reader='deterministic',semantic='off',
              commands=[v+(' experiment' if k=='trial.txt' else '') for k,v in RUNS])
    (folder/RUNTIME).write_text(source,encoding='utf-8')
    (folder/'versions.json').write_text(json.dumps(info,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    (folder/'commits.txt').write_text(git('log','--reverse','--format=%H %s',BASE+'..HEAD')+'\n',encoding='utf-8')
    for name,command in RUNS:
        print(name,flush=True)
        cmd=[sys.executable,'-B','-m',*command.split()]
        if name=='trial.txt':
            cmd.append(str(folder/'experiment'))
        with (folder/name).open('xb') as stream:
            subprocess.run(cmd,cwd=ROOT,stdout=stream,
                           stderr=stream if name=='trial.txt' else None,check=True)
    require(head()==revision and source==runtime(),'运行期间开发快照发生变化。')
    data=replay_arithmetic(folder)
    with (folder/'总账.json').open('x',encoding='utf-8') as stream:
        print(json.dumps(balance(folder),ensure_ascii=False,indent=2),file=stream)
    return data


def entries(out):
    require(out.resolve()==out and out.is_dir(),'交付目录不允许重定向。')
    files=[]
    for f in out.rglob('*'):
        require(not f.is_symlink(),'交付物内不能含符号链接。')
        if f.is_dir() or f==out/MANIFEST:
            continue
        require(f.suffix in ('.txt','.md','.sha256','.json','.jsonl','.html'),
                '交付中包含未登记类型。')
        files.append(f.relative_to(out).as_posix())
    return files


def check(out,*,seal=False):
    files=entries(out)
    require({k for k,_ in RUNS}<=set(files),'缺少原始运行结果。')
    info=load(out/'versions.json')
    require(head()==info['head'] and git('rev-parse','HEAD^{tree}')==info['tree']
            and info['base']==BASE and info['plan']==DIGEST and info['supplement']==SUPPLEMENT,
            '交付快照、祖先或开发约定不一致。')
    require((out/RUNTIME).read_text(encoding='utf-8')==runtime(),'运行文件不一致。')
    data=replay_arithmetic(out)
    require(balance(out)==load(out/'总账.json'),'额外开销或配对统计与原始记录不一致。')
    actual=manifest(out,files)
    path=out/MANIFEST
    if seal:
        with path.open('x',encoding='utf-8') as stream:
            stream.write(actual)
    require(not path.is_symlink() and actual==path.read_text(encoding='utf-8'),
            '交付内容已变化或清单不匹配。')
    return dict(data,head=info['head'],files=len(files),manifest=sha(path))


def main():
    parser=ArgumentParser(description='隔离副本录制、复算和检查。只处理当前仓库根目录下新建的 AI4 交付目录。')
    parser.add_argument('operation',choices=('run','seal','verify'))
    parser.add_argument('directory')
    a=parser.parse_args()
    require(re.fullmatch(r'AI4[\w.-]+',a.directory),'目录名须以 AI4 开头，不能含路径分隔符。')
    out=ROOT/a.directory
    require(out.resolve()==out,'交付目录不允许重定向。')
    result=record(out) if a.operation=='run' else check(out,seal=a.operation=='seal')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
