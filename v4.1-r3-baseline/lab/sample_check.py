"""Reinsert twelve deterministic files in a disposable clone of the frozen sample."""
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from vaks.flow import sync
from vaks.common import DEFAULT_DATA
from vaks.workspace import Workspace
from vaks.notebook import Book

def main():
    files=sorted(p.relative_to(DEFAULT_DATA) for p in DEFAULT_DATA.rglob('*.md'))
    assert len(files)==336
    added=set(files[::28])
    def fingerprint():
        return {p:hashlib.sha256((DEFAULT_DATA/p).read_bytes()).digest() for p in files}
    before=fingerprint()
    with tempfile.TemporaryDirectory() as tmp:
        vault=Path(tmp)/'snapshot'
        run=Path(tmp)/'run'
        def stage(paths):
            for p in sorted(paths):
                (vault/p.parent).mkdir(parents=True,exist_ok=True)
                shutil.copyfile(DEFAULT_DATA/p,vault/p)
            return sync(vault,run,'课程样本','课程样本')
        first=stage(set(files)-added)
        second=stage(added)
        assert not first['proposals'] and not first['cards'] and not second['cards']
        spans=0
        costs=[]
        with Workspace.open(run,semantic='off') as ws:
            book=Book(ws,'课程样本')
            assert book.proposals()==second['proposals']
            for proposal in book.proposals():
                assert Path(proposal['trigger']['relative_path']) in added
                assert not proposal['fact_authority']
                cost=0
                seen=set()
                for item in [proposal['trigger'], *proposal['related']]:
                    raw=(DEFAULT_DATA/item['relative_path']).read_bytes()
                    assert hashlib.sha256(raw).hexdigest()==item['source_sha256']
                    text='\n'.join(raw.decode('utf-8-sig').splitlines()[item['start']-1:item['end']])
                    assert text==item['text'] and hashlib.sha256(text.encode()).hexdigest()==item['excerpt_sha256']
                    rg={(item['doc_id'],idx) for idx in range(item['start'],item['end']+1)}
                    assert not rg & seen
                    seen.update(rg)
                    cost+=len(text)
                    spans+=1
                assert cost<=1600
                costs.append(cost)
        assert before==fingerprint()
        print(json.dumps(dict(initial=first['metrics']['scope_files'], added=len(added),
            proposals=len(costs),verified=spans,maximum=max(costs,default=0), unchanged=len(before),
            approvals=0,metrics=second['metrics']),indent=2))
if __name__=='__main__':
    main()
