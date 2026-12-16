"""Verify the local AI5 bundle against Git, then replay only from a clean archive."""
from __future__ import annotations

from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from lab.ai5_audit import locked
from lab.ai5_meter import measure
from lab.ai5_wire import DELIVERY,check
from vaks.common import canonical,digest,parse_message

ROOT = Path(__file__).resolve().parents[1]
BASE = '8d612c0195637a535acdd00092d095ad60a246fc'
PATCH = 'b1f84de70f88ca0158b64c5c6a0cf5958405d6f0'
TREES = {BASE:'a4b22a37ce06c89b1480635256e14a67387ebb97',
         PATCH:'30ac5b938bbf724a46eb12770264d2bf6f65db2c'}
INDEX = '清单.json'
HASH = '清单.sha256'
FIRST = DELIVERY/'回归'/'b1f84de.txt'
LATEST = DELIVERY/'回归'/'最终干净全量.txt'
REPLAYS = (
    'history all','audit','reading --replay','run all','controls','recovery',
    'active cold before','active cold first','active cold all',
    'active lesson before','active lesson all','active diary before','active diary all',
    'active studio before','active studio all','long all','aftercare',
    'method all','results','meter --check','owner','owner cost','report --check',
    'owner init','owner pause','owner study','owner resume','owner study','owner study',
    'owner archive','owner cancel','owner status',
)
OFFLINE = """
import runpy,sys
from lab import ai5_wire
def offline(*args,**kwargs):
    raise AssertionError('offline_required')
ai5_wire._live=offline
sys.argv=sys.argv[1:]
runpy.run_module(sys.argv[0],run_name='__main__')
"""


def git(*args):
    return subprocess.check_output(['git','--no-optional-locks',*args],cwd=ROOT)


def info():
    head = git('rev-parse','HEAD').decode().strip()
    check(git('branch','--show-current').strip()==b'work/ai5' and not git('remote').strip()
          and not (ROOT/'.git/objects/info/alternates').exists() and (ROOT/'.git').is_dir(),
          'not_isolated')
    check(git('rev-parse',PATCH+'^^').decode().strip()==BASE and all(
          git('rev-parse',h+'^{tree}').decode().strip()==tree for h,tree in TREES.items()),'wrong_base')
    check(not git('status','--porcelain').strip(),'dirty_source')
    revisions = []
    previous = PATCH
    for line in git('log','--reverse','--format=%H%x09%P%x09%T%x09%s',PATCH+'..HEAD').decode().splitlines():
        commit,parent,tree,subject = line.split('\t',3)
        check(parent==previous,'unexpected_parent')
        revisions.append(dict(commit=commit,parent=parent,tree=tree,subject=subject))
        previous = commit
    check(revisions and previous==head,'missing_commit')
    changed = git('diff','--name-only','-z',PATCH,head).decode().rstrip('\0').split('\0')
    code = []
    for path in changed:
        check(path.startswith(('lab/ai5_','tests/test_ai5_','docs/AI5')) or path=='README.md'
              or path in {'vaks/'+n+'.py' for n in ('ai5','folio42','session42','inquiry5','revision42',
                  'lens42','clarify42','flow','notebook','ideas42')},'outside_source_plan')
        raw = git('show',head+':'+path)
        check(not (ROOT/path).is_symlink() and (ROOT/path).read_bytes()==raw,'source_bytes_changed')
        code.append(dict(file=path,sha256=digest(raw),bytes=len(raw)))
    return dict(original=BASE,receipt_patch=PATCH,trees=TREES,head=head,
                branch='work/ai5',remotes=[],commits=revisions,files=code)


def inventory(folder):
    """Walk the worker's own explicit delivery only. Never follow links outside it."""
    check(folder.is_dir() and not folder.is_symlink(),'missing_delivery')
    files = []
    def visit(parent):
        for p in sorted(parent.iterdir()):
            check(not p.is_symlink(),'linked_delivery_file')
            if p.is_dir():
                visit(p)
            else:
                check(p.is_file(),'special_file')
                path = p.relative_to(folder).as_posix()
                if path in (HASH,INDEX) or p.name=='.DS_Store':
                    continue
                raw = p.read_bytes()
                files.append(dict(file=path,sha256=digest(raw),bytes=len(raw)))
    visit(folder)
    return files


def compare_tests(old,new):
    def parse(text):
        count = re.search(r'(?m)^Ran (\d+) tests in ',text)
        check(count,'incomplete_test_log')
        errors = sorted(re.findall(r'(?m)^(?:ERROR|FAIL): .+$',text))
        return int(count[1]),errors
    start,before = parse(old)
    count,after = parse(new)
    check(start==858 and len(before)==3 and count>start and before==after and
          'FAILED (errors=3)' in new and new.count("No module named 'study'")==2
          and 'FileNotFoundError' in new,'different_regression')
    return dict(baseline=start,full=count,unchanged_errors=after,added=count-start,failures=0,
                state='inherited_errors',verified=count-len(after))


def manifest():
    source = info()
    regression = LATEST.read_text()
    check(regression.startswith('git '+source['head']+'\n'),'tested_head_not_delivered')
    compare = compare_tests(FIRST.read_text(),regression)
    check(locked(DELIVERY/'总账.json')['payload']==measure(),'inconsistent_meter')
    return dict(format=1,source=source,regression=compare,delivery=inventory(DELIVERY))


