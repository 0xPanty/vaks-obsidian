"""Real stdio sessions and independent reviewer against disposable Markdown."""
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import contextmanager
import subprocess,sys,json
from vaks.indexing import index
from vaks.common import digest
ROOT=Path(__file__).resolve().parent.parent


def invoke(file,*args,check=True):
    return subprocess.run([sys.executable,'-B',file,*args],text=True,cwd=ROOT,check=check,capture_output=True)

@contextmanager
def session(run,capture=False):
    cmd=[sys.executable,'-B','pilot_mcp.py','--run',str(run),'--domain','艺展','--bank','qa']
    if capture:
        cmd.append('--capture')
    if '--peer' in sys.argv:
        cmd.append('--peer')
    p=subprocess.Popen(cmd,cwd=ROOT,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    def call(method,**params):
        call.i+=1
        msg={'jsonrpc':'2.0','id':call.i,'method':method,'params':params}
        if method.startswith('notifications/'):
            msg.pop('id')
        p.stdin.write(json.dumps(msg)+'\n')
        p.stdin.flush()
        if 'id' in msg:
            x=json.loads(p.stdout.readline())
            assert x['id']==call.i
            return x
    call.i=0
    def tool(name,**args):
        x=call('tools/call',name=name,arguments=args)
        assert 'result' in x and not x['result']['isError'],x
        return x['result']['structuredContent']
    try:
        response=call('initialize',protocolVersion='2025-11-25',capabilities={},clientInfo={'name':'test','version':'1'})
        assert response['result']['serverInfo']['name']=='vaks-trial'
        call('notifications/initialized')
        names=[t['name'] for t in call('tools/list')['result']['tools']]
        assert names==(['ask','check','finish'] if capture else ['ask','check'])
        for disallowed in ['learn','list','rate','revoke','record','mark']:
            assert 'error' in call('tools/call',name=disallowed,arguments={})
        assert 'error' in call('tools/call',name='record',arguments={'topic':'xx'})
        yield tool
    finally:
        p.stdin.close()
        assert p.wait(10)==0,p.stderr.read()
        p.stdout.close()
        p.stderr.close()

def main():
    with TemporaryDirectory() as temp:
        notes=Path(temp)/'notes'
        run=Path(temp)/'index'
        notes.mkdir()
        file=notes/'云间展通知.md'
        file.write_text('云间展普通观众凭票入场。\n'+'请在现场遵守规则。\n'*20+'闭馆后通道清场。')
        raw=digest(file.read_bytes())
        index(notes,run,space='艺展',frozen=False)
        args=dict(question='云间展入场凭什么',topic='入场',subject='云间展')
        log={}
        with session(run) as s:
            q=s('ask',**args,budget=25)
            assert q['used']==0 and not (run/'learning-v4-qa.sqlite').exists()
            log['initial']=q['memory']['state']
        with session(run,True) as s:
            r=s('ask',**args)
            claim=dict(item=1,status='supported',text='普通观众凭票入场。',
                       sources=[dict(ref=r['hits'][0]['ref'],start=1,end=1)])
            bad=s('finish',packet_id=r['packet_id'],claims=[dict(claim,text='票价为999元。')])
            assert not bad['saved'] and bad['citation_status']!='positions_checked'
            log['unseen_number']=bad['citation_status']
            done=s('finish',packet_id=r['packet_id'],claims=[claim])
            assert done['status']=='candidate' and not done['fact_authority'],done
            log['auto_capture']=done['status']
        with session(run) as s:
            aft=s('ask',**args,budget=25)
            log['before_external_check']=aft['memory']['state']
            assert aft['used']==0 and log['before_external_check']=='suspended'
        inp=dict(id=done['id'],task=dict(**args,domain='艺展'))
        cli=['peer_review.py','--run',str(run),'--bank','qa']
        def external(data,apply=False):
            return subprocess.run([sys.executable,'-B',*cli,*(['--apply'] if apply else [])],
                                  text=True,input=json.dumps(data),cwd=ROOT,capture_output=True)
        view=json.loads(external(inp).stdout)
        assert view['sources'][0]['excerpt']=='云间展普通观众凭票入场。'
        assert external(dict(inp,decision='allow',token='wrong'),True).returncode!=0
        assert json.loads(external(dict(inp,decision='hold',token=view['token']),True).stdout)['status']=='candidate'
        released=json.loads(external(dict(inp,decision='allow',token=view['token']),True).stdout)
        assert released['status']=='active'
        log['released']='independent'
        with session(run) as s:
            r=s('ask',**dict(args,question='普通游客凭什么进云间展？'),budget=25)
            assert r['used']>0 and r['memory']['id']==released['id']
            assert s('check',packet_id=r['packet_id'],claims=[claim])['citation_status']=='positions_checked'
            log['new_process']=r['memory']['state']
        assert raw==digest(file.read_bytes())
        file.write_text('\n'+file.read_text())
        with session(run) as s:
            r=s('ask',**args,budget=25)
            assert r['memory']['state']!='applied'
            log['changed_before_index']=r['memory']['state']
        index(notes,run,space='艺展',frozen=False)
        with session(run) as s:
            r=s('ask',**args,budget=25)
            assert r['memory']['state']!='applied'
            log['changed_after_index']=r['memory']['state']
        print(json.dumps(log,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
