"""Two foreground phases. With no flags, verify only the already sealed run."""
from argparse import ArgumentParser
from contextlib import contextmanager
from subprocess import run
from time import perf_counter_ns
from types import SimpleNamespace

from lab.ai5_audit import locked
from lab.ai5_history import freeze
from lab.ai5_meter import decode, tally
from lab.ai5_wire import Channel, CONTRACT, DELIVERY, check, size, total
from lab.ai7_source import edition, shortlist
from lab.ai7_wiki import BOOKS, LIMIT, compose, markdown, merge, read
from lab.ai8_cases import BASE, EXTRA, LOOM, QUESTIONS, SEEDS, STEPS
from vaks.common import canonical, digest, write_json

ROOT = DELIVERY/'增量'
REVIEW = DELIVERY.parent/'docs/AI8页判.md'
CAP = 56


def plan():
    paths = ['lab/ai8_cases.py','lab/ai8_refresh.py','docs/AI8约定.md',
             'lab/ai7_cases.py','lab/ai7_wiki.py','lab/ai7_source.py','lab/ai7_audit.py',
             'lab/ai6_select.py','lab/ai5_wire.py','lab/ai5_meter.py','vaks/folio42.py']
    return dict(base=BASE,contract=CONTRACT,cap=CAP,limits=dict(LIMIT,calls=13),
                seeds=SEEDS,steps=STEPS,questions=QUESTIONS,extra=EXTRA,loom=LOOM,
                files={p:digest((DELIVERY.parent/p).read_bytes()) for p in paths})


def family(key):
    return 'loom' if key.startswith('loom') else key[0]


@contextmanager
def source(key):
    # Register only this public fictional edition with the unmodified AI7 reader.
    name, before = SEEDS[family(key)]
    parent, delta, replaces, withdrawn = STEPS.get(key,(None,{}, {}, []))
    if parent in STEPS:
        before = before | STEPS[parent][1]  # p2 added one exception before p3
    check(key not in BOOKS,'fixture_collision')
    BOOKS[key] = (name,before,delta,replaces,withdrawn)
    try:
        with edition(key,int(bool(parent))) as (_,pool):
            yield pool
    finally:
        del BOOKS[key]


def prompt(key,pool,old,arm):
    data = compose(key,pool,old)
    if old and arm=='B':
        data['instructions'] += EXTRA
    return data


def charged(rows,arm):
    return [r for r in rows if r['slot'][0] in ('W',arm)]


def budget(rows,key,slot,text=None):
    local = [r for r in rows if family(r['project'])==family(key)]
    for arm in ('AB' if slot=='W' else slot[0]):
        bill = total(charged(local,arm))
        for k,cap in dict(LIMIT,calls=3 if key=='loom3' else 13).items():
            reserve = 0 if text is None else (size(text) if k=='input_bytes' else 1)
            check(bill[k] is not None and bill[k]+reserve<=cap,'budget_'+k)


class Trial(Channel):
    def call(self,key,slot,data):
        budget(self.rows,key,slot,canonical(data))
        reply = super().call(key,slot,data)
        budget(self.rows,key,slot)
        return reply


def snapshot(key,pool,wiki,live):
    freeze(ROOT,key,dict(pool=pool,wiki=wiki),live=live)
    path = ROOT/(key+'.md')
    if live:
        with path.open('x',encoding='utf-8') as f:
            f.write(markdown(wiki))
    check(path.read_text()==markdown(wiki),'page_changed')
    print(key,len(wiki['pages']),flush=True)
    return wiki


def maintain(ch,live):
    books = {}
    for key in SEEDS:
        if key=='loom':
            anchor = locked(DELIVERY/'织样初版.json')
            check(anchor['sha']==LOOM,'wrong_loom')
            books[key] = anchor['payload']['wiki']
            continue
        with source(key) as pool:
            wiki = merge(None,ch.call(key,'W',prompt(key,pool,None,'W')))
            books[key] = snapshot(key,pool,wiki,live)
    for n,(key,(parent,*_)) in enumerate(STEPS.items()):
        with source(key) as pool:
            for arm in ('BA' if n%2 else 'AB'):
                old = books[parent if parent in SEEDS else parent+arm]
                wiki = merge(old,ch.call(key,arm+'edit',prompt(key,pool,old,arm)))
                books[key+arm] = snapshot(key+arm,pool,wiki,live)
    return books


