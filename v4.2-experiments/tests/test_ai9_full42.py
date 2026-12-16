import unittest
from unittest.mock import patch

from lab.ai9_trial import (KEYS,STREAMS,request,groups,edited,charge,budget,restore,
                           refs,alerts,host,originals,marks,plan)
from lab.ai5_wire import checked_text,Halt
from vaks.common import canonical


class Full(unittest.TestCase):
    def test_no_future_or_keys(self):
        for key,(_,batches,*_) in STREAMS.items():
            ids = set()
            for t,batch in enumerate(batches,1):
                ids.update(batch)
                self.assertEqual(ids,{r['id'] for r in originals(key,t)})
                data = request(key,t,'update',{})
                q = KEYS[key][t-1][0]
                self.assertEqual(data['originals'],request(key,t,'ask',question=q)['originals'])
                self.assertNotIn('wiki',request(key,t,'ask',question=q))
                raw = checked_text(canonical(data))
                for question,needed,old,answer,_ in KEYS[key]:
                    self.assertNotIn(question,raw)
                    self.assertNotIn(answer,raw)
                self.assertTrue(set((' '.join(KEYS[key][t-1][1:3])).split())<=ids)

    def test_fork(self):
        self.assertEqual(list(groups('CAB',dict(A=1,B=2,C=2),False)),['BC','A'])
        self.assertEqual(list(groups('CAB',dict(A=1,B=2,C=2),True)),['C','A','B'])
        self.assertEqual(list(groups('CAB',dict(A=1,B=2,C=3),False)),['C','A','B'])
        self.assertEqual(list(groups('CAB',dict(C=2),True)),['C'])
        rows = [dict(slot='BC',project='drum-2-ask')]
        self.assertEqual(charge(rows,'drum','B'),charge(rows,'drum','C'))
        self.assertFalse(charge(rows,'isle','B'))
        self.assertFalse(charge(rows,'drum','A'))
        with self.assertRaises(Halt):
            budget([],'drum','BC','a'*225001)

    def test_archive_and_current(self):
        for key,ids in [('drum',['d03']),('isle',['i06','i09'])]:
            with host(key,4) as (info,inspect):
                for i in ids:
                    self.assertTrue(alerts(inspect({'x':refs('['+i+']')})))
                    self.assertFalse(alerts(inspect({'x':refs('[旧'+i+']')})))
                self.assertTrue(alerts(inspect({'x':refs('[旧x30]')})))
                if key=='isle':
                    self.assertEqual(info['records']['i09']['validity'],'retracted')
                    self.assertFalse(info['records']['i09']['same_anchor'])
                    self.assertTrue(info['records']['i06']['same_anchor'])
        with host('drum',3) as (info,inspect):
            self.assertFalse(alerts(inspect(marks({'x':'五轮 [d03]','log':'[x33]'}))))
            self.assertTrue(alerts(inspect({'x':refs('[d11]')})))
            self.assertNotIn('i01',info['archive'])

    def test_edit_non_mutating(self):
        old = dict(x='old',log='1')
        self.assertEqual(edited(old,dict(x=None,log='2',y='new'))[0],dict(log='1\n2',y='new'))
        self.assertEqual(old['x'],'old')
        with patch('lab.ai9_trial.validated'):
            self.assertEqual(restore(dict(output='{"x":"a"}}',error='JSONDecodeError')),dict(x='a'))
            with self.assertRaises(Halt):
                restore(dict(error='incomplete'))

    def test_plan(self):
        self.assertEqual(plan()['cap'],70)
