"""Supplementary stress test, wholly synthetic. Leave observed partials visible."""
import unittest
from unittest.mock import patch

from lab.noise42 import EXTRA, replay


class NoisyRetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch('lab.discovery_read42.record',side_effect=AssertionError('不得在线重跑。')):
            cls.report = replay()
        cls.cases = cls.report['cases']

    def test_not_universal_bilingual_recall(self):
        self.assertEqual(len(set(EXTRA)),100)
        for key in ('loom','echo','false'):
            case = self.cases[key]
            self.assertEqual(case['initial'], [True,False])
            self.assertFalse(any(case['study'][1]['saw_old']))
        for key in ('loom','echo','place','line'):
            case = self.cases[key]
            self.assertFalse(any(case['study'][0]['saw_old']))
            guided = case['study'][2]
            self.assertEqual(guided['saw_old'],[False,True])
            self.assertEqual((guided['links'],guided['selection'],guided['added']),(1,'protected',[]))

    def test_extra_slot_does_not_remove_an_original(self):
        for name, case in self.cases.items():
            base = case['tasks']['direct']['ids']
            for label, task in case['tasks'].items():
                with self.subTest(case=name,method=label):
                    self.assertTrue(set(base)<=set(task['ids']))
                    self.assertEqual(len(set(task['ids'])),len(task['ids']))
                    self.assertLessEqual(len(task['ids']), min(9,1+len(base)))
                    self.assertLessEqual(task['chars'],640)
                    self.assertEqual(task['cost']['calls'],dict(
                        direct=1,wide=1,early=3,late=2,context=2)[label])

    def test_transfer_coverage_separate_from_complete_answers(self):
        rows = self.report['groups']['english']
        for label, found, full, partial, size in (('direct',0,0,0,5341), ('wide',0,0,0,5631),
                ('late',2,1,1,7086),('context',3,1,2,8428),('early',4,1,3,28126)):
            row = rows[label]
            self.assertEqual((row['n'],row['found'],row['full'],row['partial'],row['input_bytes']),
                             (4,found,full,partial,size))
        self.assertEqual(self.report['groups']['new']['early']['full'],0)
        self.assertEqual(self.report['groups']['old']['early']['full'],2)
        self.assertEqual(self.report['actual']['calls'],59)

    def test_counterexamples_and_reused_packets(self):
        ill = self.cases['false']
        self.assertTrue(ill['study'][2]['saw_old'][-1])
        self.assertEqual(ill['study'][2]['links'],0)
        for t in ill['tasks'].values():
            self.assertEqual(t['draft']['action'],'unknown')
        self.assertFalse(any(t['complete'] for t in self.cases['same']['tasks'].values()))
        self.assertEqual(len({row['ticket'] for c in self.cases.values()
                              for row in c['tasks'].values()}),17)
        self.assertEqual(self.cases['loom']['tasks']['early']['ticket'],
                         self.cases['loom']['tasks']['context']['ticket'])
