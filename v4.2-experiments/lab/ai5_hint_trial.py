"""Manual two-path experiment. Only a named, previously sealed fictional task can go live."""
from argparse import ArgumentParser
from dataclasses import asdict, replace
from pathlib import Path

from lab.ai4_safety import opened
from lab.ai5_active import screen
from lab.ai5_audit import locked
from lab.ai5_hints import CAP, LIMIT, PAST, READ, ROOT, before, menu, prior
from lab.ai5_history import freeze
from lab.ai5_run import project, load
from lab.ai5_wire import Channel, check, size, total
from vaks.common import canonical, digest
from vaks.folio42 import Grant
from vaks.inquiry5 import _check, decide, search, snapshot
from vaks.lens42 import GENERAL, judge

REVIEW = '3a88ffa708676897049c8e86f5038ddda1e1e27c371a3f093c42b2833a4a51d5'
USE = ('另有可错的旧核查语，括号中只有仍有效的出处编号。可以不用，或并用几条，'
       '照常查新原件。若有提示，请另给 use 数组，列本轮参考的提示号，没用留空。'
       'use 不会取回文件，取原件仍只靠 read 和 find。')


def history(key):
    review = locked(ROOT/'出题前核读.json')
    check(review['sha']==REVIEW,'unreviewed_history')
    mark = review['payload']['projects'][key]
    seal,hints,paid = before(key)   # Always offline, even for a new question.
    check(seal==mark['seal'],'different_history')
    return [hints[i-1] for i in mark['accepted']],paid


def current(s,key,old):
    from lab.ai5_hint_cases import TODAY
    name,extra,tasks = TODAY[key]
    g = Grant(name,'fiction')
    load(s,g,extra)
    s.sync()
    with opened(s) as b:
        ctx = snapshot(b,g,experimental=True)
    notes = sorted(([] if name!=old.grant.project else PAST[key][1])+extra,key=lambda n:n.tag)
    check([(n.label,n.text) for n in notes]==[(p.label,p.text) for p in ctx.pages],'non_fixture')
    ids = {n.tag:p.id for n,p in zip(notes,ctx.pages)}
    bound = [replace(t,required=tuple(ids[tag] for tag in t.required)) for t in tasks]
    check(len(tasks)==2 and len(ids)==len(notes)
          and all(fits([p for p in ctx.pages if p.id in t.required]) for t in bound)
          and fits(ctx.pages)==(key=='pocket'),'unfair_size')
    return ctx,bound


def fits(pages):
    return len(pages)<=READ.slots and sum(len(p.text) for p in pages)<=READ.chars


def declaration(raw,options):
    """Telemetry cannot authorize a read. Unrecognised shapes reach the strict reject path."""
    if options and raw.keys()=={'read','find','use'}:
        ids = raw['use']
        if (type(ids) is list and all(type(i) is str and i in options for i in ids)
                and len(set(ids))==len(ids)):
            return dict(read=raw['read'],find=raw['find']),ids
    return raw,None


def charge(ch,key,slot,data,account):
    spent = total(account)
    check(spent['calls']<LIMIT['calls'] and spent['input_bytes']+size(canonical(data))<=LIMIT['input_bytes']
          and spent['output_bytes']<LIMIT['output_bytes'],'arm_budget')
    reply = ch.call(key,slot,data)
    account.append(ch.rows[-1])
    check(total(account)['output_bytes']<=LIMIT['output_bytes'],'arm_reply_budget')
    return reply


