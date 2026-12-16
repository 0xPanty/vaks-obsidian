"""Simulate a local host interruption using existing, read-only development receipts."""
from argparse import ArgumentParser
from unittest.mock import patch

from lab.ai4_safety import opened
from lab.ai5_audit import locked
from lab.ai5_history import freeze
from lab.ai5_run import ROOT, Reader, COLD, load, project, study, compact
from lab.ai5_wire import Channel, DELIVERY, check
from vaks import ai5,session42


class Crash(RuntimeError):
    pass


def recover(revoke):
    grant = ai5.Grant('山眠纸坊')
    expected = locked(ROOT/'cold-zero.json')['payload']
    ch = Channel(ROOT/'wire',live=False,allowed=[n.text for n in COLD[0]])
    reader = Reader(ch,'cold','zero')
    complete = session42._complete
    def cut(*args,**kwargs):
        if args[5].wire['slot']=='zero.propose':
            raise Crash
        return complete(*args,**kwargs)
    with project() as s:
        load(s,grant,COLD[0])
        s.sync()
        try:
            with patch('vaks.session42._complete',side_effect=cut):
                study(s,grant,reader)
        except Crash:
            pass
        else:
            raise AssertionError('故障没有触发')
        hold = study(s,grant,reader)
        check(hold['status']=='unconfirmed' and hold['cost']['calls']==0,'unexpected_resubmit')
        if revoke:
            n = COLD[0][0]
            s.put(n.tag,n.text,title=n.label,project=grant.project,status='withdrawn')
            s.sync()
        with opened(s,write=True) as b:
            recover = reader.recover(b,grant,'propose')
        if not revoke:
            outcome = study(s,grant,reader)
            check(outcome['cost']['calls']==0 and outcome['cost']['reused']==ch.reused,
                  'paid_twice_after_recovery')
            check(compact(s,grant,outcome)['cards']==expected['snapshot']['cards'],'versions_changed')
        with opened(s) as b:
            state = ai5.inspect(b,grant,experimental=True)
            with b._access():
                remaining = b.db.execute('SELECT COUNT(*) FROM ai5_replies').fetchone()[0]
        cost = state['project']
        check(remaining==0 and cost['unresolved']==cost['fresh']==0
              and cost['input_bytes']==expected['paid']['input_bytes']
              and cost['output_bytes']==expected['paid']['output_bytes']
              and ch.reused==cost['calls']==len(ch.rows),'cache_or_cost_drift')
        check(recover['status']==('accounted_only' if revoke else 'restored')
              and bool(state['views'])!=revoke,'revoked_result_leaked')
        return dict(revoked=revoke,blocked=hold['status'],result=recover['status'],
                    cache_rows=remaining,replay_calls=ch.reused,views=len(state['views']),
                    original_charge=expected['paid'],new_calls=0)


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--save',action='store_true')
    a = parser.parse_args()
    rows = [recover(revoke) for revoke in (False,True)]
    freeze(DELIVERY/'对照','interrupted',dict(simulated=True,rows=rows),live=a.save)
    for r in rows:
        print(r['result'],'views',r['views'],'new calls',r['new_calls'],'replay',r['replay_calls'])
