"""Separate local pilot; one UTF-8 JSON object per line. Never writes the vault."""
from __future__ import annotations
from pathlib import Path
import argparse
import sys
import json
import sqlite3
from .common import DEFAULT_RUN, canonical, IntegrityError, digest
from .learning import Journal, require, clean, slot, FIELDS, timeline, sources
from .workspace import Workspace, state, params
from .transfer import reroute
from .reviewed import ReviewMap
from .cellproof import markup_risks
from .planning import Request


class Loop:
    def __init__(self,ws,bank='pilot',write=False):
        self.ws=ws
        self.journal=Journal(ws,bank,write)
        self.packets={}

    def close(self):
        self.journal.close()

    def guard(self,a,base):
        if base['mode']=='history':
            return 'history'
        if base.get('reviewed') or base.get('scope_warning') or base['diagnostics'].get('changed_files'):
            return 'review_first'
        with state(self.ws.run,self.ws.snapshot) as (_,history):
            view=ReviewMap(history,Request(question=a['question'],domain=a['domain'],mode=a.get('mode','auto')))
            if (view.ambiguous or view.ambiguous_name or view.blocked or view.date_scope
                    or view.unlocated or (base['mode']=='quote' and base['ledger'][0])):
                return 'review_first'
        return ''

    def select(self,a,base,budget,guard):
        hits,memory=reroute(self.journal,a,base,budget,guard)
        return hits,memory,{},None

    def ask(self,a):
        params(a,FIELDS,('mode','budget','strategy','method','scope','filter_drafts'))
        if 'scope' in a:
            clean(a['scope'],600)
        slot(a)
        clean(a['question'],2000)
        method=a.get('method','fast')
        budget=a.get('budget',1800)
        require(type(budget) is int and 1<=budget<=12000,'阅读上限需在 1 到 12000')
        require(a.get('strategy','learned') in ('off','paths','method','learned'),'无效策略')
        require(method in ('fast','standard'),'无效检索方式')
        filtered=a.get('filter_drafts',False)
        require(type(filtered) is bool and (not filtered or a.get('strategy')=='off'),
                '过滤草稿的对照请使用 strategy=off')
        w=self.ws
        base=w.invoke('search',dict(question=a['question'],domain=a['domain'],method=method,
                      mode=a.get('mode','auto'),cross_sources=True,use_memory=False))
        guard=self.guard(a,base)
        ledger=self.journal.ledger(a)
        require(base['ledger']==ledger['timeline'],'查询期间记录已变化')
        # Keep the full baseline for warnings and citation bookkeeping.
        pool=base['hits']
        if filtered:
            pool=[h for h in pool if h.get('validity')!='draft']
        hits,memory,extra,final_check=self.select(a,pool,budget,guard)
        if filtered:
            extra['drafts_removed']=len(base['hits'])-len(pool)
        out=[]
        numbers={}
        for i,h in enumerate(hits,1):
            if h.get('ref'):
                numbers[h['ref']]=f'S{i}'
        for i,h in enumerate(hits,1):
            row={**h,'ref':f'S{i}'}
            if 'linked_from' in row:
                row['linked_from']=numbers.get(row['linked_from'])
            row.setdefault('origin','base')
            note=w.snapshot.notes[h['doc_id']]
            risks=markup_risks(note,h['start'],h['end'])
            if risks or h.get('role_hint')=='draft' or h.get('validity')!='no_explicit_exclusion':
                row['review_required']=risks or [h.get('role_hint'),h.get('validity')]
            out.append(row)
        used=sum(len(h['text']) for h in out)
        assert used<=budget
        warnings=list(base['warnings'])
        if any(h.get('review_status') for h in base['hits'] if h not in hits):
            warnings.append('阅读额度未覆盖所有登记依据，不能据此判定当前状态。')
        if any(h.get('review_required') for h in out):
            warnings.append('部分原段含隐藏、删除、草稿或时效风险，不能按现行事实使用。')
        if memory.get('omitted'):
            warnings.append('有未展示的历史核对位置，不能断定条件已齐。')
        if any(h.get('origin')=='method' for h in out):
            warnings.append('由历史方法找到的新线索，需核对适用主体与上下文。')
        if memory.get('state')=='suspended':
            warnings.append('旧经验已停用或待核。本次只查原始资料。')
        if any(numbers.get(h['ref'])!=h['ref'] for h in base['hits']) and base['warnings']:
            import re
            warnings=[re.sub(r'\bS[0-9]+\b',lambda m:numbers.get(m[0],'未展示原段'),msg)
                      for msg in warnings]
        packet=w.desk.issue(a['question'],{**base,'hits':out,'warnings':warnings},method=method)
        w._current()
        require(self.journal.ledger(a)==ledger,'查询期间版本已变化，请重查')
        if memory['state']=='applied':
            active={c['id'] for c,st in self.journal.rows(a['domain'],a['topic']) if st=='active'}
            require(memory['id'] in active,'查询期间经验已停用')
        if final_check:
            final_check()
        self.packets[packet['packet_id']]=(a,ledger)
        if len(self.packets)>96:
            self.packets.pop(next(iter(self.packets)))
        return dict(hits=out,memory=memory,budget=budget,used=used,snapshot=w.snapshot.fingerprint,
                    ledger=ledger,mode=base['mode'],**packet,warnings=warnings,notice=base['notice'],
                    semantic_support_checked=False,engine='3.0-pilot',base_revision=base['revision'],**extra)

    def finish(self,a):
        """An agent may attach its checked sources, never grant itself success."""
        params(a,('packet_id','claims'),('summary','checks'))
        check=self.ws.invoke('check',{k:a[k] for k in ('packet_id','claims')})
        require(check.get('citation_status')=='positions_checked','引用未核对通过，仅可人工复核')
        task,ledger=self.packets[a['packet_id']]
        refs=[]
        for claim in a['claims']:
            require(claim['status']=='supported','缺件、冲突、部分支持都不生成可复用记录')
            for pointer in claim['sources']:
                p=self.ws.desk.resolve(a['packet_id'],{k:v for k,v in pointer.items() if k!='quote'})
                refs.append({k:p[k] for k in ('relative_path','start','end','source_sha256','excerpt_sha256')})
        return self.journal.learn(dict(**{k:task[k] for k in FIELDS},sources=refs,
                    ledger=ledger,snapshot=self.ws.snapshot.fingerprint,summary=a.get('summary',''),
                    checks=a.get('checks',[]),outcome='candidate'))

    def invoke(self,req):
        require(isinstance(req,dict),'需要 JSON 对象')
        a=req.copy()
        op=a.pop('op','')
        self.ws._current()
        if op=='ask':
            r=self.ask(a)
        elif op=='check':
            r=self.ws.invoke('check',a)
        elif op=='list':
            r=self.journal.report(a)
        elif op in ('learn','finish','revoke','rate'):
            require(self.journal.write,'只读试用，请使用单独写入会话')
            if op=='learn':
                r=self.journal.learn(a)
            elif op=='finish':
                r=self.finish(a)
            else:
                r=self.journal.rate(a,op=='revoke')
        else:
            raise IntegrityError('无此操作')
        return {'ok':True,**r}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',type=Path,default=DEFAULT_RUN)
    p.add_argument('--write',action='store_true')
    p.add_argument('--bank',default='pilot')
    p.add_argument('--semantic',choices=('off','auto','required'),default='off')
    args=p.parse_args()
    with Workspace.open(args.run,semantic=args.semantic,read_only=True) as w:
        app=Loop(w,args.bank,args.write)
        try:
            for line in sys.stdin:
                try:
                    require(len(line.encode())<=1048576,'请求过长')
                    result=app.invoke(json.loads(line))
                except (KeyError,ValueError,TypeError,AttributeError,sqlite3.Error,OSError,RecursionError) as e:
                    result=dict(ok=False,error=str(e))
                print(canonical(result),flush=True)
        finally:
            app.close()

if __name__=='__main__':
    main()
