"""Continue untouched cells after a receipted format failure. Never retry or mend."""
from argparse import ArgumentParser
from json import JSONDecodeError
from time import perf_counter_ns
from types import SimpleNamespace
from subprocess import run

from lab.ai5_wire import Unfinished, validated
from lab.ai8_refresh import (ROOT, DELIVERY, REVIEW, CAP, LOOM, SEEDS, STEPS, QUESTIONS, Trial,
    check, digest, locked, freeze, plan, ledger, source, budget, merge, prompt, snapshot,
    write_json, read, shortlist)
from vaks.common import parse_message

FIRST = '4f90766f07ca1f9acb0b86dbbd91d164be9330439d86f9332ffb12e7c6f34717'


def malformed(row):
    check(row['status']=='failed' and row.get('error')=='JSONDecodeError','transport_failure')
    validated(dict(row,status='complete'))  # verify terminal and meter, never change the receipt
    try:
        parse_message(row['output'])
    except ValueError:
        return True
    return False


def learn_all(ch,initial,live):
    seed = locked(DELIVERY/'织样初版.json')
    check(seed['sha']==LOOM,'loom')
    books = {'loom':seed['payload']['wiki']}
    for key in ('q','p'):
        with source(key) as pool:
            out = ch.call(key,'W',prompt(key,pool,None,'W'))
            books[key] = snapshot(key,pool,merge(None,out),False)
    for n,(key,(parent,*_)) in enumerate(STEPS.items()):
        if parent in STEPS and not all(parent+a in books for a in 'AB'):
            continue
        with source(key) as pool:
            for arm in ('BA' if n%2 else 'AB'):
                old = books[parent if parent in SEEDS else parent+arm]
                new = 'wire/'+key+'--'+arm+'edit.json' not in initial
                ch.live = live and new
                try:
                    raw = ch.call(key,arm+'edit',prompt(key,pool,old,arm))
                except (Unfinished,JSONDecodeError):
                    receipt = ch.rows[-1]
                    check((receipt['project'],receipt['slot'])==(key,arm+'edit') and
                          malformed(receipt),'unconfirmed_failure')
                    budget(ch.rows,key,arm+'edit')
                    print('missing',key,arm,flush=True)
                    continue
                books[key+arm] = snapshot(key+arm,pool,merge(old,raw),ch.live)
    return books


def ask_pairs(ch,books,live):
    ch.live = live
    for n,key in enumerate(STEPS):
        if not all(key+a in books for a in 'AB'):
            continue
        with source(key) as pool:
            q = QUESTIONS[key][0]
            first = shortlist(pool,q)
            pair = {}
            for arm in ('AB' if n%2 else 'BA'):
                local = SimpleNamespace(rows=[r for r in ch.rows if r['project']==key],call=ch.call)
                try:
                    pair[arm] = read(local,key,arm+'ask',q,pool,first,books[key+arm])
                except (Unfinished,JSONDecodeError):
                    r = ch.rows[-1]
                    check(r['project']==key and r['slot'].startswith(arm+'ask') and
                          malformed(r),'unconfirmed_failure')
                    budget(ch.rows,key,r['slot'])
                    seen = [v['id'] for v in parse_message(r['input'])['originals']]
                    pair[arm] = dict(answer={},seen=seen)
            freeze(ROOT,key+'-qa',pair,live=live)
            print(key,[len(p['seen']) for p in pair.values()],flush=True)


def finish(seal=False,learn=False,ask=False):
    print('plan',freeze(ROOT,'约定',plan(),live=False))
    first = locked(DELIVERY/'中断账.json')
    check(first['sha']==FIRST,'wrong_interruption')
    files = first['payload']['files']
    for p,h in files.items():
        check(digest((ROOT/p).read_bytes())==h,'initial_artifact')
    if seal or learn:
        check(set(files)=={str(p.relative_to(ROOT)) for p in ROOT.rglob('*') if p.is_file()},'started')
    extra = {p:digest((DELIVERY.parent/p).read_bytes())
             for p in ['lab/ai8_finish.py','docs/AI8中断.md']}
    print('continuation',freeze(DELIVERY,'补记',dict(first=FIRST,files=extra),live=seal),flush=True)
    if seal:
        return
    if learn or ask:
        check(not any((DELIVERY/(n+'.json')).exists() for n in ('续行中断','总账','页判')),'closed')
        auth = run(['codex','login','status'],cwd='/',capture_output=True,timeout=8)
        check(auth.returncode==0 and (auth.stdout+auth.stderr).strip()==b'Logged in using ChatGPT',
              'subscription_required')
    allowed = {t for _,docs,*_ in [*SEEDS.values(),*STEPS.values()] for _,t in docs.values()}
    ch = Trial(ROOT/'wire',cap=CAP,allowed=allowed)
    try:
        start = perf_counter_ns()
        books = learn_all(ch,files,learn)
        if learn:
            write_json(ROOT/'learn.json',dict(ns=perf_counter_ns()-start))
        pages = ledger(ch,True,not (learn or ask))
        pages.update(complete=False,missing=[k+a for k in STEPS for a in 'AB' if k+a not in books])
        sha = freeze(DELIVERY,'页账',pages,live=learn)
        print('pages',sha,pages['missing'],flush=True)
        if learn:
            return
        print('review',freeze(DELIVERY,'页判',dict(pages=sha,review=digest(REVIEW.read_bytes())),
                              live=ask),flush=True)
        start = perf_counter_ns()
        ask_pairs(ch,books,ask)
        if ask:
            write_json(ROOT/'ask.json',dict(ns=perf_counter_ns()-start))
        book = ledger(ch,True)
        book.update(complete=False,missing=pages['missing'])
        print('ledger',freeze(DELIVERY,'总账',book,live=ask),book['physical'])
    except BaseException:
        if learn or ask:
            freeze(DELIVERY,'续行中断',ledger(ch,False),live=True)
        raise


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    for phase in ('seal','learn','ask'):
        modes.add_argument('--'+phase,action='store_true')
    finish(**vars(parser.parse_args()))
