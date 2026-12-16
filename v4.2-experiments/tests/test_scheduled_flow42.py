"""Clock transitions after approval, on a fresh local development partition."""
from unittest import TestCase

from lab.scenario42 import sandbox, as_day, CLAIM, ROOT
from tests.test_resolution42 import temporary, END, NOTICE
from tests.test_revision42 import FIXED

START='2027-01-01'
RULING='松湾展览社管理处更正，北馆普通展板十六点停止收件。'


class CalendarWorkflow(TestCase):
    def test_approved_then_new_notice_until_first_effective_read(self):
        with sandbox() as s:
            k=s.start(since='2026-12-01')
            s.put('planned',RULING,valid_from=START)
            s.sync()
            self.assertTrue(s.card(k)['valid'])
            self.assertEqual(s.item(k)['changes'][0]['signal'],'future_notice')
            self.assertEqual(s.ask()['knowledge'].get('statement'),CLAIM)
            self.assertEqual(s.call('triage')['total'],0)
            with self.assertRaises(ValueError):
                s.approve('planned',replaces=k,statement=FIXED)
            with as_day(START):
                self.assertFalse(s.card(k)['valid'])
                self.assertNotIn('statement',s.ask()['knowledge'])
                self.assertNotIn('irrelevant',s.item(k)['next_actions'])
                corrected=s.approve('planned',replaces=k,since=START,statement=FIXED)
                self.assertTrue(s.card(corrected)['valid'])
                self.assertEqual(s.ask()['knowledge'].get('statement'),FIXED)
                self.assertFalse(s.card(k)['valid'])
                self.assertEqual(s.call('trace',target=k)['items'][0]['historical']['evidence'][0]['text'],ROOT)

    def test_never_defer_a_direct_edit_or_mixed_instruction(self):
        for name,extra in [('base',''),('planned','\n今日即日起凭卡寄存。'),('planned','另有条件。')]:
            with self.subTest(name=name,extra=extra),sandbox() as s:
                k=s.start()
                s.put(name,RULING+extra,valid_from=START)
                s.sync()
                self.assertFalse(s.card(k)['valid'])

    def test_earlier_hold_and_edit_or_deletion_cannot_disappear(self):
        for change in ('edit','delete','other','repeat'):
            with self.subTest(change=change),sandbox() as s:
                k=s.start()
                s.put('planned',RULING,valid_from=START)
                s.sync()
                self.assertTrue(s.card(k)['valid'])
                if change in ('delete','repeat'):
                    s.remove('planned')
                elif change=='other':
                    s.put('now','本次来件提前封箱。')
                else:
                    s.put('planned',RULING.replace('十六','十五'),valid_from=START)
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                if change=='repeat':
                    s.put('planned',RULING,valid_from=START)
                    s.sync()
                    self.assertFalse(s.card(k)['valid'])
                    self.assertNotEqual(s.item(k)['changes'][-1]['signal'],'future_notice')

    def test_mixed_receipt_and_date_only_controls_do_not_unlock(self):
        with sandbox() as s:
            k=s.start()
            s.put('planned',RULING,effective=START)
            s.put('instant','另须事先盖章。')
            s.sync()
            self.assertFalse(s.card(k)['valid'])
            self.assertNotIn('irrelevant',s.item(k)['next_actions'])
            with as_day(START):
                self.assertFalse(s.card(k)['valid'])
                with self.assertRaises(ValueError):
                    s.approve('planned',replaces=k,since=START,statement=FIXED)

    def test_explicit_original_clock_requires_a_new_signature(self):
        with sandbox() as s:
            k=s.start()
            s.sign(temporary(s,k,NOTICE+'\n到期后恢复原收件时限17:00。'))
            self.assertNotIn('resume',s.item(k)['next_actions'])
            with as_day(END):
                self.assertFalse(s.card(k)['valid'])
                s.sign(s.action(k,'resume','复查明确恢复的时限和全部原件。'))
                self.assertEqual(s.ask()['knowledge'].get('statement'),CLAIM)
        for text in ('到期后恢复原收件时限16:00。','到期后恢复原取件时限17:00。','到期后恢复原收件时限17:00。后续通知另核。'):
            with self.subTest(text=text),sandbox() as s:
                k=s.start()
                with self.assertRaises(ValueError):
                    s.sign(temporary(s,k,NOTICE+'\n'+text))


class QueueFreshness(TestCase):
    def test_moved_offset_cannot_masquerade_as_an_empty_queue(self):
        with sandbox() as s:
            s.start()
            s.approve(topic='本次收件时限')
            s.put('other','园艺课安排。')
            s.sync()
            first=s.call('triage',limit=1)
            self.assertEqual(first['next_offset'],1)
            k=first['items'][0]['target']
            stable=s.call('triage',offset=1,limit=1,queue_token=first['queue_token'])
            signed=s.sign(s.action(k,'irrelevant','课程不涉及收件。'))
            self.assertEqual(signed['processed'],[k])
            self.assertEqual(signed['refresh_queue'],{'offset':0,'total':1})
            with self.assertRaises(ValueError):
                s.call('triage',offset=1,queue_token=first['queue_token'])
            old=s.call('triage',offset=1)
            self.assertEqual((old['refresh_required'],old['next_offset'],old['total']),(True,0,1))
            current=s.call('triage',offset=old['next_offset'],limit=1)
            self.assertEqual(current['items'][0]['target'],stable['items'][0]['target'])
            with as_day('2026-12-30'),self.assertRaises(ValueError):
                s.call('triage',queue_token=current['queue_token'])
