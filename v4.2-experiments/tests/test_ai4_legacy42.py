"""Registered facts and old review records must share the live access cut."""
from unittest import TestCase

from lab import ai4_plan as F
from lab.ai4_safety import opened,prepare,change,write
from lab.scenario42 import sandbox,as_day,QUESTION,ROOT,TOPIC,SUBJECT
from tests.test_ai4_guard42 import typed
from vaks.workspace import state


def record(s):
    # One explicitly synthetic legacy timeline record with a real anchor.
    with opened(s,write=True) as b:
        with state(s.run,b.snap,write=True) as (_,history):
            n=b.snap.notes['base']
            a=n.anchor(n.front_end+1,n.front_end+1)
            history.add([dict(id='t',domain=s.domain,subject=SUBJECT,field=TOPIC,
                              value='十七点',anchors=[a],status='confirmed',role='original',
                              valid_from='2026-12-01',recorded_at='2026-12-01')])
    s.sync()


class OldSurfaces(TestCase):
    def test_timeline_retraction_cannot_be_bypassed_with_known_on(self):
        with sandbox() as s:
            s.put('base',ROOT,project='展时')
            s.sync()
            record(s)
            k=s.approve('base')
            args=dict(domain=s.domain,subject=SUBJECT,field=TOPIC)
            with opened(s) as b:
                self.assertEqual(b.ws.invoke('timeline',args)['value'],'十七点')
                s.call('withdraw',target=s.card(k)['roots'][0],revision=s.call('status')['revision'],
                       reason='撤回该份原件。')
                for at in ({},dict(known_on='2026-12-29')):
                    answer=b.ws.invoke('timeline',dict(args,**at))
                    self.assertIsNone(answer['value'])
                    self.assertNotIn('十七点',str(answer))
                    self.assertEqual(answer['status'],'unavailable')

    def test_new_unlinked_change_is_an_obstacle_for_an_old_timeline_value(self):
        with sandbox() as s:
            s.put('base',ROOT,project='展时')
            s.sync()
            record(s)
            args=dict(domain=s.domain,subject=SUBJECT,field=TOPIC)
            for project,expected in [('分社','confirmed'),('展时','needs_source_check')]:
                s.put('late','统一取消收件。',project=project)
                s.sync()
                with opened(s) as b:
                    r=b.ws.invoke('timeline',args)
                    self.assertEqual(r['status'],expected)
                    if project=='展时':
                        self.assertNotIn('十七点',str(r))

    def test_after_withdrawal_alternative_source_may_be_navigated_without_old_prose(self):
        with sandbox() as s:
            s.put('base',ROOT)
            s.put('second','另一份记录说明北馆收件时间。')
            s.sync()
            k=s.approve('base','second',branches=[['S1'],['S2']],reason=F.TOKEN+'背景。')
            root=next(v['leaf'] for v in s.call('trace',target=k)['items'][0]
                      ['historical']['evidence'] if v['doc_id']=='second')
            self.assertIn(F.TOKEN,str(s.ask()))
            s.call('withdraw',target=root,revision=s.call('status')['revision'],reason='收回。')
            self.assertTrue(s.card(k)['valid'])
            self.assertIsNone(s.card(k)['subject'])
            answer=s.ask()
            self.assertIn(ROOT,str(answer))
            self.assertTrue(answer['knowledge']['prior_text_withheld'])
            for x in (answer,s.call('history'),s.call('status'),s.call('trace',target=k)):
                self.assertNotIn(F.TOKEN,str(x))
            with self.assertRaises(ValueError):
                s.approve('base',branches=[[k,'S1']],topic='衍生安排')

    def test_unrelated_mutation_does_not_erase_history_of_an_explicit_partition(self):
        with sandbox() as s:
            prepare(s,'restore','normal')
            with as_day('2026-12-30'):
                write(s,'desk',F.OTHER+'附手记。',project=F.CONTROL)
                s.sync()
                r=typed(s,known_on='2026-12-29',effective_on='2026-12-29')
                self.assertEqual(r['inspection']['result'],'allow')
                write(s,'door',F.CLOSED)
                s.sync()
                old=typed(s,known_on='2026-12-29',effective_on='2026-12-29')
                self.assertIn('history_gap',old['review']['gaps'])
                self.assertNotIn('draft',old)

    def test_unrelated_old_card_and_scope_move(self):
        for case in F.CASES:
            with sandbox() as s:
                prepare(s,case.name,'normal')
                k=s.approve('desk',subject='红漆坊',topic='取件点',scope=F.CONTROL,
                            aliases=[],statement='本轮取件点是柳桥。')
                change(s,case,'normal')
                self.assertTrue(s.card(k)['valid'])
                write(s,'shift','计划调整。',project=F.CONTROL)
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                write(s,'shift','计划调整。',project=F.TOPIC)
                s.sync()
                self.assertFalse(s.card(k)['valid'])

    def test_revoke_restore_cannot_revive_recalled_history_or_fact(self):
        with sandbox() as s:
            k=s.start()
            with opened(s) as b:
                self.assertIn(ROOT,str(s.call('trace',target=k)))
            s.put('base',ROOT,status='withdrawn')
            s.sync()
            s.put('base',ROOT)
            s.sync()
            self.assertFalse(s.call('trace',target=k)['items'])
            self.assertNotIn(SUBJECT,str(s.call('history')))
            self.assertFalse(s.card(k)['valid'])
