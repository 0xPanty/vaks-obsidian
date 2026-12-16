"""Close this exact interrupted batch. No maintenance submissions, even with --ask."""
from argparse import ArgumentParser
from subprocess import run
from time import perf_counter_ns

from lab.ai5_wire import Unfinished
from lab.ai8_finish import ask_pairs, malformed, FIRST
from lab.ai8_refresh import (ROOT, DELIVERY, REVIEW, CAP, LOOM, SEEDS, STEPS, Trial, check,
    digest, locked, freeze, plan, ledger, source, merge, prompt, snapshot, write_json)

STOP = 'b4f742b192636e634f50aa947ea048f65ba1b1ffad0e434748f0e4d6171133b6'
ADDENDUM = '35d0ff112acf16509e6c50c72dbe4c2db8d171db6ce35d0e0b7e9dbafa955018'


def pages(ch):
    print('plan',freeze(ROOT,'约定',plan(),live=False))
    check(not ch.live and locked(DELIVERY/'织样初版.json')['sha']==LOOM,'offline_only')
    for name,sha in [('中断账',FIRST),('补记',ADDENDUM),('续行中断',STOP)]:
        record = locked(DELIVERY/(name+'.json'))
        check(record['sha']==sha,'wrong_batch')
        for f,h in record['payload']['files'].items():
            check(digest(((DELIVERY.parent if name=='补记' else ROOT)/f).read_bytes())==h,'change')
    books = {'loom':locked(DELIVERY/'织样初版.json')['payload']['wiki']}
    for n,k in enumerate(['q','p',*STEPS]):
        with source(k) as pool:
            for a in ('W' if k in SEEDS else 'BA' if n%2 else 'AB'):
                if k=='loom3' and a=='B':
                    continue  # blocked before submission, no receipt
                parent = STEPS[k][0] if a!='W' else None
                old = books.get(parent if parent not in STEPS else parent+a)
                dest = k if a=='W' else k+a
                try:
                    out = ch.call(k,'W' if a=='W' else a+'edit',prompt(k,pool,old,a))
                except Unfinished:
                    check(dest in ('q3B','loom3A') and malformed(ch.rows[-1]),'other_failure')
                    continue
                books[dest] = snapshot(dest,pool,merge(old,out),False)
    check(dict(ledger(ch,True,True),complete=False)==record['payload'],'page_ledger')
    return books


def close(ask=False):
    allowed = {t for _,docs,*_ in [*SEEDS.values(),*STEPS.values()] for _,t in docs.values()}
    ch = Trial(ROOT/'wire',cap=CAP,allowed=allowed)
    books = pages(ch)
    if ask:
        check(not any((DELIVERY/(s+'.json')).exists() for s in ('页判','总账','答题中断')),'closed')
        auth = run(['codex','login','status'],cwd='/',capture_output=True,timeout=8)
        check(auth.returncode==0 and (auth.stdout+auth.stderr).strip()==b'Logged in using ChatGPT',
              'subscription_required')
    print('review',freeze(DELIVERY,'页判',dict(pages=STOP,review=digest(REVIEW.read_bytes()),
          runner=digest((DELIVERY.parent/'lab/ai8_close.py').read_bytes())),live=ask),flush=True)
    start = perf_counter_ns()
    try:
        ask_pairs(ch,books,ask)
        if ask:
            write_json(ROOT/'ask.json',dict(ns=perf_counter_ns()-start))
        book = dict(ledger(ch,True),complete=False,missing=['q3B','loom3A','loom3B'])
        print('ledger',freeze(DELIVERY,'总账',book,live=ask),book['physical'])
    except BaseException:
        if ask:
            freeze(DELIVERY,'答题中断',ledger(ch,False),live=True)
        raise


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--ask',action='store_true')
    close(**vars(cli.parse_args()))
