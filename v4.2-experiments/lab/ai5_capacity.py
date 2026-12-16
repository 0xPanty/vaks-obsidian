"""Offline only. Count calls through the real trial, holding prior choices fixed. Never seal or reprice."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from lab import ai5_hint_trial as trial
from lab.ai5_audit import locked
from lab.ai5_history import freeze
from lab.ai5_hints import PAST, ROOT
from lab.ai5_meter import decode
from lab.ai5_wire import Channel, check
from vaks.common import canonical, digest, parse_message


def compare():
    rows = [decode(p) for p in (ROOT/'wire').glob('*--*.json')]
    lookups = {(r['project'],r['slot']):parse_message(r['input']) for r in rows if r['stage']=='locate'}
    called, changed, packets = set(), [], []

    class Counted(Channel):
        def call(self,key,slot,data):
            check(not self.live,'offline_only')
            if data['stage']=='locate':
                check((key,slot) not in called,'repeated_lookup')
                called.add((key,slot))
                old = lookups[key,slot]
                if old!=data:
                    rounds = data['rounds_including_this']
                    check(dict(old,rounds_including_this=rounds)==data
                          and rounds>old['rounds_including_this'],'unexpected_input_change')
                    changed.append((key,slot,old['rounds_including_this'],rounds))
                    # Ask the offline channel for the actual old choice, never a receipt for new bytes.
                    return super().call(key,slot,old)
            return super().call(key,slot,data)

    def inspect(folder,name,row,*,live):
        check(not live,'offline_only')
        if 'groups' not in row:
            return freeze(folder,name,row,live=False)
        original = locked(folder/(name+'.json'))['payload']['groups']
        check(row['groups'].keys()==original.keys(),'group_change')
        for arm,group in row['groups'].items():
            check(all(group.get(k)==original[arm].get(k)
                      for k in ('packet','request','result','score','used','full')),'packet_or_result_change')
            if arm in ('A','B'):
                packets.append((name,arm,group['packet']['order'],group['packet']['sha']))
        return digest(canonical(row))

    with patch.object(trial,'Channel',Counted),patch.object(trial,'freeze',inspect), \
            patch('lab.ai5_wire._live',side_effect=AssertionError),redirect_stdout(StringIO()):
        for key in PAST:
            trial.trial(key)

    skipped = lookups.keys()-called
    check(skipped=={k for k,d in lookups.items()
                    if all(p['chars']>d['remaining_chars'] for p in d['catalogue'])},'unexpected_calls')
    for key in sorted(skipped):
        d = lookups[key]
        print('skipped',*key,d['remaining_chars'],'<',min(p['chars'] for p in d['catalogue']))
    for change in changed:
        print('rounds changed, old choice substituted',*change)
    for packet in packets:
        print('same originals and order',*packet)
    for name,items in [('original',lookups),('observed offline',called)]:
        print(name,len(items),'lookups',sorted(Counter(slot.split('.')[1] for _,slot in items).items()))
    print('substitutions for changed inputs',len(changed),'main packets matched',len(packets))


if __name__=='__main__':
    compare()
