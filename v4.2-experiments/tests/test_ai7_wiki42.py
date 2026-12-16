import unittest
from unittest.mock import patch

from lab.ai5_wire import Halt
from lab.ai7_cases import BOOKS,ITEMS
from lab.ai7_source import edition,shortlist,verify
from lab.ai7_wiki import LIMIT, budget, compose, markdown, members, merge, pair, read


class WikiTrial(unittest.TestCase):
    def test_sources(self):
        for key in BOOKS:
            for v in (0,1):
                with edition(key,v) as (b,pool):
                    for version,q,ids,_,_ in ITEMS[key]:
                        if v!=version:
                            continue
                        data = compose(key,pool,{'snapshot':'previous'} if v else None)
                        self.assertNotIn(q,str(data))
                        self.assertNotIn('question',data)
                        self.assertEqual([p['id'] for p in data['originals']],list(BOOKS[key][v+1]))
                        first = shortlist(pool,q)
                        self.assertEqual(len(set(first)),5)
                        self.assertLessEqual(len(set(ids.split())-set(first)),4)
                        answer = dict(answer='原件已定位',cite=ids.split())
                        self.assertEqual(verify(b,key,pool,answer),[])
                        self.assertTrue(verify(b,key,{},answer))
                        i = ids.split()[0]
                        self.assertTrue(verify(b,key,pool|{i:dict(pool[i],text='伪造')},answer))
                    old = 'm02' if key=='bay' else 's01'
                    self.assertEqual(old in pool,not v)
                    self.assertEqual(bool(verify(b,key,pool,dict(answer='旧',cite=[old]))),bool(v))

    def test_trigger_then_block_or_correct(self):
        with edition('loom',1) as (b,pool):
            bad = dict(answer='错误编号',cite=['s01'])
            seen = ['s11']
            draft = dict(answer=bad,seen=seen)
            with patch('lab.ai7_wiki.ask',return_value=bad) as fake:
                row = pair(b,None,'loom',2,'问',pool,draft,[])
                self.assertIsNone(row['answer'])
                self.assertEqual([p['id'] for p in fake.call_args.args[-1]['originals']],seen)
                self.assertNotIn('wiki',fake.call_args.args[-1])
                good = dict(answer='不清楚',cite=seen)
                fake.return_value = good
                self.assertEqual(pair(b,None,'loom',2,'问',pool,draft,[])['answer'],good)
                self.assertEqual(pair(b,None,'loom',2,'问',pool,dict(draft,answer=good),[])['answer'],good)
                self.assertEqual(fake.call_count,2)

    def test_same_access(self):
        old = merge(None,dict(index='初',pages={'页':'正文','留':'未改'},log='初'))
        wiki = merge(old,dict(index='新',pages={'页':'修订'},log='更新'))
        self.assertEqual(old['pages']['页'],'正文')
        self.assertIn('未改',markdown(wiki))
        self.assertEqual(wiki['log'],['初','更新'])
        with edition('bay',1) as (_,pool):
            first = list(pool)[:5]
            packets = []
            for book in (None,wiki):
                with patch('lab.ai7_wiki.ask',side_effect=[dict(open=list(pool)),dict(answer='结论')]) as fake:
                    result = read(None,'bay','A1','问',pool,first,book)
                    self.assertEqual(len(result['seen']),9)
                    packets.append([x.args[-1]['originals'] for x in fake.call_args_list])
            self.assertEqual(packets[0],packets[1])
            self.assertEqual(list(map(len,packets[0])),[5,9])

    def test_accounting(self):
        rows = [dict(slot=s) for s in ('W0','W1','A1','B1','B1.more','C1.review')]
        self.assertEqual([len(members(rows,a)) for a in 'ABC'],[1,4,5])
        paid = [dict(slot='W0',submitted=True,status='complete',usage=dict(totalTokens=LIMIT['totalTokens']),
                     input_bytes=7,output_bytes=9)]
        budget(paid,'A1','ok')
        for slot in ['B1','C1.review']:
            with self.assertRaises(Halt):
                budget(paid,slot,'stop')