def put(path,data):
    check(not path.is_symlink(),'linked_output')
    if path.exists():
        check(path.read_bytes()==data,'immutable_delivery_differs')
    else:
        with path.open('xb') as f:
            f.write(data)


def seal():
    source = info()
    compare = compare_tests(FIRST.read_text(),LATEST.read_text())
    extra = ['','## 本机核对','','独立副本位于 '+chr(96)+str(ROOT)+chr(96)+'，分支 work/ai5，无远程。',
             f"干净全量共 {compare['full']} 项，{compare['verified']} 项通过，保留原有三项缺失。",
             '完整源码和本地附件散列见清单.json。清单本身的摘要在清单.sha256。','',
             '原交付 '+BASE+'  ','独立回执修复 '+PATCH+'  ','']
    extra.extend('- '+r['commit']+' '+r['subject'] for r in source['commits'])
    text = (ROOT/'docs/AI5事项短报.md').read_text()+'\n'.join(extra)+'\n'
    put(DELIVERY/'事项短报.md',text.encode())
    put(DELIVERY/'复审摘录.md',(ROOT/'docs/AI5复审摘录.md').read_bytes())
    raw = (json.dumps(manifest(),indent=2,ensure_ascii=False)+'\n').encode()
    put(DELIVERY/INDEX,raw)
    put(DELIVERY/HASH,(digest(raw)+'  '+INDEX+'\n').encode())


def verify():
    now = manifest()
    raw = (DELIVERY/INDEX).read_bytes()
    check((DELIVERY/HASH).read_text()==digest(raw)+'  '+INDEX+'\n' and
          canonical(parse_message(raw))==canonical(now),'delivery_changed')
    print('head',now['source']['head'],'changed files',len(now['source']['files']),
          'delivery files',len(now['delivery']),'sha256',digest(raw),flush=True)


@contextmanager
def archive(commit):
    parent = ROOT/'run'
    check(not parent.is_symlink(),'linked_sandbox')
    parent.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='ai5-verify-',dir=parent) as d:
        base = Path(d)
        child = base/'source'
        child.mkdir()
        target = base/'code.tar'
        with target.open('wb') as f:
            subprocess.run(['git','archive',commit],cwd=ROOT,stdout=f,check=True)
        with tarfile.open(target) as bundle:
            for item in bundle:
                p = Path(item.name)
                check(not p.is_absolute() and '..' not in p.parts and (item.isdir() or item.isfile()),
                      'invalid_archive_member')
                bundle.extract(item,path=child)
        home = base/'home'
        home.mkdir()
        env = dict(HOME=str(home),LANG='en_US.UTF-8',PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',
                   PATH='/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin')
        yield child,env


def invoke(root,env,*args):
    run = subprocess.run([sys.executable,'-B',*args],cwd=root,env=env,
                         stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=2400)
    return run.returncode,run.stdout.decode()


def baseline():
    """Run only the public AI4 probe against a clean export of the original patch."""
    with archive(PATCH) as (folder,env):
        shutil.copyfile(ROOT/'lab/ai5_baseline.py',folder/'lab/ai5_baseline.py')
        code,text = invoke(folder,env,'-m','lab.ai5_baseline','--all-wires')
        if code:
            print(text[-1600:])
            raise SystemExit(code)
        old = parse_message((DELIVERY/'回归/旧路径.json').read_bytes())
        result = parse_message(text)
        check(result==old,'old_probe_drift')
        print('verified original patch',PATCH,result['wires']['equal_packet_and_reply'])


def deep():
    head = git('rev-parse','HEAD').decode().strip()
    before = inventory(DELIVERY)
    with archive(head) as (folder,env):
        dest = folder/DELIVERY.name
        shutil.copytree(DELIVERY,dest,symlinks=True)
        check(inventory(dest)==before,'copied_different_receipts')
        for p in dest.rglob('*'):
            if p.is_file():
                p.chmod(0o400)
        for spec in REPLAYS:
            command,*args = spec.split()
            code,text = invoke(folder,env,'-c',OFFLINE,'lab.ai5_'+command,*args)
            if code:
                print(text[-2000:])
                raise SystemExit(code)
            print('offline',spec,'ok',flush=True)
        check(inventory(dest)==before==inventory(DELIVERY),'replay_wrote_to_delivery')


def regression():
    head = git('rev-parse','HEAD').decode().strip()
    print('git',head,flush=True)
    with archive(head) as (folder,env):
        code,text = invoke(folder,env,'-m','unittest','discover','-s','tests','-t','.')
    print(text,flush=True)
    print('raw unittest exit',code,flush=True)
    print('comparison',compare_tests(FIRST.read_text(),text),flush=True)
    # Keep the real suite exit code. Known missing study inputs remain errors.
    raise SystemExit(code)


def main():
    options = ArgumentParser(description=__doc__)
    mode = options.add_mutually_exclusive_group()
    for key in ('seal','baseline','deep','regression'):
        mode.add_argument('--'+key,action='store_true')
    a = options.parse_args()
    if a.baseline:
        baseline()
    elif a.regression:
        regression()
    elif a.deep:
        deep()
    else:
        if a.seal:
            seal()
        verify()


if __name__=='__main__':
    main()
