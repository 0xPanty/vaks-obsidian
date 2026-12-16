"""Public AI3 proposal → actual draft-impact. The inner draft has no use roles."""
from unittest import TestCase

from lab.ai4_pro_bridge import CASES,study
from lab.ai4_pro_plan import DIGEST,PLAN
from lab.ai4_plan import PLAN as EARLIER


class DraftBridge(TestCase):
    def test_separate_supplement(self):
        self.assertEqual(DIGEST,'c858822aebad88f6f10a9a18df4c49cd65da0f4295b15a8d98d924a38b293a5f')
        self.assertEqual(PLAN['limits'],EARLIER['comparison']['budget'])
        self.assertEqual(len(PLAN['scenarios']),12)

    def test_actual_legacy_limits(self):
        for case in CASES:
            with self.subTest(case=case):
                row=study(case)
                self.assertEqual(row['flow'],row['originals'])
                self.assertEqual(row['unchanged'],case!='stale')
                if case in ('pair','transfer','unrelated','ordinary','eight'):
                    self.assertEqual(row['judge'],'keep' if case in ('unrelated','eight') else 'hold')
                    self.assertTrue(row['matched'])
                    self.assertFalse(row['usable'] or row['authorized'])
                    self.assertLessEqual(row['input_bytes'],14000)
                elif case in ('missing','stale'):
                    self.assertEqual(row['judge'],'rejected')
                else:
                    self.assertEqual(row['flow'],'paused')
                    self.assertEqual(row['calls'],0)
