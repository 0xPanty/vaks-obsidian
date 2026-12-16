"""Same authoritative sentence, retained wording and the original checks."""
from unittest import TestCase

from lab import verbatim42 as fixtures


class VerbatimAmendments(TestCase):
    def test_positive_same_file_title_or_issuer(self):
        fixtures.verify()
        for sample in fixtures.INPUT:
            if sample['group'] in ('header','quote','deferred','control'):
                with self.subTest(case=sample['label']):
                    result=fixtures.trial(sample)
                    self.assertTrue(result['signed'] and result['cited'])
                    if sample['group']!='control':
                        self.assertTrue(result['rule_checks']['S1']['exact_replacement'])
                        self.assertFalse(result['rule_checks']['S1']['authority_verified'])

    def test_negative_controls_and_observed_tradeoff(self):
        for sample in fixtures.INPUT+fixtures.STRESS:
            if sample['group'] in ('reject','prior','cost'):
                with self.subTest(case=sample['label']):
                    result=fixtures.trial(sample)
                    self.assertFalse(result['signed'] or result['displayed'])
                    self.assertIn(result['stage'],('preview','sign'))

    def test_ruling_paths_still_check_for_omissions_conflict_and_reposts(self):
        original=fixtures.W1
        for route in ('affected','conflict','calendar'):
            for label,options in [
                ('换窗口',dict(body=original.replace('东街','西街'))),
                ('原件还有一句例外',dict(body=original+'\n已有预约另行核实。')),
                ('无效草稿',dict(body=original,title='更正通知，未批准')),
                ('旧句换数字写法',dict(body=original,history=original.replace('十五点半','15:30'))),
                ('换成相反结论',dict(body=original.replace('在十五','并非在十五'))),
                ('同文件有两个时刻',dict(body=original+'\n'+original.replace('十五点半','十四点半'))),
            ]:
                with self.subTest(route=route,label=label):
                    sample=fixtures.case('reject',label,fixtures.W,route=route,**options)
                    result=fixtures.trial(sample)
                    self.assertFalse(result['signed'] or result['displayed'])

    def test_spelling_of_old_numbers_is_veto_only(self):
        from lab import edition42 as ed
        from vaks.rule_binding import quoted_value
        old=ed.run()
        self.assertEqual(old['scores']['prior_form'],dict(n=9,approved=0,cited=0))
        self.assertEqual(old['scores']['other_event'],dict(n=8,approved=6,cited=6))
        for g,source in ((fixtures.W,fixtures.W1.replace('十五点半','15.30')),
                         (fixtures.B,fixtures.B1.replace('两件','贰件'))):
            with self.subTest(source=source):
                self.assertIsNone(quoted_value(dict(g,statement=source)))
                candidate=fixtures.case('reject','不按旧文容错方式解释新证据',g,body=source)
                self.assertFalse(fixtures.trial(candidate)['signed'])

    def test_prior_quantity_each_signing_entry(self):
        for route in ('ordinary','conflict','affected','calendar'):
            for label,history,expected in [
                ('财务大写','芦湾客运站普通乘客托运行李不得超过贰件。',False),
                ('未重用旧值','',True),
                ('同一旧值','芦湾客运站普通乘客托运行李不得超过两件。',False)]:
                with self.subTest(route=route,history=label):
                    probe=fixtures.case('developer',label,fixtures.B,body=fixtures.B1,route=route,history=history)
                    result=fixtures.trial(probe)
                    self.assertEqual(result['signed'],expected)
                    self.assertEqual(result['cited'],expected)
