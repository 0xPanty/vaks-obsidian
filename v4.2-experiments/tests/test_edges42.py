"""Boundary and integration checks using only newly generated public scenarios."""
from contextlib import ExitStack
from pathlib import Path
from subprocess import Popen,PIPE
import sys
from unittest import TestCase
from unittest.mock import patch

from lab.experience42 import grouping, experiment
from lab.scenario42 import sandbox, as_day, CLAIM, ROOT, SUBJECT, REVIEWER
from tests.test_resolution42 import temporary, NOTICE, FALLBACK, END
from vaks.common import canonical


class DecisionBoundaries(TestCase):
    def test_parent_date_bound_and_independent_alternative(self):
        with sandbox() as s:
            k=s.start(since='2026-12-20')
            d=s.approve(since='2026-11-01',topic='后续判断',branches=[[k,'S1']])
            alt=s.approve(since='2026-11-01',topic='另一条独立支持',branches=[[k],['S1']])
            for key,status in ((d,'outside'),(alt,'within_recorded_dates')):
                self.assertEqual(s.call('trace',target=key,effective_on='2026-12-10')['items'][0]['date_check'],status)

    def test_parent_without_start_is_not_filled_by_its_child(self):
        with sandbox() as s:
            k=s.start()
            d=s.approve(since='2026-11-01',topic='下游',branches=[[k,'S1']])
            self.assertEqual(s.call('trace',target=d,effective_on='2026-12-10')['items'][0]['date_check'],'unspecified')

    def test_dated_source_readable_only_as_historical(self):
        with sandbox() as s:
            s.put('base',ROOT,valid_to='2026-12-31')
            s.sync()
            k=s.approve(since='2026-12-28')
            with as_day('2027-01-01'):
                self.assertFalse(s.card(k)['valid'])
                archived=s.call('trace',target=k,effective_on='2026-12-31')['items'][0]
                self.assertEqual(archived['date_check'],'outside')
                self.assertEqual(archived['historical']['evidence'][0]['source_status'],'expired')
                self.assertNotIn('statement',s.ask()['knowledge'])
                s.put('base',ROOT,valid_to='2026-12-31',status='withdrawn')
                s.sync()
                self.assertFalse(s.call('trace',target=k)['items'])

    def test_revoke_parent_covers_historical_child(self):
        with sandbox() as s:
            k=s.start()
            d=s.approve(topic='下游',branches=[[k,'S1']])
            s.call('withdraw',target=k,reason='撤回父项',revision=s.call('status')['revision'])
            self.assertFalse(s.call('trace',target=d)['items'])

    def test_negated_or_quoted_restore_cannot_be_scheduled(self):
        for tail in ('并非节后仍按原办法。','节后仍按原办法？','节后仍按原办法，前提是另行批准。',
                     '“节后仍按原办法”是错误理解。','节后仍按原办法。\n这句是谣言。'):
            with self.subTest(tail), sandbox() as s:
                k=s.start()
                a=temporary(s,k,NOTICE+'\n'+tail)
                with self.assertRaises(ValueError):
                    s.sign(a)

    def test_different_outcomes_from_one_document(self):
        r=grouping()
        self.assertEqual((r['total'],r['distinct']),(3,1))
        self.assertEqual(r['states'],['affected','supported','review_change'])

    def test_direct_signature_cannot_waive_a_named_scope_change(self):
        with sandbox() as s:
            k=s.start()
            s.put('dispatch','松湾展览社本批展板改送南馆。')
            s.sync()
            v=s.call('recheck',target=k)
            with self.assertRaises(ValueError):
                s.call('recheck',target=k,reason='未逐条裁定。',reviewer=REVIEWER,token=v['token'])
            with self.assertRaises(ValueError):
                s.sign(s.action(k,'irrelevant','未选定所核句。'))

    def test_opinion_amendment_and_replay(self):
        with sandbox() as s:
            k=s.start()
            s.put('memo','花坛浇水时间安排。')
            s.sync()
            a=s.action(k,'irrelevant','园林工作与展务无关。')
            v=s.call('resolve',actions=[a])
            with self.assertRaises(ValueError):
                s.call('resolve',actions=[a|dict(verdict='uncertain')],reviewer=REVIEWER,token=v['token'])
            s.call('resolve',actions=[a],reviewer=REVIEWER,token=v['token'])
            with self.assertRaises(ValueError):
                s.call('resolve',actions=[a],reviewer=REVIEWER,token=v['token'])
            self.assertEqual(s.call('trace',target=k)['items'][0]['historical']['reviews'][-1]['verdict'],'irrelevant')

    def test_three_writers_only_one_can_sign(self):
        with sandbox() as s:
            k=s.start()
            s.put('memo','其他社团的聚会安排。')
            s.sync()
            a=s.action(k,'irrelevant','无交集，已核对。')
            v=s.call('resolve',actions=[a])
            code="""
import sys,json
from pathlib import Path
from lab.scenario42 import as_day
from vaks.flow import run_local
from vaks.workspace import Workspace
payload=json.loads(sys.stdin.read())
with as_day('2026-12-29'),Workspace.open(Path(sys.argv[1]), semantic='off') as ws:
    try:
        r=run_local(ws,'展务','pilot','resolve',payload)
        print('signed' if r['cards'][0]['valid'] else 'invalid')
    except ValueError:
        print('rejected')
"""
            with ExitStack() as stack:
                ps=[stack.enter_context(Popen([sys.executable,'-B','-c',code,str(s.run)],
                   cwd=Path(__file__).resolve().parents[1],stdin=PIPE,stdout=PIPE,stderr=PIPE,text=True)) for _ in range(3)]
                for p in ps:
                    p.stdin.write(canonical(dict(actions=[a],reviewer=REVIEWER,token=v['token'])))
                    p.stdin.close()
                output=[]
                for p in ps:
                    self.assertEqual(p.wait(timeout=25),0,p.stderr.read())
                    output.append(p.stdout.read().strip())
                self.assertEqual(sorted(output),['rejected','rejected','signed'])
            self.assertEqual(s.call('status')['revision'],v['revision']+1)

    def test_reorder_visible_members_only(self):
        class Fake:
            def score(self,pairs):
                self.inputs=list(pairs)
                return list(range(len(pairs)))
        with sandbox() as s:
            k=s.start()
            s.approve(topic='另一记录')
            revoked=s.approve(topic='不能转交的历史项')
            s.call('withdraw',revision=s.call('status')['revision'],target=revoked,reason='明确撤回')
            f=Fake()
            with patch('vaks.trace._local_ranker',return_value=f):
                a=s.call('trace',question=SUBJECT)
                b=s.call('trace',question=SUBJECT,method='local')
            self.assertEqual({r['id'] for r in a['items']},{r['id'] for r in b['items']})
            self.assertEqual(len(f.inputs),2)
            self.assertNotIn('不能转交的历史项',canonical(f.inputs))
            self.assertTrue(all('historical' not in r for r in b['items']))
            self.assertEqual(s.call('trace',target=k)['items'][0]['historical']['statement'],CLAIM)

    def test_diagnostics_do_not_grant_authority(self):
        with sandbox() as s:
            s.start()
            for q in ['松湾展览社的北馆普通展板在十八点停止收件？','松湾展览社的南馆普通展板呢？']:
                p=s.ask(q)
                self.assertFalse(p['diagnosis']['authorizes_use'])
                self.assertNotEqual(p['diagnosis']['code'],'reviewed')
                self.assertNotIn('statement',p['knowledge'])
            self.assertEqual(s.ask(scope='另一个范围')['diagnosis']['code'],'different_scope')

    def test_demo_is_scoped_and_deletes_each_run(self):
        a=experiment(dict(kind='notice',text='松湾展览社北馆更正收件时限。'))
        self.assertNotEqual(a['state'],'supported')
        b=experiment(dict(kind='query',text='松展社以前是怎么说的？'))
        self.assertEqual(b['state'],'supported')
        for payload in [dict(kind='notice',text='a',path='outside'),dict(kind='approve',text='签字'),
                        dict(kind='query',text='a'*351),dict(kind='notice',text='https://example.invalid')]:
            with self.assertRaises(ValueError):
                experiment(payload)
