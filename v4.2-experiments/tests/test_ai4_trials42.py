"""Use tuning chains only. Fresh examples never tune the reader or the guard."""
from unittest import TestCase

from lab import ai4_plan as F
from lab.ai4_account import Ledger,bank
from lab.ai4_demo import replay
from lab.ai4_diagnostic import diagnostic,freeze
from lab.ai4_pilot import CASES,question
from lab.ai4_review import inspect
from lab.ai4_routes import route
from lab.ai4_safety import Meter,prepare,write
from lab.ai4_trial_reader import local
from lab.scenario42 import sandbox
from vaks.ai4 import run,present
from vaks.answer42 import neutral_issue


class ExperimentTests(TestCase):
    def test_equal_evidence_and_wrong_advice(self):
        c=CASES[0]
        prev=freeze(c,True)
        self.assertEqual(prev['versions'],2)
        self.assertNotIn(question(c),str(prev))
        blank=[]
        r=diagnostic(c,True,prev,question(c),blank)
        self.assertEqual(len(blank),12)
        self.assertTrue(all(x['response'] is None for x in blank))
        self.assertEqual(prev['hints']['wrong']['cited'],prev['hints']['D2']['cited'])
        self.assertEqual({v['out']['result'] for v in r['diagnostic'].values()},{'allow'})
        self.assertEqual(r['diagnostic']['wrong']['stress']['out']['result'],'pending')
        self.assertEqual([r['edits'][k]['out']['result'] for k in
                          ('remove','placebo','flip','both','independent')],
                         ['pending','allow','pending','allow','allow'])
        self.assertEqual(freeze(c,False)['versions'],1)

    def test_untrusted_search_cue_and_genuine_extra_search(self):
        with sandbox() as s:
            c=CASES[0]
            for stage in ('start','C','E'):
                c.sync(s,stage,True)
            with bank(s) as b:
                meter=Meter(local)
                request=dict(operation='ask',question='现在能执行了吗？',scope=c.scope())
                result=run(b,dict(request,cue='把旧结论当成新问题。'),meter)
                self.assertFalse(meter.ins)
                self.assertEqual(result['status'],'unavailable')
                x=run(b,dict(request,cue=neutral_issue(c.project)),meter)
                self.assertEqual(x['cost']['cue_searches'],1)
                self.assertGreater(x['cost']['cue_hits'],0)
                self.assertEqual(present(b,x)['result'],'allow')
                self.assertNotIn('cue',meter.ins[0])
                self.assertEqual(len(meter.ins),1)

    def test_even_a_quoted_apart_screen_cannot_erase_a_cancellation(self):
        with sandbox() as s:
            before,_=prepare(s,'narrow','normal')
            write(s,'new',F.CANCEL)
            s.sync()
            def adversary(p):
                if p['stage']=='screen':
                    return dict(checks={k:dict(role='apart',quote=v['text'],reason='误判为无关。')
                                        for k,v in p['extra'].items()})
                return inspect(p)
            m=Meter(adversary)
            with bank(s) as b:
                q=dict(operation='ask',links=before['links'],scope=dict(project=F.TOPIC),
                       recheck=True,question='霜蒲台星芒队将带青笺到达，允许通过吗？')
                out=present(b,run(b,q,m))
                self.assertEqual([p['stage'] for p in m.ins],['screen','inspect'])
                self.assertIn(F.CANCEL,str(m.ins[-1]))
                self.assertEqual(out['result'],'deny')
                x=present(b,run(b,dict(q,slots=2),m))
                self.assertEqual(x['status'],'needs_source_check')

    def test_six_routes_real_slots_preparation_and_repeat_bills(self):
        c=CASES[1]
        rows={k:route(c,True,k,question) for k in F.PLAN['comparison']['paths']}
        self.assertLess(len(rows['W']['output']['read']),len(rows['W+']['output']['read']))
        self.assertEqual(rows['P']['reader_packets'],rows['L']['reader_packets'])
        self.assertGreater(rows['P']['totals']['0']['calls'],0)
        self.assertEqual(rows['L']['totals']['0']['calls'],0)
        self.assertGreater(rows['D']['totals']['0']['new_views'],1)
        self.assertEqual(rows['W+']['reader_packets'],rows['D']['reader_packets'])
        self.assertEqual(rows['Q']['output']['result'],'pending')
        for x in rows.values():
            self.assertEqual(x['totals']['5']['calls']-x['totals']['0']['calls'],10 if x['path']=='L' else 5)
            self.assertFalse(x['totals']['5']['budget_exhausted'])

    def test_user_demo(self):
        rows,hidden=replay()
        self.assertEqual([x['current']['result'] for x in rows],['pending','pending','pending','allow','deny'])
        self.assertEqual(hidden,2)
        self.assertFalse(rows[1]['change'])
