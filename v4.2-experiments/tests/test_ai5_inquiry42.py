from dataclasses import replace
from unittest import TestCase

from lab.ai4_safety import opened,sandbox
from tests.test_ai5_work42 import G,put,start
from vaks.inquiry5 import search,decide,snapshot


def lookup(k,r):
    return dict(read=[p['id'] for p in r['catalogue']],find='')


class FrozenAnswers(TestCase):
    def test_history_optional_original_packet_identical(self):
        with sandbox() as s:
            start(s)
            with opened(s) as b:
                ctx = snapshot(b,G,experimental=True)
                packet = search(b,ctx,'何时？',lookup)
                def answer(k,d):
                    return dict(decision='value',answer='周四',quotes=[dict(id='r1',quote='周四')])
                a = decide(b,packet,answer)
                h = decide(b,packet,answer,history=True)
                self.assertEqual(a['packet'],h['packet'])
                self.assertNotIn('fallible_history',a['request'])
                self.assertIn('周四',h['request']['fallible_history'])
                self.assertFalse(h['fact_authority'])
                with self.assertRaises(ValueError):
                    decide(b,replace(packet,question='另一问题？'),answer)
                with self.assertRaises(ValueError):
                    snapshot(b,replace(G,purpose='method'),experimental=True)

    def test_mutation_during_judgement_blocks_both_response_and_cache(self):
        with sandbox() as s:
            start(s)
            def revoke(k,d):
                put(s,'a','周四交件。',status='withdrawn')
                s.sync()
                return dict(decision='value',answer='周四',quotes=[dict(id='r1',quote='周四')])
            with opened(s) as b:
                ctx = snapshot(b,G,experimental=True)
                p = search(b,ctx,'何时？',lookup)
                with self.assertRaises((ValueError,RuntimeError)):
                    decide(b,p,revoke,history=True)
            with opened(s) as b,self.assertRaises((ValueError,RuntimeError)):
                decide(b,p,lambda *_:self.fail('撤权后不应再读取'),history=True)

    def test_missing_source_cannot_be_used_as_fact(self):
        with sandbox() as s:
            put(s,'q','周四要交吗，待确认。')
            put(s,'a','正式通知明日发布。')
            s.sync()
            with opened(s) as b:
                ctx = snapshot(b,G,experimental=True)
                self.assertEqual(len(ctx.pages),1)
                packet = search(b,ctx,'周四？',lookup)
                out = decide(b,packet,lambda *_:dict(decision='yes',answer='是',
                             quotes=[dict(id='r2',quote='周四')]))
                self.assertFalse(out['result']['located'] or out['result']['fact_authority'])
