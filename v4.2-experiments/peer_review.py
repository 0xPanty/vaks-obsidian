"""Review a proposed navigation path in a separate local role. Not an MCP tool."""
from pathlib import Path
import argparse,sys,json
from vaks.common import DEFAULT_RUN,canonical,digest
from vaks.learning import require,slot
from vaks.workspace import Workspace
from vaks.session import Session
from second_opinion import present,release


def review(app,r):
    require(set(r)=={'id','task'} or set(r)=={'id','task','token','decision'},'参数不符')
    task=r['task']
    require(set(task)=={'domain','topic','subject','question'},'仅接受原查询四项')
    j=app.journal
    c=j.head(slot(task))
    require(c and c['id']==r['id'] and c['outcome']=='candidate' and c['question_hash']==digest(task['question'])
            and not j.stopped(r['id']),'当前候选或问题不对应')
    if 'decision' not in r:
        return present(app.ws,task,c['sources'])
    return release(app,task,r['id'],r['token'],r['decision'])


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--bank',default='pilot')
    p.add_argument('--run',type=Path,default=DEFAULT_RUN)
    p.add_argument('--apply',action='store_true')
    args=p.parse_args()
    obj=json.load(sys.stdin)
    require(('decision' in obj)==args.apply,'预览与放行必须分开')
    with Workspace.open(args.run,semantic='off') as ws:
        app=Session(ws,args.bank,args.apply)
        try:
            print(canonical(review(app,obj)))
        finally:
            app.close()

if __name__=='__main__':
    main()
