"""Offline reporting checks. These artificial choices are never scored as model runs."""
from unittest import TestCase

from lab.ai6_audit import trace
from lab.ai6_cases import TASKS
from tests.test_ai6_select42 import book, pick, run


class Audit(TestCase):
    def test_watch_excluded_then_returned(self):
        with book() as (_,b,c):
            reads = [pick(read=['r11','r2']),pick(['r11'],peek=['r3']),pick(['r2'],find='分组')]
            x = trace(TASKS[0],run(b,c,reads+[pick(['r2'])]).route)
            self.assertEqual((x['removed'],x['state'],x['replacements']),(['r11'],'选后移出',1))
            x = trace(TASKS[0],run(b,c,reads+[pick(['r2','r11'])]).route)
            self.assertEqual((x['readded'],x['state'],x['counter_dropped']),(['r11'],'入包',True))

    def test_preview_is_not_automatically_counter_seen(self):
        with book() as (_,b,c):
            for action,state in [(pick(peek=['r11']),'预览未及'),(pick(read=['r11']),'展示未选')]:
                x = trace(TASKS[0],run(b,c,[action,pick(wait='需要核实')]).route)
                self.assertEqual(x['state'],state)
                self.assertFalse(x['complete'] or x['recovered'])

    def test_append_shadow_distinguishes_replacement_from_adding(self):
        with book() as (_,b,c):
            steps = [pick(read=['r13','r2']),pick(['r13','r2'],['r9','r12']),
                     pick(['r13','r2','r9','r12'],['r4','r11']),
                     pick(['r2','r4','r9','r11','r12'])]
            x = trace(TASKS[0],run(b,c,steps.copy()).route)
            self.assertTrue(x['complete'] and x['recovered'])
            self.assertFalse(x['append_complete'])
            self.assertEqual(x['removed'],['r13'])
            steps[1] = pick(['r2'],['r9','r12'])
            steps[2] = pick(['r2','r9','r12'],['r4','r11'])
            x = trace(TASKS[0],run(b,c,steps).route)
            self.assertTrue(x['complete'] and x['recovered'] and x['append_complete'])
            self.assertEqual(x['removed'],[])
