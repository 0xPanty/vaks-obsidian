"""Run the supported 4.2 JSON commands in distinct processes, using fake notes only."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .scenario42 import SUBJECT,TOPIC,SCOPE,CLAIM,QUESTION,REASON
from .experience42 import UPDATED,FINAL,OTHER
from .compare42 import ROOT,fingerprint


def digest(text):
    return sha256(text.encode('utf-8')).hexdigest()


def check():
    steps=[]
    with TemporaryDirectory(prefix='flow-42-') as home:
        notes=Path(home)/'fiction'
        run=Path(home)/'run'
        notes.mkdir()

        def put(key,line):
            body='---\nvaks_id: '+key+'\n---\n'+line+'\n'
            (notes/(key+'.md')).write_text(body)
            return dict(anchor=dict(doc_id=key,relative_path=key+'.md',start=4,end=4,
                                    source_sha256=digest(body),excerpt_sha256=digest(line)))

        def call(cmd,data=None,reject=False):
            argv=[sys.executable,'-B','-m','vaks.flow','--run',str(run),'--domain','展务',
                  '--bank','demo',cmd]
            if cmd=='sync':
                argv+=['--folder',str(notes),'--space','展务','--defer']
            p=subprocess.run(argv,cwd=ROOT,input=json.dumps(data or {},ensure_ascii=False),
                             text=True,capture_output=True,timeout=30)
            row=json.loads(p.stdout)
            if p.returncode!=int(reject) or row['ok']==reject or p.stderr:
                raise RuntimeError((cmd,p.returncode,p.stdout[:300],p.stderr[:300]))
            steps.append(dict(operation=cmd,expected='reject' if reject else 'ok',
                              outcome='rejected' if reject else 'ok',explanation=row.get('error')))
            return row

        ref=put('ordinary',CLAIM)
        call('sync')
        draft=dict(subject=SUBJECT,topic=TOPIC,scope=SCOPE,statement=CLAIM,reason=REASON,
                   exceptions='其他场馆与特殊批次另查。',aliases=['松展社'],branches=[['S1']],sources=[ref])
        preview=call('preview',draft)
        key=call('approve',dict(decision=preview['decision'],token=preview['token'],reviewer='模拟审核'))['card']['id']
        rev=call('status')['revision']
        ask=dict(subject=SUBJECT,topic=TOPIC,scope=SCOPE,question=QUESTION)
        assert call('ask',ask)['knowledge']['statement']==CLAIM
        put('notice',OTHER)
        call('sync')
        assert 'statement' not in call('ask',ask)['knowledge']
        selected=call('trace',dict(question='松展社以前几点截止？'))['items'][0]
        assert selected['id']==key and 'historical' not in selected
        detail=call('trace',dict(target=key,known_revision=rev))
        assert not detail['usable_now'] and detail['items'][0]['historical']['evidence'][0]['text']==CLAIM
        queue=call('triage',{})
        checks=[v['key'] for v in queue['items'][0]['changes'] if not v['screened_out']]
        action=dict(target=key,verdict='conflict',reason='同一批展板的时限有两种说法。',checked=checks,
                    citation=dict(doc_id='notice',line=4))
        proposal=call('resolve',dict(actions=[action]))
        commit=dict(actions=[action],token=proposal['token'],reviewer='模拟审核')
        call('resolve',commit)
        call('resolve',commit,reject=True)
        call('recheck',dict(target=key),reject=True)
        ref=put('answer',FINAL)
        call('sync')
        newer=draft|dict(replaces=key,statement=UPDATED,sources=[ref],
                         reason='管理处针对同一批展板作出裁定。',
                         settlement=dict(evidence=1,grounds='核对了模拟管理处的权限、对象及原文。'))
        decision=call('preview',newer)
        assert not decision['resolution']['required']
        refreshed=call('approve',dict(decision=decision['decision'],token=decision['token'],reviewer='模拟审核'))
        active=refreshed['card']['id']
        assert call('ask',ask)['knowledge']['statement']==UPDATED
        assert call('trace',dict(target=key))['items'][0]['now']['reason']=='replaced'
        call('withdraw',dict(target=active,revision=refreshed['revision'],reason='撤回新版本'))
        assert 'statement' not in call('ask',ask)['knowledge']
        assert not any(k['valid'] for k in call('status')['cards'])
        assert all('decision' not in e for e in call('history')['history'])
    assert not Path(home).exists()
    return dict(engine=fingerprint(ROOT),kind='separate_cli_processes',count=len(steps),
                temporary_directory_removed=True,steps=steps)


if __name__=='__main__':
    print(json.dumps(check(),ensure_ascii=False,indent=2))
