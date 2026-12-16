"""A neutral observation depends on the rule it would be applied to."""
from unittest import TestCase

from lab.scenario42 import sandbox, ROOT, SUBJECT, REVIEWER
from vaks.common import canonical


class ContextChecks(TestCase):
    def test_negative_premise_and_condition_elsewhere_in_source(self):
        for extra,title in (('维护期按首批开放日计算。',''),
                            ('未见相反通知时才执行。',''),
                            ('','展期取决于开花记录'),
                            ('本馆所说的管制日是指有图像记录的日期。','')):
            with self.subTest(extra=extra,title=title),sandbox() as s:
                s.put('base',ROOT+'\n'+extra,**(dict(title=title) if title else {}))
                s.sync()
                key=s.approve()
                s.put('extra','松林美术社创作风景水彩。')
                s.sync()
                self.assertFalse(s.card(key)['valid'])
                self.assertNotIn('irrelevant',s.item(key)['next_actions'])

    def test_follow_parent_statements_and_conditions_not_just_leaf_wording(self):
        with sandbox() as s:
            s.put('base',ROOT)
            s.put('parent',SUBJECT+'常规服务时间表适用于北馆。')
            s.put('child',SUBJECT+'本批属于普通展板。')
            s.sync()
            standalone=s.approve()
            parent=s.approve('parent',topic='时段定义',scope='北馆',
                             statement='普通服务期取决于花期。',reason='按花期计算。')
            child=s.approve('child',topic='本次收件',branches=[[parent,'S1']])
            s.put('photo','走廊海报颜色换成蓝色。')
            s.sync()
            self.assertTrue(s.card(standalone)['valid'])
            self.assertFalse(s.card(parent)['valid'])
            self.assertFalse(s.card(child)['valid'])
            self.assertEqual(s.item(child)['changes'][-1]['signal'],'proof_condition')

    def test_manual_path_must_read_definitions_in_ancillary_text(self):
        with sandbox() as s:
            s.put('base',ROOT+'\n日常开馆以办公设备完好为前提。')
            s.sync()
            k=s.approve()
            s.put('clean','办公室更换了键盘。')
            s.sync()
            self.assertNotIn('irrelevant',s.item(k)['next_actions'])
            token=s.call('recheck',target=k)['token']
            with self.assertRaises(ValueError):
                s.call('recheck',target=k,reason='认为无关',reviewer=REVIEWER,token=token)

    def test_signed_exclusion_is_versioned_and_hidden_after_a_change(self):
        for route in ('resolve','recheck'):
            with self.subTest(route=route),sandbox() as s:
                k=s.start()
                s.put('office','办公室修理饮水机。')
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                ex=s.item(k)['exclusion']
                self.assertEqual(ex['target'],k)
                self.assertEqual(len(ex['editions']),1)
                self.assertIn('file_sha256',ex['editions'][0])
                self.assertEqual(ex['editions'][0]['clauses'],1)
                self.assertFalse(ex['authorizes_use'])
                if route=='resolve':
                    s.sign(s.action(k,'irrelevant','已核对只有饮水设备维护。'))
                else:
                    v=s.call('recheck',target=k)
                    self.assertEqual(v['review']['exclusion'],ex)
                    s.call('recheck',target=k,token=v['token'],reviewer=REVIEWER,
                           reason='已核对只有饮水设备维护。')
                self.assertTrue(s.card(k)['valid'])
                def last():
                    return s.call('trace',target=k)['items'][0]['historical']['reviews']
                review=last()[-1]
                self.assertEqual(review['exclusion']['comparison'],ex['comparison'])
                self.assertEqual(len(review['exclusion']['receipt_sha256']),64)
                s.put('office','办公室修理饮水机。全馆停止服务。')
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                self.assertNotIn('irrelevant',s.item(k)['next_actions'])
                self.assertNotIn('饮水设备维护',canonical(last()))
                self.assertNotIn(ex['comparison'],canonical(last()))
