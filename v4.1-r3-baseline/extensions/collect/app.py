"""Optional companion. Combine only inspected lines under one original, default-scope question."""
import argparse
from pathlib import Path
from time import time as now
import os
import webbrowser
from vaks.common import DEFAULT_RUN, IntegrityError
from vaks.workspace import Workspace, params, state
from vaks.webapp import LocalServer, STATIC
from vaks.planning import Request, classify
from vaks.reviewed import ReviewMap
from vaks.blocks import inferred_role
from vaks.policy import domains, validity

HERE=Path(__file__).resolve().parent

class Collector:
    def __init__(self,ws):
        self.ws=ws
        self.snap=ws.snapshot
        self.files={d:dict(doc_id=d,path=n.path,first=n.front_end+1,last=len(n.lines))
                    for d,n in sorted(self.snap.notes.items(),key=lambda item:item[1].path.casefold())
                    if self.snap.space in domains(n,self.snap.space) and len(n.lines)>n.front_end}

    def invoke(self,op,args):
        ws=self.ws
        with ws.lock:
            ws._current()
            if not isinstance(args,dict):
                raise ValueError("请检查填写内容。")
            if op=='health':
                params(args)
                return dict(space=self.snap.space,files=list(self.files.values()))
            if op=='search':
                return self.page(args)
            if op=='preview':
                return self.preview(args)
            if op=='mark':
                params(args,('packet_id','confirmed'))
                if args['confirmed'] is not True or ws.read_only:
                    raise IntegrityError("只允许在可写会话中明确确认后保存。")
                p=self.receipt(args['packet_id'],'collect-preview')
                self.check(p['question'],p['ledger'],p['hits'])
                mark=ws.invoke('mark',dict(packet_id=args['packet_id'],confirmed=True,
                                      sources=[dict(ref=h['ref']) for h in p['hits']],
                                      kind='prefer',ttl_days=90))
                if not 0 <= now()-mark['created_at'] < 90*86400:
                    raise IntegrityError("已有相同标记，已到期或登记时间异常。本次未续期，请回主程序核对后明确选择更新有效期。")
                return {'saved':True}
            raise ValueError("这里仅支持补记原文位置。")

    def receipt(self,pid,method):
        p=self.ws._check_version(pid)
        if p['method']!=method:
            raise IntegrityError("请从本页选段，预览全部原文再保存。")
        return p

    def check(self,q,ledger,hits):
        with state(self.ws.run,self.snap) as (_,tl):
            if tl.version()!=ledger:
                raise IntegrityError("已出现新登记，请重新核对。")
            view=ReviewMap(tl,Request(q))
            if view.ambiguous or view.ambiguous_name or view.scope_notes:
                raise IntegrityError("存在重名或范围疑问，请用完整名称重新补记。")
            for h in hits:
                n=self.snap.verify(h)
                if n.doc_id not in self.files or h['start']<=n.front_end:
                    raise IntegrityError("只接受本库默认范围的正文。")
                if view.mode not in ('quote','history') and (
                    view.overlaps(h) or n.doc_id in view.unlocated or inferred_role(n)=='draft'
                    or validity(n)!='no_explicit_exclusion'):
                    raise IntegrityError("所选位置涉及草稿、待核、失效或未定位的旧依据，请先核对变更。")

    def issue(self,q,ledger,hits,method):
        payload=dict(snapshot=self.snap.fingerprint,space=self.snap.space,ledger=ledger,mode=classify(q),
                     plan=dict(domain=self.snap.space,checklist=[]),requested_mode='auto',query_key='',hits=hits)
        return self.ws.desk.issue(q,payload,method=method)['packet_id']

    def page(self,args):
        params(args,('question','doc_id'),('needle','start'))
        q=args['question']
        if not isinstance(q,str) or not q.strip() or len(q)>1024:
            raise ValueError("请填写 1 到 1024 字的原问题。")
        q=q.strip()
        d=args['doc_id']
        if not isinstance(d,str) or d not in self.files:
            raise ValueError("请选择默认范围内的笔记。")
        n=self.snap.notes[d]
        f=self.files[d]
        a=args.get('start',f['first'])
        key=args.get('needle','')
        if type(a) is not int or not f['first']<=a<=f['last']:
            raise ValueError("起始行须在本篇正文内。")
        if not isinstance(key,str) or len(key)>1000:
            raise ValueError("检索短语最多 1000 字。")
        key=key.strip().casefold()
        match=None
        if key:
            match=next((i for i in range(a,f['last']+1) if key in n.lines[i-1].casefold()),None)
            if not match:
                raise ValueError("从指定行往后没找到该短语，请试试更短的原词或从头查找。")
            a=max(f['first'],match-10)
        b=min(a+39,f['last'])
        if not any(n.lines[j-1].strip() for j in range(a,b+1)):
            raise ValueError("这部分没有正文，请从下一段开始。")
        h=n.hit(a,b,ref='S1')
        with state(self.ws.run,self.snap) as (_,tl):
            ledger=tl.version()
        pid=self.issue(q,ledger,[h],'collect-page')
        return dict(**f,packet_id=pid,ref='S1',start=a,end=b,text=h['text'],match=match)

    def preview(self,args):
        params(args,('sources',))
        src=args['sources']
        if not isinstance(src,list) or not 1<=len(src)<=16:
            raise ValueError("请选 1 到 16 段原文。")
        q=ledger=None
        hits=[]
        for item in src:
            if not isinstance(item,dict):
                raise ValueError("请检查选段。")
            params(item,('packet_id','ref','start','end'))
            pid=item['packet_id']
            p=self.receipt(pid,'collect-page')
            if q is None:
                q,ledger=p['question'],p['ledger']
            if p['question']!=q or p['ledger']!=ledger:
                raise IntegrityError("各段必须对应同一个原问题和登记版本。")
            h=self.ws.desk.resolve(pid,{k:item[k] for k in ('ref','start','end')})
            if any(all(v[k]==h[k] for k in ('doc_id','start','end')) for v in hits):
                raise ValueError("同一位置只需加入一次。")
            hits.append(dict(h,ref=f'S{len(hits)+1}',path=h['relative_path']))
        self.check(q,ledger,hits)
        pid=self.issue(q,ledger,hits,'collect-preview')
        return dict(packet_id=pid,question=q,hits=hits)

def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser()
    ap.add_argument('--run',type=Path,default=DEFAULT_RUN)
    ap.add_argument('--no-browser',action='store_true')
    ap.add_argument('--idle',type=int,default=1800)
    args=ap.parse_args()
    with Workspace.open(args.run,semantic='off',read_only=False) as ws, LocalServer(Collector(ws),args.idle) as server:
        server.files={path:((HERE/f).read_bytes(),mime) for path,(f,mime) in STATIC.items()}
        url=server.origin+'/#'+server.key
        print('VAKS · 补记位置。仅当前会话可用，请勿分享。按 Control + C 退出。',flush=True)
        if args.no_browser or not webbrowser.open_new_tab(url):
            print(url,flush=True)
        try:
            server.watch()
        except KeyboardInterrupt:
            pass
    print('已退出补记。',flush=True)
if __name__=='__main__':
    main()
