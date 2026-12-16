"""Offline regressions against real temporary grants. No judgement is a live score."""
from contextlib import contextmanager
from dataclasses import replace
from unittest import TestCase

from lab.ai4_safety import opened
from lab.ai5_run import project
from lab.ai5_wire import Halt
from lab.ai6_cases import TASKS
from lab.ai6_select import BANDS, rank, prefix, select
from lab.ai6_trial import prepare, schedule, guard_cost
from vaks.inquiry5 import decide, snapshot
from vaks.lens42 import Budget


def pick(keep=(),read=(),peek=(),watch=(),find='',**kw):
    return dict(keep=list(keep),read=list(read),peek=list(peek),watch=list(watch),find=find,**kw)


@contextmanager
def book():
    with project() as s:
        ctx = prepare(s,'light')
        with opened(s) as b:
            yield s,b,ctx


def run(b,ctx,steps,arm='C',limit=BANDS[0],seen=None):
    def ask(slot,data):
        if seen is not None:
            seen.append(data)
        return steps.pop(0)
    return select(b,ctx,TASKS[0].ask,arm,limit,ask)


class Selection(TestCase):
    def test_cohort_and_baseline(self):
        self.assertEqual(len({(q,l.slots,a) for q,_,l,a in schedule()}),30)
        with project() as s:
            prepare(s,'paper')
        with book() as (_,b,c):
            self.assertEqual(rank(c.pages,'碎云未知词'),[])
            self.assertEqual(rank(c.pages,'今晚'),sorted(rank(c.pages,'今晚')))
            packs = [run(b,c,[],'A',l) for l in BANDS]
            self.assertEqual(packs[0].route,packs[1].route)
            self.assertEqual(packs[0].route['packet']['order'],['r1','r2','r8','r11','r13'])

    def test_find_only_and_repeat_prefix_expand_once(self):
        with book() as (_,b,c):
            seen = []
            pack = run(b,c,[pick(find='藤牌'),pick(peek=['r9']),pick(peek=['r9']),
                            pick(read=['r9']),pick(['r9'])],seen=seen)
            self.assertEqual(seen[1]['originals'],[])
            self.assertIn('r9',seen[1]['hits'])
            self.assertEqual(seen[3]['left']['chars'],224-len(prefix(c.pages[8])))
            self.assertEqual(seen[4]['left']['chars'],224-len(c.pages[8].text))
            self.assertEqual(pack.route['previewed'],['r9'])
            self.assertEqual(pack.route['opened'],['r9'])
            self.assertFalse(pack.route['rejected'])

    def test_no_preview_or_hit_as_proof(self):
        with book() as (_,b,c):
            for first in (pick(peek=['r9']),pick(find='藤牌')):
                pack = run(b,c,[first,pick(['r9'])])
                self.assertTrue(pack.route['rejected'])
                self.assertEqual(pack.pages,())

    def test_can_replace_at_exact_limit_without_refund(self):
        with book() as (_,b,c):
            steps = [pick(read=['r11']),pick(['r11'],['r2'],watch=['r11']),
                     pick(['r2'])]
            limit = Budget(chars=64,slots=2,rounds=3)
            packet = run(b,c,steps.copy(),limit=limit)
            self.assertEqual(packet.route['opened'],['r11','r2'])
            self.assertEqual(packet.route['review'],['r11'])
            self.assertEqual(packet.route['exposed'],64)
            self.assertEqual(packet.route['packet']['order'],['r2'])
            other = run(b,c,steps.copy(),'B',limit)
            self.assertTrue(other.route['rejected'])
            self.assertEqual(other.route['packet']['order'],['r11'])
            self.assertEqual(other.route['exposed'],64)
            seen = []
            def judge(_,data):
                seen.append(data)
                return dict(decision='unknown',answer='缺依据',quotes=[])
            decide(b,packet,judge)
            self.assertEqual(seen[0]['originals'],[c.pages[1].public()])
            self.assertEqual(set(seen[0]),{'stage','question','instructions','originals'})

    def test_no_whole_fits_can_still_peek_and_keep(self):
        with book() as (_,b,c):
            steps = [pick(read=['r2']),pick(['r2'],['r1'],['r11','r9']),
                     pick(['r2'],watch=['r11'])]
            seen = []
            r = run(b,c,steps,limit=Budget(47,1,3),seen=seen).route
            self.assertEqual(r['review'],['r11'])
            self.assertEqual(r['exposed'],47)
            self.assertEqual(seen[-1]['receipts'][-1]['denied'],[['read','r1'],['peek','r9']])
            self.assertEqual(r['previewed'],['r11'])
            self.assertFalse(r['rejected'])

    def test_six_open_five_final_recovery(self):
        with book() as (_,b,c):
            first = ['r13','r2']
            more = first+['r9','r12']
            proof = ['r2','r4','r9','r11','r12']
            steps = [pick(read=first),pick(first,['r9','r12']),pick(more,['r4','r11']),
                     pick(proof,watch=['r11'])]
            r = run(b,c,steps.copy()).route
            self.assertEqual(r['packet']['order'],proof)
            self.assertEqual((len(r['opened']),r['exposed'],r['review']),(6,192,[]))
            self.assertEqual(r['actions'][-1]['receipt']['dropped'],['r13'])
            for arm in 'BC':
                bad = run(b,c,steps[:3]+[pick(proof+['r13'])],arm)
                self.assertTrue(bad.route['rejected'])
                self.assertEqual(len(bad.route['opened']),6)
                self.assertEqual(len(bad.pages),4)

    def test_preview_cap_distinct_and_stop(self):
        with book() as (_,b,c):
            seen = []
            r = run(b,c,[pick(peek=['r1','r2']),pick()],limit=Budget(200,1,6),seen=seen).route
            self.assertEqual(len(seen),2)
            self.assertEqual(r['previewed'],['r1'])
            self.assertEqual(r['actions'][0]['receipt']['denied'],[['peek','r2']])
            self.assertFalse(r['rejected'])
            self.assertTrue(run(b,c,[pick(read=['r22'])]).route['rejected'])
            self.assertTrue(run(b,c,[pick(read=['r1'])],limit=Budget(200,1,1)).route['rejected'])
            with self.assertRaises(Halt):
                guard_cost([],'文'*17000)

    def test_authority_version_withdraw_and_changed_packet(self):
        with book() as (_,b,c):
            with self.assertRaises(ValueError):
                snapshot(b,replace(c.grant,purpose='method'),experimental=True)
            with self.assertRaises(ValueError):
                run(b,replace(c,grant=replace(c.grant,project='旁组')),[])
            packet = run(b,c,[pick(read=['r11']),pick(['r11'])])
            packet.route['opened'].clear()
            with self.assertRaises(ValueError):
                decide(b,packet,lambda *_:self.fail('changed seal'))
        for status in ('active','withdrawn'):
            with book() as (s,b,c):
                def change(*_):
                    s.put('k','已换地点。',project=c.grant.project,type='script',status=status)
                    s.sync()
                    return pick(peek=['r11'])
                with self.assertRaises((ValueError,RuntimeError)):
                    select(b,c,'交接','C',BANDS[0],change)
