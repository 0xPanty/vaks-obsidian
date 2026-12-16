"""No new date or endpoint may be inferred from a nearby time."""
from unittest import TestCase

from lab.scenario42 import sandbox, ROOT
from tests.test_revision42 import FIXED, SETTLE
from tests.test_resolution42 import conflict

AUTH='松湾展览社管理处更正，北馆普通展板'
CASES=(
    ('收件截止时间为下午四点。',True),
    ('的收件时限改到十六时整。',True),
    ('收件截止时间从十七点改为十六点。',True),
    ('收件时限由17:00调整至16:00。',True),
    ('收件截止时间由下午五时提前至下午四时。',True),
    ('从下午四点开始收件。',False),
    ('收件截止时间为上午四点。',False),
    ('收件截止时间为下午四点一分。',False),
    ('收件截止时间为下午四点半。',False),
    ('收件截止时间为下午十六点。',False),
    ('收件截止时间为凌晨四点。',False),
    ('收件截止时间为下午四点左右。',False),
    ('收件截止时间从十五点改为十六点。',False),
    ('收件截止时间从十六点改为十七点。',False),
    ('取件时限由17:00调整至16:00。',False),
    ('收件截止时间原计划从十七点改为十六点。',False),
    ('收件时限由17:00调整至16:00，但尚未批准。',False),
    ('收件时限由17:00延后至16:00。',False),
    ('收件时限由17:00调整至16:00，周日延长一小时。',False),
)


class ClockChanges(TestCase):
    def test_ordinary_and_conflict_both_verify_an_exact_transition(self):
        for extra in (False,True):
            for text,success in CASES:
                with self.subTest(text=text,formal=extra),sandbox() as s:
                    old=conflict(s) if extra else s.start()
                    s.put('answer',AUTH+text)
                    s.sync()
                    action=dict(replaces=old,statement=FIXED)
                    if extra:
                        action['settlement']=SETTLE
                    if not success:
                        with self.assertRaises(ValueError):
                            s.approve('answer',**action)
                        self.assertNotIn('statement',s.ask()['knowledge'])
                    else:
                        new=s.approve('answer',**action)
                        self.assertTrue(s.card(new)['valid'])
                        response=s.ask()
                        self.assertEqual(response['knowledge']['statement'],FIXED)
                        self.assertEqual([h['text'] for h in response['hits']
                                          if h['origin']=='reviewed_evidence'],[AUTH+text])
                    self.assertFalse(s.card(old)['valid'])

    def test_backwards_direction_cannot_hide_behind_an_action(self):
        for text in ['收件截止时间推迟至十六点。','收件时限提前至十八点。']:
            with self.subTest(text=text),sandbox() as s:
                k=s.start()
                s.put('ruling',AUTH+text)
                s.sync()
                with self.assertRaises(ValueError):
                    s.approve('ruling',replaces=k,statement=ROOT.replace('十七',text[-4:-2]))
