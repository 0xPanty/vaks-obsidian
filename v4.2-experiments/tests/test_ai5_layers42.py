"""Protocol checks with local callbacks only. No experimental API client."""
from contextlib import ExitStack
from unittest import TestCase

from lab.ai4_safety import opened
from lab.ai5_active import paired_question, costs, GROUPS
from lab.ai5_controls import compare
from lab.ai5_forecast import TESTS
from lab.ai5_run import project,load
from lab.ai5_stories import OTHER
from lab.ai5_wire import METER
from vaks.ai5 import Grant
from vaks.inquiry5 import snapshot


def row(name):
    return dict(slot=name,submitted=True,status='complete',input_bytes=10,output_bytes=20,
                elapsed_ms=1,amount=None,usage={k:1 for k in METER})


class Fixture:
    def __init__(self):
        self.rows,self.requests = [],[]

    def call(self,key,slot,data):
        self.rows.append(row(slot))
        self.requests.append(data)
        if data['stage']=='locate':
            return dict(read=[data['catalogue'][0]['id']],find='')
        if data['stage']=='learn':
            return dict(method='先核章程中的实际条件，缺依据则保留未知。',checks=['预约','签到'])
        if slot=='practice.judge':
            return dict(decision='no',answer='不能认定参加。',
                        quotes=[dict(id=p['id'],quote=p['text']) for p in data['originals']])
        return dict(decision='unknown',answer='未核实。',quotes=[])


class Protocols(TestCase):
    def test_recall_cost_misses_and_unrelated_control(self):
        direct,one,large = [compare(k) for k in ('dependencies','one','full')]
        self.assertEqual(direct['missed'],['夜场报名'])
        self.assertEqual(one['revised'],large['revised'])
        self.assertLess(one['read_originals'],large['read_originals'])
        self.assertEqual(compare('cold'),compare('cold'))
        self.assertFalse(compare('three',unrelated=True)['false_edits'])

    def test_pair_shares_only_equal_inputs(self):
        reader = Fixture()
        with ExitStack() as stack:
            n,w,docs = OTHER['lesson']
            g = Grant(n,w)
            books = {}
            for name in GROUPS:
                s = stack.enter_context(project())
                load(s,g,docs)
                s.sync()
                books[name] = stack.enter_context(opened(s))
            contexts = {k:snapshot(b,g,experimental=True) for k,b in books.items()}
            late = [dict(topic='课程',idea='待核。',scope='课上',risk='另有通知。',check='检查文字。')]
            result = paired_question(books,contexts,g,'test',TESTS['lesson'][0],1,reader,late)
            self.assertEqual(len(reader.rows),4)
            self.assertEqual(result['groups']['M1']['answer_shared'],'M0')
            self.assertNotIn('fallible_history',reader.requests[-2])
            self.assertIn('fallible_history',reader.requests[-1])
            self.assertEqual(reader.requests[-2]['originals'],reader.requests[-1]['originals'])
            self.assertFalse(any('score' in q for q in reader.requests))

    def test_budget_charged_once_across_ten_distinct_questions(self):
        rows = [row('late.select'),row('late.propose')]
        prep = [row('zero.select'),row('zero.propose')]
        answers = []
        for i in range(1,11):
            answers.append(dict(number=i,groups={n:dict(answer_shared=None) for n in GROUPS}))
            rows.extend(row('q'+str(i)+'.'+k) for k in ('source.lookup1','M0.judge','M1.judge','L.judge'))
        for n in (0,1,3,10):
            m = costs(prep,rows,answers,n)
            self.assertEqual(m['M0']['calls'],2*n)
            self.assertEqual(m['M1']['calls'],2*n+2)
            self.assertEqual(m['L']['calls'],2*n+2 if n else 0)
            self.assertIsNone(m['M0']['amount'])
