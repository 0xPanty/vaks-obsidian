"""Compare a proposed change with the exact statement it cites."""
from unittest import TestCase

from lab.scenario42 import sandbox, as_day, CLAIM, REVIEWER, SUBJECT
from lab.rulings42 import CLOCK, QUANTITY
from tests.test_resolution42 import ALT, FINAL, conflict
from tests.test_revision42 import SETTLE, FIXED
from vaks.rule_binding import bind_rule
from vaks.workspace import Workspace


class SourceBinding(TestCase):
    def test_full_statements_in_two_public_groups(self):
        for group in (CLOCK,QUANTITY):
            with sandbox() as s:
                for i,case in enumerate(group['cases']):
                    body=(case['heading']+'\n' if case['heading'] else '')+case['quote']
                    s.put('doc'+str(i),body,**({'title':case['title']} if case['title'] else {}))
                s.sync()
                with Workspace.open(s.run,semantic='off') as ws:
                    for i,case in enumerate(group['cases']):
                        with self.subTest(topic=group['topic'],name=case['label']):
                            n=ws.snapshot.notes['doc'+str(i)]
                            line=n.front_end+(2 if case['heading'] else 1)
                            checked=bind_rule(n,n.anchor(line,line),dict(group,statement=group['new']),
                                              dict(group,statement=group['old']))
                            self.assertTrue(checked.required)
                            self.assertEqual(checked.allowed and checked.final,case['expected']=='replace')
                            self.assertFalse(checked.summary()['authority_verified'])

    def test_wrong_word_alone_cannot_become_a_correction(self):
        for sentence in (ALT.replace('普通展板','普通海报'),ALT.replace('收件','取件'),
                         ALT.replace('普通展板','临时展板'),ALT.replace('北馆','南馆'),
                         ALT.replace('十六点','十六点零一分'),ALT.replace('改为','尚未改为'),
                         ALT+'特邀客户在外。','配套办法另行通知。\n'+ALT,
                         ALT+'除外地参展者外。',ALT.replace('北馆','仅周五北馆')):
            with self.subTest(sentence=sentence),sandbox() as s:
                k=s.start()
                s.put('ruling',sentence)
                s.sync()
                line=2 if '\n' in sentence else 1
                with self.assertRaises(ValueError):
                    s.approve(s.ref('ruling',line),statement=FIXED,replaces=k)
                self.assertFalse(s.card(k)['valid'])

    def test_attribution_and_title_are_bound_until_commit(self):
        with sandbox() as s:
            k=conflict(s)
            s.put('ruling',FIXED,title=SUBJECT+'管理处正式决定')
            s.sync()
            view=s.call('preview',s.draft('ruling',replaces=k,statement=FIXED,settlement=SETTLE))
            check=view['resolution']['rule_checks']['S1']
            self.assertTrue(check['matched'] and check['title_used'])
            self.assertFalse(check['authority_verified'])
            s.put('ruling',FIXED,title='作废版本')
            s.sync()
            with self.assertRaises(ValueError):
                s.call('approve',decision=view['decision'],token=view['token'],reviewer=REVIEWER)
            with self.assertRaises(ValueError):
                s.approve('ruling',replaces=k,statement=FIXED,settlement=SETTLE)
            self.assertFalse(s.card(k)['valid'])

    def test_cannot_resubmit_new_value_without_a_changed_source(self):
        with sandbox() as s:
            k=s.start()
            with self.assertRaises(ValueError):
                s.approve('base',statement=FIXED,replaces=k)
            self.assertTrue(s.card(k)['valid'])
            self.assertEqual(s.ask()['knowledge']['statement'],CLAIM)

    def test_relative_date_is_bound_to_receipt_not_the_reviewer_clock(self):
        with sandbox('2026-12-29') as s:
            k=s.start(since='2026-12-01')
            s.put('ruling',FINAL.removesuffix('。')+'，自本周一开始。')
            s.sync()
            with as_day('2027-01-05'):
                with self.assertRaises(ValueError):
                    s.approve('ruling',statement=FIXED,since='2027-01-04',replaces=k)
                new=s.approve('ruling',statement=FIXED,since='2026-12-28',replaces=k)
                self.assertTrue(s.card(new)['valid'])

    def test_new_implicit_constraint_survives_a_remark_on_an_old_ruling(self):
        with sandbox() as s:
            k=conflict(s)
            s.put('ruling',FINAL)
            s.sync()
            b=s.approve('ruling',statement=FIXED,replaces=k,settlement=SETTLE)
            s.put('later','来件现在只收本区。')
            s.sync()
            uid=s.item(b)['changes'][0]['key']
            for changes in ({},{'change_notes':{uid:'仅为分拣备注。'}}):
                with self.assertRaises(ValueError):
                    s.approve('ruling',statement=FIXED,replaces=b,reason='补充说明。',**changes)
            self.assertFalse(s.card(b)['valid'])

    def test_exception_on_the_next_line_also_blocks_affected_shortcut(self):
        with sandbox() as s:
            k=s.start()
            s.put('ruling',FINAL+'\n临时展位可以另行收件。')
            s.sync()
            s.sign(s.action(k,'affected','接收时限变更。',citation=dict(doc_id='ruling',line=4)))
            with self.assertRaises(ValueError):
                s.approve('ruling',statement=FIXED,replaces=k)
            self.assertFalse(s.card(k)['valid'])
