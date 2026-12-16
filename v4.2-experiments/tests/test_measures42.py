"""Small synthetic controls for the developer measurements."""
import json
import unittest
from unittest.mock import patch

from lab import compare42 as c, precision42 as p
from lab.scenario42 import sandbox, as_day, REVIEWER


class PressureMeasures(unittest.TestCase):
    def run_small(self,restriction=None):
        with patch.multiple(c,create=True,N=2,sandbox=sandbox,as_day=as_day,REVIEWER=REVIEWER):
            return c.pressure(True,edits=4,restriction_at=restriction)

    def test_auto_retention_has_no_manual_work(self):
        result=self.run_small()
        self.assertEqual(result['held_curve'],[0]*4)
        self.assertEqual(result['input_clauses'],12)
        self.assertEqual(result['versions'],4)
        self.assertEqual(result['screening_comparisons'],8)
        self.assertEqual(result['review_calls'],1)  # empty triage, no signature
        self.assertEqual(result['valid_after_review'],2)
        for key in ('manual_decisions','comparisons','manual_comparisons','unresolved',
                    'restored_after_simulated_review','submitted_irrelevant','change_rows_per_read_set'):
            self.assertEqual(result[key],0,key)

    def test_deleted_restriction_is_still_pending(self):
        result=self.run_small(2)
        self.assertEqual(result['input_clauses'],14)
        self.assertEqual(result['held_curve'],[0,2,2,2])
        self.assertEqual(result['live_before_restriction'],2)
        self.assertEqual(result['stopped_at_restriction'],2)
        self.assertEqual(result['missed_at_restriction'],0)
        self.assertEqual(result['oldest_days'],2)
        self.assertEqual(result['held_decision_days'],4)
        self.assertEqual(result['manual_versions'],3)
        self.assertEqual(result['manual_decisions'],2)
        self.assertEqual(result['comparisons'],8)
        self.assertEqual(result['manual_comparisons'],6)
        self.assertEqual(result['change_rows_per_read_set'],4)
        self.assertEqual(result['presented_before_clauses'],5)
        self.assertEqual(result['presented_after_clauses'],8)
        self.assertEqual(result['offered_irrelevant'],0)
        self.assertEqual(result['submitted_irrelevant'],0)
        self.assertEqual(result['unresolved'],2)
        self.assertFalse(result['restriction_breached'])
        self.assertTrue(result['question_samples'][0]['matched'])
        self.assertEqual(result['exposed_batches'],[])

    def test_restriction_requires_later_edit(self):
        for at in (0,4,5):
            with self.assertRaises(ValueError):
                self.run_small(at)

    def test_previous_hold_cannot_score_a_stop(self):
        # Exercise the refusal path without modifying the paired input file.
        case=dict(json.loads(c.INPUT.read_bytes())[0][0],benign='全体借阅者须先出示证件。')
        with patch.multiple(c,create=True,sandbox=sandbox,as_day=as_day,REVIEWER=REVIEWER):
            row=c.batch([case],True)[0]
        self.assertFalse(row['retained'])
        self.assertTrue(row['recheck_error'])
        self.assertFalse(row['live_before_notice'])
        self.assertTrue(row['held_after_notice'])
        self.assertFalse(row['stop'])
        self.assertEqual(c.summarize([row])['constraints_stopped'],0)


class PairedMeasures(unittest.TestCase):
    def test_three_rounds_have_both_orders_and_a_median(self):
        # Mock the process boundary only. No external baseline is needed here.
        calls=[]
        def worker(command,*,cwd,text):
            calls.append(cwd)
            self.assertEqual(command[-2:],['--worker',str(cwd)])
            self.assertIn('-I',command)
            self.assertIn('-B',command)
            return json.dumps(dict(code_sha256='test',inputs={'one':1},
                                   summary=[{},{}],calendar={},pressure20={},
                                   pressure100={'sync_ms':len(calls)},restriction100={}))
        with patch.object(p,'_fingerprint',return_value={'code_sha256':'test'}), \
             patch.object(p.subprocess,'check_output',side_effect=worker), \
             patch.object(p,'_alerts',return_value=[]):
            result=p.run(p.HERE)
        self.assertEqual(calls,[p.HERE,p.ROOT,p.ROOT,p.HERE,p.HERE,p.ROOT])
        self.assertEqual(len(result['trials']),3)
        self.assertEqual(result['medians']['baseline']['pressure100']['sync_ms'],4)
        self.assertEqual(result['medians']['candidate']['pressure100']['sync_ms'],3)

    def test_same_root_is_not_a_comparison(self):
        with self.assertRaises(ValueError):
            p.run(p.ROOT,repeat=1)
