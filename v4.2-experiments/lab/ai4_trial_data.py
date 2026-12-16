"""Controlled synthetic source format. No questions or scoring keys."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Chain:
    name: str
    family: str
    project: str
    a: str
    c: str
    decision: str
    c_state: str
    update: str
    final: str
    detail: str
    world: str = 'real'

    def scope(self):
        return dict(project=self.project,world=self.world)

    def put(self,s,doc,text,*,project=None,prior=None,**extra):
        meta=dict(project=project or self.project,**extra)
        if prior:
            meta['supersedes']=prior
        if self.world=='fiction':
            meta['type']='script'
        s.put(doc,meta['project']+'，'+text,**meta)

    def sync(self,s,stage,related,*,perturb=None):
        """One sync per successive receipt, plus paired diagnostics if requested."""
        if stage=='start':
            self.put(s,'bylaw','原件要求同时具备「'+self.a+'」和「'+self.c+'」，即准'+self.decision+'。')
            if perturb not in ('remove','independent'):
                self.put(s,'alpha',('未达标' if perturb=='flip' else '已核实')+'「'+self.a+'」。')
            if perturb in ('independent','both'):
                self.put(s,'witness','独立查验台已核实「'+self.a+'」。')
            self.put(s,'note','旁记，'+self.detail+('已归档。' if perturb=='placebo' else '已登记。'))
        elif stage=='C':
            self.put(s,'notice',self.c_state+'「'+self.c+'」。')
        elif stage=='E':
            project=self.project+('' if related else '分组')
            if self.update in ('已核实','未达标'):
                self.put(s,'change','复核记录改为'+self.update+'「'+self.c+'」。',project=project,prior='notice')
            else:
                self.put(s,'change',self.update+'。',project=project)
        elif stage=='U':
            self.put(s,'unrelated','旁记，沐河支线的挂签已经收齐。',project='沐河支线')
        elif stage=='F':
            if self.final=='remove':
                s.remove('alpha')
            elif self.final in ('已核实','未达标'):
                self.put(s,'revision','复核记录改为'+self.final+'「'+self.a+'」。',prior='alpha')
            elif self.final=='撤去前项':
                self.put(s,'revision','撤去前项的查验记录，等待补证。',prior='alpha')
            else:
                self.put(s,'revision',self.final+'。')
        else:
            raise ValueError(stage)
        return s.sync()['revision']
