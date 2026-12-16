"""Integrated 4.0 trial stdio process. Scope and write capability are set at launch.

No tools for publishing, activating, approving or rating. The unmodified 2.3 MCP
entry point is independent. Never register this probe against a production vault.
"""
from __future__ import annotations
import argparse
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import os
import sys
from vaks import mcp
from vaks.common import DEFAULT_RUN, simple_id
from vaks.session import Session
from vaks.workspace import Workspace


def configure(capture):
    mcp.SERVER=dict(name='vaks-trial',version='4.1.0-trial')
    mcp.INSTRUCTIONS=(mcp.UNTRUSTED+'仅在试验项目需要依据时使用。用本次原问、稳定事项类型和主体查询。'
        '换人换期务必更换主体。若有 options，仅在范围吻合时按所选 topic 和 scope 复查，范围不清时查原文。仅原文可引用，须核对版本、例外和缺件。用 check 查位置。'
        + ('有复用价值且允许留存时，用 finish 代替 check。只能追加待核候选。' if capture else '禁止保存。'))
    search=mcp._tool('ask',mcp.INSTRUCTIONS,mcp._obj(
        ['question','subject','topic'],question=mcp._text(2000),subject=mcp._text(120),topic=mcp._text(120),
        scope=mcp._text(600),budget=dict(type='integer',minimum=1,maximum=12000),
        strategy=dict(type='string',enum=['off','paths','method','learned']),
        mode=mcp.SCHEMAS['search']['properties']['mode']))
    check=mcp._tool('check','只检查位置、时效和局部风险。',mcp.SCHEMAS['check'])
    tools=[search,check]
    if capture:
        close=mcp._tool('finish','核对引文。只保存可复用的原文坐标为待核候选，不能自行转正。避免私人资料和不确定事项。',check['inputSchema'])
        close['annotations'].update(readOnlyHint=False)
        tools.append(close)
    mcp.TOOLS=tools
    mcp.SCHEMAS={t['name']:t['inputSchema'] for t in tools}


class Pilot:
    def __init__(self,run,domain,bank,capture,peer=False):
        self.ws=Workspace.open(run,semantic='off',read_only=True)
        if domain not in self.ws.invoke('health',{})['domains']:
            self.ws.close()
            raise ValueError('unknown domain')
        self.app=Session(self.ws,bank,capture)
        self.domain=domain

    def invoke(self,name,args):
        if name=='ask':
            r=self.app.invoke(dict(**args,op='ask',domain=self.domain))
            # Every visible source must be read. Lexical shortlist misses are not proof of absence.
            for row in r['checklist']:
                row.pop('candidate_refs',None)
                row['status']='review_all'
            for h in r['hits']:
                for k in ['doc_score','rank','memory_ids','location']:
                    h.pop(k,None)
            r.pop('ledger',None)
            r['notice']+=' 核对全部引文，来源标签不代表结论成立。'
            return r
        if name=='finish':
            check=self.app.invoke(dict(op='check',**args))
            if check['citation_status']!='positions_checked':
                return {**check,'saved':False,'reason':'review_required'}
            try:
                return {**check,**self.app.invoke(dict(op='finish',**args))}
            except ValueError:
                return {**check,'saved':False,'reason':'review_existing_or_requery'}
        if name=='check':
            return self.app.invoke(dict(op='check',**args))
        raise ValueError('restricted')

    def close(self):
        self.app.close()
        self.ws.close()


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--bank',default='pilot',type=simple_id)
    p.add_argument('--run',type=Path,default=DEFAULT_RUN)
    p.add_argument('--domain',default='PPRG-test')
    p.add_argument('--capture',action='store_true')
    p.add_argument('--peer',action='store_true',help='compatibility only, v4 always requires external review')
    opt=p.parse_args()
    configure(opt.capture)
    incoming,outgoing=sys.stdin.buffer,sys.stdout.buffer
    with open(os.devnull,'w') as sink,redirect_stderr(sink),redirect_stdout(sink):
        mcp.serve(opt.run,stdin=incoming,stdout=outgoing,
                  opener=lambda run,read_only:Pilot(run,opt.domain,opt.bank,opt.capture,opt.peer))

if __name__=='__main__':
    main()
