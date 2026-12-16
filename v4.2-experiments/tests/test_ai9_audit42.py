from unittest import TestCase
from lab.ai9_audit import compare, cite
from lab.ai9_trial import account


class Accounting(TestCase):
    def test_physical_and_logical(self):
        row = dict(project='isle-1-ask',slot='BC',submitted=True,status='complete',
                   stage='judge',input_sha='same',usage=dict(totalTokens=1800),elapsed_ms=1000)
        rows = [row, dict(row,slot='A',input_sha='different'),
                dict(row,project='isle-4-file',slot='C',stage='learn')]
        book = account(rows)
        self.assertEqual(book['A']['file']['calls'],0)
        self.assertEqual(book['C']['file']['calls'],1)
        self.assertEqual(book['physical']['full']['calls'],3)
        self.assertEqual(book['physical']['ask']['totalTokens'],3600)
        self.assertEqual(sum(book[a]['full']['totalTokens'] for a in 'ABC'),7200)

    def test_cite(self):
        records = {'x01':dict(active=False),'x02':dict(active=True)}
        self.assertEqual(cite('[旧x01] [x02]','x02','x01',records),([],[]))
        self.assertEqual(cite('[x01] [x02]','x02','x01',records),(['旧x01'],['x01']))
        self.assertEqual(cite('[旧x03]','x02','',records),(['x02'],['x03']))

    def test_pairs(self):
        self.assertEqual(compare([dict(A=[1],B=[0]),dict(A=[0],B=[0])],0,'B','A'),'0/1/1')
