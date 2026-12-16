"""Scripted transport checks for the lab protocol only, never scored as answers."""
from unittest import TestCase
from unittest.mock import Mock, patch

from lab.ai5_hint_trial import (PAST, LIMIT, READ, charge, current, declaration, fits, one,
                                opened, prior, project, run_arm)

OPTIONS = dict(h1=dict(method='查清来源',refs=['r1']),h2=dict(method='核实变化',refs=['r2']))


class Paths(TestCase):
    def test_full_small_and_both_searches_share_current_scope(self):
        for key in PAST:
            with self.subTest(key=key),project() as s:
                old = prior(s,key)
                ctx,tasks = current(s,key,old)
                self.assertEqual(fits(ctx.pages),key=='pocket')
                for t in tasks:
                    self.assertTrue(fits([p for p in ctx.pages if p.id in t.required]))
                if key!='pocket':
                    self.assertGreater(sum(len(p.text) for p in ctx.pages),5*READ.chars)
                with opened(s) as b:
                    requests = {}
                    def ask(arm,k,d):
                        requests[arm,k] = d
                        if k=='judge':
                            return dict(decision='unknown',answer='材料不足。',quotes=[])
                        cmd = dict(read=['r1'] if k=='lookup1' else [],find='')
                        return cmd if arm=='A' else dict(cmd,use=['h1','h2'])
                    a,_ = run_arm(b,ctx,tasks[0],{},'A',ask,3)
                    h,_ = run_arm(b,ctx,tasks[0],OPTIONS,'B',ask,3)
                    self.assertEqual(h['used'],['h1','h2'])
                    self.assertEqual(h['packet']['order'],['r1'])  # h2 cannot fetch or prove anything.
                    self.assertNotIn('fallible_history',h['request'])
                    self.assertNotIn('guide',h['request'])
                    if key=='pocket':
                        self.assertEqual(a['packet']['order'],[p.id for p in ctx.pages])
                        self.assertNotIn(('A','lookup1'),requests)
                    else:
                        self.assertEqual(a['request'],h['request'])
                        for label in ['lookup1','lookup2']:
                            raw = requests['A',label]
                            self.assertNotIn('guide',raw)
                            self.assertEqual(raw['catalogue'],requests['B',label]['catalogue'])

    def test_invalid_declaration_stays_invalid(self):
        cmd = dict(read=['r1'],find='')
        for bad in (['h3'],[1],['h1','h1'],'h1',None):
            raw = dict(cmd,use=bad)
            self.assertEqual(declaration(raw,OPTIONS),(raw,None))
        self.assertEqual(declaration(dict(cmd,use=[]),OPTIONS),(cmd,[]))
        echo = dict(selection=cmd,use=['h1'])
        self.assertEqual(declaration(echo,OPTIONS),(echo,None))
        self.assertEqual(declaration(cmd,OPTIONS),(cmd,None))

    def test_project_cap_checks_before_submission_and_counts_the_old_call(self):
        fee = dict(status='complete',submitted=True,input_bytes=1,output_bytes=1)
        ch = Mock()
        for used in [[fee]*LIMIT['calls'],[dict(fee,input_bytes=LIMIT['input_bytes'])],
                     [dict(fee,output_bytes=LIMIT['output_bytes'])]]:
            with self.assertRaisesRegex(ValueError,'arm_budget'):
                charge(ch,'k','slot',{},used)
        ch.call.assert_not_called()

    def test_diagnostics_reuse_identical_selected_originals_and_order(self):
        def fake(ch,key,slot,data,account):
            if data['stage']=='judge':
                return dict(decision='unknown',answer='证据待补。',quotes=[])
            cmd = dict(read=['r3','r1'] if 'lookup1' in slot else [],find='')
            return dict(cmd,use=['h1']) if 'guide' in data else cmd
        with project() as s,patch('lab.ai5_hint_trial.charge',fake),patch('lab.ai5_hint_trial.freeze'), \
                patch('builtins.print'):
            old = prior(s,'move')
            ctx,tasks = current(s,'move',old)
            with opened(s) as b:
                row = one(b,ctx,'move',1,tasks[0],OPTIONS,dict(A=[],B=[],D=[]),False)
            d = row['groups']
            self.assertEqual(d['B']['packet']['order'],['r3','r1'])
            for arm in ('method','general'):
                self.assertEqual(d[arm]['request']['originals'],d['B']['request']['originals'])
            self.assertEqual(d['method']['request']['fallible_history'],'查清来源')
