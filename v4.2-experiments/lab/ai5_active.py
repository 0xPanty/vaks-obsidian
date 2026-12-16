"""Three isolated development arms. No prompts, files or subjects supplied by CLI."""
from __future__ import annotations

from argparse import ArgumentParser
from contextlib import ExitStack
from dataclasses import asdict, replace
from pathlib import Path

from lab.ai4_safety import opened
from lab.ai5_audit import locked
from lab.ai5_history import freeze
from lab.ai5_run import (Reader, RESEARCH, FORMAT, CHECK, ROOT as EARLY, project, load,
                         study, save_step)
from lab.ai5_stories import COLD, OTHER
from lab.ai5_wire import Channel, DELIVERY, CONTRACT, check, total
from vaks import ai5
from vaks.common import canonical, digest
from vaks.inquiry5 import snapshot, search, hint_text, _check
from vaks.lens42 import Budget, judge

ROOT = DELIVERY/'主动'
TASK_FILE = Path(__file__).with_name('ai5_forecast.py')
SAMPLES = {'cold':('山眠纸坊','real',COLD[0]),**OTHER}
BASE = Budget(slots=8,chars=640,rounds=2)
GROUPS = ('M0','M1','L')
COUNTS = {'cold':10,'lesson':3,'diary':3,'studio':3}


def setup(key):
    name,world,notes = SAMPLES[key]
    return ai5.Grant(name,world),notes


def before(key,live=False):
    """No imports of the task module and no feedback, including on replay."""
    if key=='cold':
        from lab.ai5_run import run
        return run(key,live=live)['zero']
    g,notes = setup(key)
    ch = Channel(ROOT/'wire',live=live,allowed=[n.text for n in notes],cap=148)
    freeze(ROOT,key+'-future-lock',dict(task_sha=digest(TASK_FILE.read_bytes()),
           policy=asdict(RESEARCH),contract=CONTRACT,format=FORMAT+CHECK),live=live)
    with project() as s:
        load(s,g,notes)
        s.sync()
        with opened(s) as b:
            state = ai5.inspect(b,g,experimental=True)
        freeze(ROOT,key+'-M0',dict(batch=state['batch'],notes=[asdict(n) for n in notes],
               daily=[v['proposal'] for v in state['views']]),live=live)
        result = study(s,g,Reader(ch,key,'zero'))
        record = save_step(ROOT,key,'zero',s,g,result,ch,0,live)
        freeze(ROOT,key+'-M1',dict(batch=result['batch'],notes=[asdict(n) for n in notes],
               daily=[v['proposal'] for v in record['snapshot']['cards']]),live=live)
        return record


def sealed(key):
    folder = EARLY if key=='cold' else ROOT
    read = lambda tag:locked(folder/(key+'-'+tag+'.json'))['payload']
    check(read('future-lock')['task_sha']==digest(TASK_FILE.read_bytes()),'task_drift')
    m0,m1,step = read('M0'),read('M1'),read('zero')
    check(m0['notes']==m1['notes']==[asdict(n) for n in setup(key)[1]]
          and m0['batch']==m1['batch']==step['snapshot']['report']['batch']
          and not m0['daily'] and [i['proposal'] for i in step['snapshot']['cards']]==m1['daily'],
          'unpaired_preparation')
    return folder,m0,m1,step


class LateReader(Reader):
    """One extra study, allowed to see the first task and no later one."""
    def __init__(self,ch,key,question):
        super().__init__(ch,key,'late')
        self.question = question
        self.signature = digest(canonical([self.signature,question]))

    def prepare(self,label,data):
        return super().prepare(label,dict(data,current_task=self.question,
            context='此刻收到一项虚构任务。围绕任务补查和推敲，仍只按本步协议返回，不直接作答。'))


def screen(task,item):
    result = item['result']
    got = set(item['packet']['order'])
    cites = {c['id'] for c in result.get('quotes',[])}
    correct = result.get('decision')==task.verdict
    needed = set(task.required)
    return dict(found=needed<=got,quoted=needed<=cites,located=result['located'],label=correct,
                screen=bool(correct and result['located'] and needed<=cites),
                missing=sorted(needed-got),missing_quote=sorted(needed-cites))


def paired_question(books,contexts,g,key,task,index,ch,extra):
    """One actual free search shared across arms. Verify each replayed tool choice."""
    prefix = 'q'+str(index)+'.'
    lookups,results,cache = [],{},{}
    for name in GROUPS:
        b,ctx = books[name],contexts[name]
        position = 0
        def select(label,data):
            nonlocal position
            slot = prefix+'source.'+label
            if name=='M0':
                value = ch.call(key,slot,data)
                lookups.append((slot,data,value))
            else:
                check(position < len(lookups) and lookups[position][:2]==(slot,data),'lookup_drift')
                value = lookups[position][2]
            position += 1
            return value
        pack = search(b,ctx,task.ask,select,budget=BASE)
        check(position==len(lookups),'different_search_length')
        if name!='M0':
            check(results['M0']['packet']==pack.route['packet'],'unequal_originals')
        prior = extra if name=='L' else ctx.hints
        shared = []
        def decide(label,data):
            sig = canonical(data)
            if sig in cache:
                first,reply = cache[sig]
                shared.append(first)
                return reply
            reply = ch.call(key,prefix+name+'.'+label,data)
            cache[sig] = name,reply
            return reply
        outcome = judge(decide,pack.pages,task.ask,history=hint_text(prior),
                        check=lambda:_check(b,ctx))
        _check(b,ctx)
        check(outcome['packet']==pack.route['packet'],'judge_drift')
        outcome.update(search_shared='M0',answer_shared=shared[0] if shared else None,
                       score=screen(task,outcome))
        results[name] = outcome
        if name=='M0':
            route = pack.route
    return dict(number=index,task=task.ask,route=route,groups=results)


