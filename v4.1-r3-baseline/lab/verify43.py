"""Read-only consistency checks for the recorded synthetic experiments."""
from pathlib import Path
from hashlib import sha256
import json

ROOT=Path(__file__).resolve().parents[1]
R2=ROOT.parent/'vaks-obsidian-v4.1-r2-20261214'
R1=ROOT.parent/'vaks-obsidian-v4.1-20261214'
def check(test,what):
    if not test:
        raise ValueError(what)

def manifest(root,name):
    found={}
    for row in (root/name).read_text().splitlines():
        expected,path=row.split('  ',1)
        check(path not in found and sha256((root/path).read_bytes()).hexdigest()==expected,path)
        found[path]=expected
    return found

def report(stem,root=ROOT):
    return json.loads((root/'reports'/(stem+'.json')).read_bytes())

def run():
    seals=[manifest(root,'sealed.sha256') for root in (R1,R2,ROOT)]
    before,after=seals[1:]
    check((ROOT/'base42.sha256').read_bytes()==(R2/'sealed.sha256').read_bytes(),'base')
    check({p for p in before if before[p]!=after.get(p)}=={'vaks/impact.py'},'unexpected code change')
    check(set(after)-set(before)=={'vaks/jieba-nominal.zlib'},'unexpected new runtime input')
    for root in (R1,R2):
        manifest(root,'delivery.sha256')
    check('Ran 359 tests' in (ROOT/'reports/release.log').read_text() and
          '\nOK\n' in (ROOT/'reports/release.log').read_text(),'regression log')
    check('AssertionError' in (ROOT/'reports/measure41.r2contract.log').read_text()
          and not report('measure43')['benign_automatic'],'unexpected hold missing')
    c=report('control41')
    check(c['source_before']==c['source_after'],'changed comparator')
    checks=0
    for case in c['observations']:
        for level,(chars,wire) in dict(normal=(1600,12000),chars=(205,12000),packet=(1600,1550)).items():
            results=case['queries'][level]
            check(results['arrival']['wire_sha256']==results['ondemand']['wire_sha256'],'unequal retrieval')
            for method,result in results.items():
                check(result['chars']<=chars and result['bytes']<=wire,'excess reading')
                checks+=1
    check(checks==144,'missing combinations')
    life=report('audit41.final')
    check(life['results']==report('audit41.final',R2)['results'] and len(life['results'])==19,'audit')
    check(life['engine_before']==life['engine_after'],'changed engine')
    q=report('phrases41.final')
    check(q['summary']==report('phrases41.r2final',R2)['summary'],'wording')
    sample=report('sample')
    check((sample['unchanged'],sample['approvals'],sample['verified'])==(336,0,58),'sample')
    check(report('mixed41.r3')['passed']==5 and report('mixed41.r2')['passed']==4,'mixed')
    check(report('concurrent')['committed']==1 and report('concurrent')['attempts']==4,'writer')
    check(report('bridge')['new_process']=='applied' and report('bridge')['changed_after_index']=='suspended','bridge')
    return dict(verified_seal_rows=list(map(len,seals)),wire_limits_checked=checks,
                identical_pairs=checks//4,lifecycle=len(life['results']),
                active_holds=report('activity41.final')['stats'],
                legacy_benign_test='failed and separately recorded',
                release_scope='isolated experiment only')

if __name__=='__main__':
    print(json.dumps(run(),indent=2))