def answer(ch,books,live):
    for n,key in enumerate(STEPS):
        with source(key) as pool:
            q = QUESTIONS[key][0]
            first = shortlist(pool,q)
            pair = {}
            for arm in ('AB' if n%2 else 'BA'):
                wiki = books[key+arm]
                freeze(ROOT,key+arm,dict(pool=pool,wiki=wiki),live=False)
                # AI7 also checks a local meter inside read. Scope it to this
                # pair. Trial.call enforces both full cumulative group caps.
                def submit(*args):
                    out = ch.call(*args)
                    local.rows.append(ch.rows[-1])
                    return out
                local = SimpleNamespace(rows=[r for r in ch.rows if r['project']==key],call=submit)
                pair[arm] = read(local,key,arm+'ask',q,pool,first,wiki)
            freeze(ROOT,key+'-qa',pair,live=live)
            print(key,[len(p['seen']) for p in pair.values()],flush=True)


def account(rows):
    return dict(physical=tally(rows),**{arm:dict(full=total(charged(rows,arm)),**{
        stage:total([r for r in charged(rows,arm) if r['stage']==stage])
        for stage in ('learn','judge')}) for arm in 'AB'})


def ledger(ch,done,pages_only=False):
    rows = [decode(p) for p in sorted((ROOT/'wire').glob('*.json'))]
    skip = set()
    if pages_only:
        skip = {'ask.json',*(k+'-qa.json' for k in STEPS)}
        skip.update(r['project']+'--'+r['slot']+'.json' for r in rows if r['stage']=='judge')
        rows = [r for r in rows if r['stage']=='learn']
    if done:
        check(sorted(map(canonical,rows))==sorted(map(canonical,ch.rows)),'wire_difference')
    for k in ('thread_sha','turn_sha'):
        ids = [r[k] for r in rows if r.get(k)]
        check(len(ids)==len(set(ids)),'thread_reuse')
    return dict(complete=done,physical=tally(rows),
                main=account([r for r in rows if family(r['project'])!='loom']),
                projects={k:account([r for r in rows if family(r['project'])==k]) for k in SEEDS},
                files={str(p.relative_to(ROOT)):digest(p.read_bytes())
                       for p in sorted(ROOT.rglob('*')) if p.is_file() and p.name not in skip})


def trial(seal=False,learn=False,ask=False):
    if seal:
        check(not ROOT.exists() and locked(DELIVERY/'织样初版.json')['sha']==LOOM,'occupied_or_seed')
    print('plan',freeze(ROOT,'约定',plan(),live=seal),flush=True)
    if seal:
        return
    if learn or ask:
        check(not any((DELIVERY/(n+'.json')).exists() for n in ('中断账','总账','页判')),'closed')
        if learn:
            check({p.name for p in ROOT.iterdir()}=={'约定.json'},'already_started')
        auth = run(['codex','login','status'],cwd='/',capture_output=True,timeout=8)
        check(auth.returncode==0 and (auth.stdout+auth.stderr).strip()==b'Logged in using ChatGPT',
              'subscription_required')
    allowed = {t for _,docs,*_ in [*SEEDS.values(),*STEPS.values()] for _,t in docs.values()}
    ch = Trial(ROOT/'wire',live=learn,cap=CAP,allowed=allowed)
    try:
        start = perf_counter_ns()
        books = maintain(ch,learn)
        if learn:
            write_json(ROOT/'learn.json',dict(ns=perf_counter_ns()-start))
        print('pages',freeze(DELIVERY,'页账',ledger(ch,True,not (learn or ask)),live=learn),flush=True)
        if learn:
            return
        print('review',freeze(DELIVERY,'页判',dict(review=digest(REVIEW.read_bytes()),
              pages=locked(DELIVERY/'页账.json')['sha']),live=ask),flush=True)
        start = perf_counter_ns()
        ch.live = ask
        answer(ch,books,ask)
        if ask:
            write_json(ROOT/'ask.json',dict(ns=perf_counter_ns()-start))
        final = ledger(ch,True)
        print('ledger',freeze(DELIVERY,'总账',final,live=ask),final['physical'])
    except BaseException:
        if learn or ask:
            freeze(DELIVERY,'中断账',ledger(ch,False),live=True)
        raise


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    for phase in ('seal','learn','ask'):
        modes.add_argument('--'+phase,action='store_true')
    trial(**vars(parser.parse_args()))