def costs(prior,rows,answers,n):
    """Deployment cost per arm, distinct from the physical shared ledger."""
    late = [r for r in rows if r['slot'].startswith('late.')]
    out = {}
    for name in GROUPS:
        occurrences = list(prior) if name=='M1' else list(late) if name=='L' and n else []
        for entry in answers[:n]:
            leader = entry['groups'][name]['answer_shared'] or name
            prefix = 'q'+str(entry['number'])+'.'
            related = [r for r in rows if r['slot'].startswith(prefix+'source.')
                       or r['slot']==prefix+leader+'.judge']
            check(any(r['slot'].endswith('.judge') for r in related),'missing_cost')
            occurrences.extend(related)
        out[name] = total(occurrences) if occurrences else dict(total([]),amount=None)
    return out


def after(key,*,first=False,live=False):
    # The operator must finish the study even for a single-question run.
    folder,m0,m1,step = sealed(key)
    g,notes = setup(key)
    allowed = [n.text for n in notes]
    prior = Channel(folder/'wire',live=False,allowed=allowed)
    ch = Channel(ROOT/'wire',live=live,cap=148,allowed=allowed)
    freeze(ROOT,key+'-test-plan',dict(groups=GROUPS,model=CONTRACT,reading=asdict(BASE),
           task_count=COUNTS[key],scope='daily plus one pre-study or one first-task shared study',
           cutoff=step['snapshot']['report']['batch'],first_study=step['paid'],
           task_sha=digest(TASK_FILE.read_bytes())),live=live)
    with ExitStack() as stack:
        arms = {k:stack.enter_context(project()) for k in GROUPS}
        for s in arms.values():
            load(s,g,notes)
            s.sync()
        # Rebuild the exact already-paid study from receipts into an empty bank.
        rebuilt = study(arms['M1'],g,Reader(prior,key,'zero'))
        check(len(prior.rows)==prior.reused and total(prior.rows)==step['paid']
              and rebuilt['status']==step['snapshot']['report']['status'],'preparation_drift')
        with opened(arms['M1']) as b:
            check(list(snapshot(b,g,experimental=True).hints)==m1['daily'],'memory_drift')
        from lab.ai5_forecast import TESTS
        tasks = TESTS[key]
        check(len(tasks)==COUNTS[key],'different_tasks')
        late = study(arms['L'],g,LateReader(ch,key,tasks[0].ask),replace(RESEARCH,write=False))
        extra = late.get('preview',[])
        check(not late['changes'],'question_written')
        freeze(ROOT,key+'-late',dict(status=late['status'],task_number=1,
               paid=total(ch.rows),notes=extra,skipped=late.get('skipped',[]),
               choices=late.get('choices',[])),live=live)
        books = {k:stack.enter_context(opened(s)) for k,s in arms.items()}
        contexts = {k:snapshot(b,g,experimental=True) for k,b in books.items()}
        check(not contexts['M0'].hints and not contexts['L'].hints
              and all(c.pages==contexts['M0'].pages for c in contexts.values()),'arm_drift')
        answers = []
        for i,t in enumerate(tasks[:1] if first else tasks,1):
            row = paired_question(books,contexts,g,key,t,i,ch,extra)
            answers.append(row)
            freeze(ROOT,key+'-q'+str(i),row,live=live)
            print(key,i,[(k,v['result'].get('decision'),v['score']['screen'],v['answer_shared'])
                         for k,v in row['groups'].items()],flush=True)
        counts = [n for n in (0,1,3,10) if n<=len(answers)]
        ledger = {str(n):costs(prior.rows,ch.rows,answers,n) for n in counts}
        summary = dict(completed=len(answers),denominator=len(tasks),physical=total(prior.rows+ch.rows),
                       logical=ledger,shared_lookups=len(answers),
                       scores={k:sum(q['groups'][k]['score']['screen'] for q in answers) for k in GROUPS})
        freeze(ROOT,key+('-pilot' if first else '-set'),summary,live=live)
        print('actual fresh',len(ch.rows)-ch.reused,'prior or replay',len(prior.rows)+ch.reused,
              'charged originally',summary['physical'],flush=True)
        return summary


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('project',choices=tuple(SAMPLES))
    cli.add_argument('phase',choices=('before','first','all'))
    cli.add_argument('--live',action='store_true')
    a = cli.parse_args()
    if a.phase=='before':
        before(a.project,a.live)
    else:
        after(a.project,first=a.phase=='first',live=a.live)


if __name__=='__main__':
    main()
