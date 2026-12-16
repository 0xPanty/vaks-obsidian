import unittest
from unittest.mock import patch

from lab.ai5_wire import Halt, checked_text
from lab.ai7_wiki import BOOKS, WRITE, UPDATE
from lab.ai8_refresh import (EXTRA, LIMIT, QUESTIONS, SEEDS, STEPS, account, budget,
                             maintain, prompt, source)
from vaks.common import canonical


class Refresh(unittest.TestCase):
    def test_versions_and_only_one_change(self):
        old = dict(index='旧',pages={'页':'页'},log=[])
        for k in [*SEEDS,*STEPS]:
            if k=='loom':
                continue
            with source(k) as pool:
                a,b = (prompt(k,pool,old if k in STEPS else None,arm) for arm in 'AB')
                self.assertEqual(a['instructions'],WRITE+(UPDATE if k in STEPS else ''))
                self.assertEqual(b,dict(a,instructions=a['instructions']+(EXTRA if k in STEPS else '')))
                self.assertTrue(all(q not in checked_text(canonical(b)) for q,*_ in QUESTIONS.values()))
                if k in STEPS:
                    self.assertTrue(set(QUESTIONS[k][1].split())<=pool.keys())
                    self.assertEqual([o['id'] for o in a['originals']],list(STEPS[k][1]))
                    self.assertFalse(pool.keys() & set(STEPS[k][2].values()))
            self.assertNotIn(k,BOOKS)

    def test_independent_and_continuous(self):
        from types import SimpleNamespace
        from lab.ai8_refresh import LOOM
        calls = {}
        def capture(k,s,data):
            calls[k,s] = data.get('prior',{}).get('index')
            return dict(index=k+s,pages={'页':'正文'},log='纪')
        with patch('lab.ai8_refresh.snapshot',side_effect=lambda k,p,w,l:w), patch(
                'lab.ai8_refresh.locked',return_value=dict(sha=LOOM,payload=dict(wiki=dict(
                    index='已知',pages={},log=[])))):
            maintain(SimpleNamespace(call=capture),False)
        self.assertEqual(len(calls),20)
        for a in 'AB':
            for k,(parent,*_) in STEPS.items():
                expect = '已知' if parent=='loom' else 'p2'+a+'edit' if k=='p3' else parent+'W'
                self.assertEqual(calls[k,a+'edit'],expect)

    def test_cost(self):
        def row(project,slot,n):
            return dict(project=project,slot=slot,submitted=True,status='complete',stage='learn',
                        usage=dict(totalTokens=n),input_bytes=5,output_bytes=7,input_sha=slot)
        rows = [row('q','W',10),row('q1','Aedit',LIMIT['totalTokens']-10),row('q1','Bedit',15)]
        costs = account(rows)
        self.assertEqual(costs['physical']['totalTokens'],90015)
        self.assertEqual(costs['B']['full']['totalTokens'],25)
        self.assertIsNone(costs['physical']['amount'])
        budget(rows,'q2','Bedit','好')
        with self.assertRaises(Halt):
            budget(rows,'q2','Aedit','好')
        with self.assertRaises(Halt):
            budget([row('p1','Aask',10)]*13,'p4','Aask','问')
