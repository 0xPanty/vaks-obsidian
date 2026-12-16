"""Policy and calendar must agree, with original material still protected."""
from unittest import TestCase

from lab.scenario42 import sandbox, as_day, REVIEWER, ROOT, CLAIM
from tests.test_resolution42 import ALT,temporary,END
from tests.test_revision42 import FIXED
from vaks.common import canonical


class CalendarAndAccess(TestCase):
    def test_preloaded_correction_can_actually_be_used_after_it_starts(self):
        with sandbox('2026-12-31') as s:
            s.put('planned','松湾展览社管理处更正，北馆普通展板十六点停止收件。',valid_from='2027-01-01')
            k=s.start(since='2026-12-01')
            with self.assertRaises(ValueError):
                s.approve('planned',statement=FIXED,replaces=k)
            with as_day('2027-01-01'):
                self.assertFalse(s.card(k)['valid'])
                for mismatch in (dict(),dict(since='2026-12-31'),
                                 dict(since='2027-01-01',statement=CLAIM)):
                    with self.subTest(mismatch=mismatch),self.assertRaises(ValueError):
                        s.approve('planned',**(dict(statement=FIXED,replaces=k)|mismatch))
                with self.assertRaises(ValueError):
                    s.approve('planned','base',branches=[['S1'],['S2']],statement=FIXED,
                              replaces=k,since='2027-01-01')
                latest=s.approve('planned',statement=FIXED,replaces=k,since='2027-01-01')
                self.assertTrue(s.card(latest)['valid'])
                self.assertFalse(s.card(k)['valid'])
                self.assertEqual(s.ask()['knowledge']['statement'],FIXED)
                self.assertFalse(s.call('trace',target=latest,known_on='2026-12-31')['items'])
                self.assertEqual(s.call('trace',target=latest,effective_on='2026-12-31')
                                 ['items'][0]['date_check'],'outside')

    def test_earlier_schedule_cannot_resolve_a_later_conflict(self):
        with sandbox() as s:
            s.put('planned','松湾展览社管理处更正，北馆普通展板十六点停止收件。',valid_from='2027-01-01')
            k=s.start()
            s.put('later','松湾展览社北馆普通展板收件时间改为十五点。')
            s.sync()
            s.sign(s.action(k,'conflict','新旧时限冲突。',citation=dict(doc_id='later',line=4)))
            with as_day('2027-01-01'):
                with self.assertRaises(ValueError):
                    s.approve('planned',statement=FIXED,replaces=k,since='2027-01-01',
                              settlement=dict(evidence=1,grounds='早期的预告。'))
                self.assertFalse(s.card(k)['valid'])

    def test_basic_week_and_extended_iso_match_source_policy(self):
        for value in ('20270101','2026-W53-5','2027-01-01'):
            with self.subTest(value=value),sandbox() as s:
                s.put('future',ALT,valid_from=value)
                k=s.start()
                self.assertTrue(s.card(k)['valid'])
                with as_day('2027-01-01'):
                    self.assertFalse(s.card(k)['valid'])
                    self.assertNotIn('statement',s.ask()['knowledge'])
                    row=s.call('triage')['changes'][0]
                    self.assertEqual((row['boundary'],row['day']),('start','2027-01-01'))
                    self.assertIn('十六点',canonical(row['changes']))
                    self.assertNotIn('irrelevant',s.item(k)['next_actions'])

    def test_new_year_alone_never_supplies_a_new_rule(self):
        with sandbox() as s:
            k=s.start()
            with as_day('2027-01-01'):
                self.assertTrue(s.card(k)['valid'])
                self.assertEqual(s.ask()['knowledge']['statement'],CLAIM)
                self.assertEqual(s.call('triage')['items'],[])

    def test_expired_boundaries_only_offer_history(self):
        with sandbox() as s:
            k=s.start()
            s.sign(temporary(s,k))
            with as_day(END):
                row=s.call('triage')['changes'][-1]
                self.assertEqual(row['boundary'],'end')
                self.assertEqual(row['source_status'],'expired')
                self.assertIn('仅供核对历史',row['note'])
                self.assertFalse(s.card(k)['valid'])

    def test_same_domain_unrelated_schedule_is_rechecked(self):
        with sandbox() as s:
            s.put('outside','石桥图书社借书须登记会员证。',valid_from='2027-01-01')
            k=s.start()
            with as_day('2027-01-01'):
                self.assertFalse(s.card(k)['valid'])
                change=s.item(k)['changes'][0]
                sign=s.action(k,'irrelevant','已核为另一个单位的借阅规定。')
                s.sign(sign)
                self.assertTrue(s.card(k)['valid'])
                view=s.call('trace',target=k)['items'][0]['historical']['reviews']
                self.assertEqual(view[-1]['checked'],[change['key']])

    def test_separate_domain_schedule_cannot_block_or_disclose(self):
        with sandbox() as s:
            s.put('elsewhere','另一个馆预约信息。',domain='其他域',valid_from='2027-01-01')
            k=s.start()
            with as_day('2027-01-01'):
                self.assertTrue(s.card(k)['valid'])
                self.assertNotIn('elsewhere',canonical(s.call('triage',targets=[k])))

    def test_multiple_named_documents_all_require_a_citation(self):
        with sandbox() as s:
            k=s.start()
            s.put('food','松湾展览社厨房正在清点餐具。')
            s.put('clean','松湾展览社正在统计清洁用品。')
            s.sync()
            one=dict(doc_id='food',line=4)
            act=s.action(k,'irrelevant','厨房和保洁的清点与展板收件无关。',citation=one)
            for extra in (None,[],[one]):
                with self.subTest(extra=extra),self.assertRaises(ValueError):
                    s.sign(act|dict(additional_citations=extra))
            act.update(additional_citations=[dict(doc_id='clean',line=4)])
            pre=s.call('resolve',actions=[act])
            self.assertEqual(pre['additional_quotes'][k][0]['text'],'松湾展览社正在统计清洁用品。')
            s.sign(act)
            self.assertTrue(s.card(k)['valid'])
            s.remove('clean')
            s.sync()
            reviews=s.call('trace',target=k)['items'][0]['historical']['reviews']
            self.assertNotIn('厨房和保洁',canonical(reviews))

    def test_different_clock_without_change_verb_cannot_be_waived(self):
        with sandbox() as s:
            k=s.start()
            s.put('schedule','松湾展览社北馆普通展板的收件时间是十六点。')
            s.sync()
            with self.assertRaises(ValueError):
                s.sign(s.action(k,'irrelevant','未提过更正',citation=dict(doc_id='schedule',line=4)))
            self.assertFalse(s.card(k)['valid'])

    def test_date_notice_as_draft_never_displays_raw_sentence(self):
        with sandbox() as s:
            s.put('draft','本批只接受甲馆专递。',status='draft',valid_from='2027-01-01')
            k=s.start()
            with as_day('2027-01-01'):
                self.assertNotIn('专递',canonical(s.call('triage',targets=[k])))