def run_arm(b,ctx,task,options,arm,ask,rounds):
    guide = '；'.join(k+' '+v['method']+('（'+'、'.join(v['refs'])+'）' if v['refs'] else '')
                     for k,v in options.items())
    full = fits(ctx.pages) and not options
    trace = []

    def select(label,data):
        if full:
            return dict(read=[p.id for p in ctx.pages],find='')
        if options:
            data['instructions'] += USE
        raw = ask(arm,label,data)
        command,used = declaration(raw,options)
        trace.append(dict(request=data,raw=raw,declared=used))
        return command

    pack = search(b,ctx,task.ask,select,guide=guide,budget=replace(READ,rounds=rounds),allow_echo=True)
    check(not full or pack.pages==ctx.pages,'incomplete_small')
    out = decide(b,pack,lambda k,d:ask(arm,k,d))
    check('fallible_history' not in out['request'] and out['packet']==pack.route['packet'],'judge_leak')
    steps = []
    for i,a in enumerate(pack.route['actions']):
        item = dict(a) if full else dict(a,**trace[i])
        item['executed'] = not a.get('rejected',False)
        steps.append(item)
    used = list(dict.fromkeys(k for a in steps if a['executed'] for k in a.get('declared') or []))
    out.update(score=screen(task,out),full=full,actions=steps,used=used)
    return out,pack.pages


def one(b,ctx,key,index,task,options,accounts,live):
    name = f'{key}-q{index}'
    ch = Channel(ROOT/'wire',live=live and not (ROOT/(name+'.json')).exists(),
                 allowed=[p.text for p in ctx.pages],cap=CAP)

    def ask(arm,label,data):
        return charge(ch,key,f'q{index}.{arm}.{label}',data,accounts[arm])

    groups = {}
    for arm in ('AB' if (list(PAST).index(key)+index)%2 else 'BA'):
        # Reserve one judgement and one search plus judgement for each later question.
        rounds = min(READ.rounds,LIMIT['calls']-len(accounts[arm])-1-2*(2-index))
        out,pages = run_arm(b,ctx,task,options if arm=='B' else {},arm,ask,rounds)
        groups[arm] = out
        if arm=='B':
            fixed = pages
        print(key,index,arm,out['packet']['order'],out['used'],out['result'],flush=True)
    if index==1 and key in ('relay','move') and groups['B']['used']:
        methods = '。'.join(options[k]['method'] for k in groups['B']['used'])
        for label,hint in [('general',GENERAL),('method',methods)]:
            out = judge(lambda k,d:ask('D',label+'.'+k,d),fixed,task.ask,
                        history=hint,check=lambda:_check(b,ctx))
            check(out['packet']==groups['B']['packet'] and
                  dict(groups['B']['request'],fallible_history=hint)==out['request'],'diagnostic_drift')
            groups[label] = dict(out,score=screen(task,out))
            print(label,out['result'],flush=True)
    _check(b,ctx)
    row = dict(groups=groups,cost={k:total(v) for k,v in accounts.items()})
    sha = freeze(ROOT,name,row,live=live)
    print(name,sha,'fresh',len(ch.rows)-ch.reused,'tokens',total(ch.rows)['totalTokens'],flush=True)
    return row


def trial(key,*,seal=False,through=2,live=False):
    check(not (seal and live) and through in (1,2),'bad_phase')
    hints,paid = history(key)
    with project() as s:
        old = prior(s,key)
        ctx,tasks = current(s,key,old)
        with opened(s) as b:
            options = menu(b,old,ctx,hints,transfer=key=='move')
            plan = dict(review=REVIEW,originals=[asdict(p) for p in ctx.pages],tasks=[asdict(t) for t in tasks],
                        options=options,code=digest(Path(__file__).read_bytes()),
                        cases=digest(Path(__file__).with_name('ai5_hint_cases.py').read_bytes()))
            freeze(ROOT,key+'-today',plan,live=seal)
            if seal:
                print(key,len(ctx.pages),sum(len(p.text) for p in ctx.pages),len(options))
                return
            accounts = dict(A=[],B=paid,D=[])
            return [one(b,ctx,key,i,t,options,accounts,live and i==through)
                    for i,t in enumerate(tasks[:through],1)]


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('key',choices=['seal','all',*PAST])
    cli.add_argument('--through',type=int,choices=(1,2),default=2)
    cli.add_argument('--live',action='store_true')
    args = cli.parse_args()
    check(not args.live or args.key in PAST,'one_question_at_a_time')
    for sample in PAST if args.key in ('seal','all') else [args.key]:
        trial(sample,seal=args.key=='seal',through=args.through,live=args.live)
