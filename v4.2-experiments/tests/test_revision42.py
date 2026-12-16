"""Regressions for developer counterexamples, kept separately from initial checks."""
from unittest import TestCase

from lab.scenario42 import sandbox, SUBJECT, ROOT
from tests.test_resolution42 import conflict, temporary, ALT, FINAL

FIXED='松湾展览社的北馆普通展板在十六点停止收件。'
SETTLE={'evidence':1,'grounds':'核了同一批次的管理处裁定。'}


class Resubmission(TestCase):
    def test_changed_title_does_not_start_a_second_truth(self):
        with sandbox() as s:
            key=conflict(s)
            for topic in ('北馆 收件时间','北馆收件时间。','北馆交件时间'):
                with self.subTest(topic),self.assertRaises(ValueError):
                    s.approve(topic=topic)
            self.assertFalse(s.card(key)['valid'])

    def test_alias_does_not_bypass_a_conflict(self):
        with sandbox() as s:
            k=conflict(s)
            s.put('extra','松展社的北馆普通展板在十七点停止收件。')
            s.sync()
            with self.assertRaises(ValueError):
                s.approve('extra',subject='松展社',aliases=[])
            self.assertFalse(s.card(k)['valid'])

    def test_missing_evidence_cannot_be_relabelled_irrelevant(self):
        with sandbox() as s:
            k=s.start()
            s.put('hold','松湾展览社北馆普通展板需另附收件表。')
            s.sync()
            s.sign(s.action(k,'uncertain','缺明细'))
            with self.assertRaises(ValueError):
                s.sign(s.action(k,'irrelevant','不补新件',citation=dict(doc_id='hold',line=4)))
            self.assertFalse(s.card(k)['valid'])

    def test_retired_grandparent_cannot_justify_new_approval(self):
        with sandbox() as s:
            k=s.start()
            s.put('news',ALT)
            s.sync()
            b=s.approve('news',replaces=k,statement=FIXED)
            s.call('withdraw',target=b,reason='撤销此安排',revision=s.call('status')['revision'])
            with self.assertRaises(ValueError):
                s.approve('base',replaces=b)
            self.assertFalse(s.card(k)['valid'] or s.card(b)['valid'])

    def test_suffix_does_not_turn_copy_into_a_ruling(self):
        with sandbox() as s:
            k=conflict(s)
            s.put('copy',ALT+'（转载）')
            s.sync()
            with self.assertRaises(ValueError):
                s.approve('copy',statement=FIXED,replaces=k,settlement=SETTLE)

    def test_unrelated_decoy_in_an_alternative_branch(self):
        with sandbox() as s:
            k=s.start()
            s.sign(temporary(s,k))
            s.put('extra','松湾展览社年报由秘书保存。')
            s.sync()
            with self.assertRaises(ValueError):
                s.approve('base','extra',branches=[['S1'],['S2']],replaces=k)

    def test_unrelated_decoy_in_a_joint_branch(self):
        with sandbox() as s:
            k=s.start()
            s.sign(temporary(s,k))
            s.put('extra','松湾展览社年报由秘书保存。')
            s.sync()
            with self.assertRaises(ValueError):
                s.approve('base','extra',branches=[['S1','S2']],replaces=k)

    def test_negated_ruling_or_unrelated_target(self):
        for text in ('松湾展览社尚未裁定北馆收件时限。','松湾展览社管理处裁定，北馆花卉养护日改为明天。',
                     '松湾展览社管理处裁定，北馆普通展板收件以十五点为准。'):
            with self.subTest(text),sandbox() as s:
                k=conflict(s)
                s.put('newer',text)
                s.sync()
                with self.assertRaises(ValueError):
                    s.approve('newer',statement=FIXED,replaces=k,settlement=SETTLE)

    def test_true_reinstatement_has_fresh_support(self):
        with sandbox() as s:
            k=s.start()
            s.put('news',ALT)
            s.sync()
            b=s.approve('news',replaces=k,statement=FIXED)
            s.call('withdraw',target=b,reason='撤销此安排',revision=s.call('status')['revision'])
            s.put('reinstate','松湾展览社管理处确认恢复北馆普通展板十七点停止收件的原规定。')
            s.sync()
            c=s.approve('base','reinstate',branches=[['S1','S2']],replaces=b)
            self.assertTrue(s.card(c)['valid'])
            self.assertFalse(s.card(k)['valid'])
