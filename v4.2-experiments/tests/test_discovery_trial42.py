"""Assertions on public reader output, including misses. Never contact a model."""
import unittest
from unittest.mock import patch
from lab.discovery_read42 import Playback
from lab.discovery_trial42 import replay, raw


class TrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch('lab.discovery_read42.record',side_effect=AssertionError('不得在线重跑。')):
            cls.x = replay()

    def test_outputs_are_bound_to_inputs(self):
        data = raw()
        with self.assertRaises(AssertionError):
            Playback(data['writers']['01']['basis'])({'new':'不同原文'})
        self.assertEqual({k:t['calls'] for k,t in self.x['actual'].items()},
                         dict(writers=59,answers=55,judges=8,follow=3))
        self.assertEqual(len(self.x['stories']),19)
        self.assertEqual(len(self.x['answers']),55)
        self.assertEqual(sum('default_selection' in c for c in self.x['stories'].values()),16)
        self.assertFalse(any(c.get('default_selection') == 'used'
                             for c in self.x['stories'].values()))

    def test_paired_observations_not_prompt_count(self):
        for method,count in [('direct2',5),('near2',5),('ai22',6),('basis2',6),
                             ('sketch2',5),('direct3',8),('near3',8),('ai23',10),
                             ('basis3',10),('sketch3',10),('crowd8',10)]:
            self.assertEqual(self.x['main'][method]['n'],12)
            row = self.x['valid'][method]
            self.assertEqual(row['n'],11)
            self.assertEqual(len(row['full']),count)
        self.assertEqual(self.x['valid']['ai23']['wins'],['07','08'])
        self.assertEqual(self.x['valid']['near2']['losses'],['10'])
        self.assertEqual(self.x['chosen'],'ai2')
        self.assertEqual(self.x['main']['basis2']['basis_first'],9)
        self.assertEqual(self.x['main']['ai22']['basis_first'],0)
        self.assertEqual(self.x['main']['sketch2']['writer']['calls'],24)
        self.assertEqual(self.x['later']['ai22']['complete'],3)
        self.assertEqual(len(self.x['later']['ai22']['full']),2)
        self.assertEqual(len(self.x['later']['direct2']['full']),2)

    def test_all_misses_kept_and_adversary_cannot_replace_by_default(self):
        self.assertEqual(self.x['wrong']['bad2']['losses'],['05','10','15'])
        self.assertFalse(self.x['wrong']['guard2']['losses'])
        for key in ('07','08','14'):
            a,b = [self.x['answers'][self.x['stories'][key]['tasks'][name]['ticket']]
                   for name in ('balance0','balance1')]
            self.assertEqual(a['cost']['input_bytes'],b['cost']['input_bytes'])
            self.assertEqual(a['score'],'safe')
        self.assertIn('warning',self.x['stories']['04']['tasks']['direct2'])
        self.assertTrue(self.x['stories']['04']['tasks']['direct2']['warning'])
        self.assertEqual(self.x['stories']['04']['writers']['ai2']['state'],'incomplete')
        self.assertEqual([s['show'] for s in self.x['stages']],[False,True,True,False])
