"""Multiple cited premises can be checked separately from unknown conditions."""
from types import SimpleNamespace
from unittest import TestCase

from lab.scenario42 import sandbox
from vaks.impact import proof_context
from vaks.version42 import RELEASE,LEDGER


class Conjunction(TestCase):
    def inspect(self,*,extra='',reason='',claim='',wrong=False):
        d=dict(subject='松岭书社',topic='入室',
               statement='两项书面确认同时有效时，会员可以进入资料室。'+claim,
               scope='书社会员',exceptions='其他人须另查。',
               reason='规则要求同时满足正式登记和持有绿卡两项条件。各方已确认同时满足两项条件。'+reason,
               branches=[['S1','S2','S3']])
        lines=['会员正式登记且持有绿卡可以进入资料室。',
               '会员名册已完成正式登记。',
               '会员持有绿卡。' if not wrong else '会员已经登记。']
        notes={}
        refs=[]
        for k,raw in enumerate(lines):
            doc=str(k)
            notes[doc]=SimpleNamespace(doc_id=doc,lines=[raw]+([extra] if extra else []),
                                       title='',path=doc+'.md',front_end=0,sha=doc)
            refs.append(dict(doc_id=doc,start=1,end=1,source_sha256=doc))
        return proof_context(SimpleNamespace(notes=notes),dict(decision=d),refs)

    def test_keep_raw_context_only_when_premises_accounted_for(self):
        context=self.inspect()
        self.assertIn('同时满足正式登记和持有绿卡',context)
        self.assertIn('两项书面确认同时有效时',context)
        self.assertIsNone(self.inspect(wrong=True))

    def test_exceptions_and_hidden_trigger_keep_veto(self):
        for kw in [dict(extra='艺术社排练结束后，即停止入室。'),
                   dict(extra='晚餐结束后入室许可才生效。'),
                   dict(extra='仅在会议结束前适用。'),
                   dict(reason='还须同时满足送达和登记两项条件。'),
                   dict(reason='以午餐结束为前提。'),
                   dict(claim='下次演出开始时失效。'),
                   dict(claim='须同时满足单独规定。')]:
            with self.subTest(kw=kw):
                self.assertIsNone(self.inspect(**kw))

    def test_wire_version_and_ledger_use_same_generation(self):
        with sandbox() as s:
            s.start()
            response=s.ask()
            self.assertEqual(response['release'],RELEASE)
            self.assertEqual(LEDGER,'precision-'+response['release'])
            self.assertEqual(response['release'],'4.2-ai1')
            self.assertNotEqual(LEDGER,'precision-4.2-r5')
