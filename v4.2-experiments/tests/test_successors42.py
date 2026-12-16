"""A later edit cannot discard the grounds that made an amendment permissible."""
from unittest import TestCase

from lab.scenario42 import sandbox,CLAIM,ROOT
from tests.test_revision42 import SETTLE,FIXED
from tests.test_resolution42 import conflict,temporary,ALT,FINAL,FALLBACK,NOTICE
from vaks.common import canonical


def settled(s):
    k=conflict(s)
    s.put('ruling',FINAL)
    s.sync()
    return s.approve('ruling',statement=FIXED,replaces=k,settlement=SETTLE)


class Successors(TestCase):
    def test_cannot_drop_the_ruling_at_the_next_edit(self):
        with sandbox() as s:
            b=settled(s)
            for sources,kw in [(('base',),{}),(('ruling',),{}),
                               (('ruling','base'),dict(branches=[['S1'],['S2']],statement=FIXED)),
                               (('ruling',),dict(scope='所有场馆的所有展板',statement=FIXED))]:
                with self.subTest(sources=sources,kw=kw),self.assertRaises(ValueError):
                    s.approve(*sources,replaces=b,**kw)
            self.assertTrue(s.card(b)['valid'])

    def test_annotations_may_change_but_ruling_remains_mandatory(self):
        with sandbox() as s:
            b=settled(s)
            for i in range(3):
                b=s.approve('ruling',replaces=b,statement=FIXED,reason='核过完整证明。'+str(i))
            self.assertTrue(s.card(b)['valid'])
            with self.assertRaises(ValueError):
                s.approve('base',replaces=b)
            s.put('issued','松湾展览社管理处确认恢复北馆普通展板十七点停止收件的原规定。')
            s.sync()
            c=s.approve('issued',replaces=b)
            self.assertTrue(s.card(c)['valid'])

    def test_retained_ruling_does_not_replace_the_other_required_evidence(self):
        with sandbox() as s:
            k=conflict(s)
            s.put('ruling',FINAL)
            s.put('scope','本次记录中的普通展板属于常规收件批次。')
            s.sync()
            b=s.approve('ruling','scope',statement=FIXED,replaces=k,settlement=SETTLE)
            with self.assertRaises(ValueError):
                s.approve('ruling',statement=FIXED,replaces=b,reason='仅补充注解。')
            c=s.approve('ruling','scope',statement=FIXED,replaces=b,reason='保留同一份完整证明。')
            self.assertTrue(s.card(c)['valid'])

    def test_prefixed_old_ruling_is_still_the_old_sentence(self):
        with sandbox() as s:
            s.put('base',ROOT+'\n'+FINAL)
            s.sync()
            k=s.approve()
            s.put('n',ALT)
            s.sync()
            s.sign(s.action(k,'conflict','两份说法矛盾。',citation=dict(doc_id='n',line=4)))
            s.put('prefix','新一期简报。'+'\n'+'本周公告 '+FINAL)
            s.sync()
            with self.assertRaises(ValueError):
                s.approve(s.ref('prefix',2),statement=FIXED,replaces=k,settlement=SETTLE)

    def test_withdrawal_survives_replacement_for_history(self):
        with sandbox() as s:
            a=s.start()
            b=s.approve(topic='下游',branches=[['S1',a]])
            rev=s.call('status')['revision']
            s.call('withdraw',target=a,revision=rev,reason='不再允许查阅')
            s.put('new','松湾展览社管理处确认恢复北馆普通展板十七点停止收件的原规定。')
            s.sync()
            c=s.approve('new',replaces=a)
            self.assertTrue(s.card(c)['valid'])
            for k in (a,b):
                with self.subTest(key=k):
                    self.assertFalse(s.call('trace',target=k,known_revision=rev)['items'])
                    self.assertIsNone(s.item(k)['decision'])
                    self.assertFalse(s.card(k)['valid'])

    def test_simple_correction_wrong_hour_and_decoy_line(self):
        for offset in (1,2):
            with self.subTest(offset=offset),sandbox() as s:
                key=s.start()
                s.put('notice',ALT+'\n松湾展览社的绿植养护由花圃组负责。')
                s.sync()
                with self.assertRaises(ValueError):
                    s.approve(s.ref('notice',offset),replaces=key)
                self.assertFalse(s.card(key)['valid'])
                valid=s.approve('notice',statement=FIXED,replaces=key)
                self.assertTrue(s.card(valid)['valid'])
                with self.assertRaises(ValueError):
                    s.approve('base',replaces=valid)

    def test_affected_replacement_cannot_misquote_the_number(self):
        with sandbox() as s:
            key=s.start()
            s.put('n',ALT)
            s.sync()
            s.sign(s.action(key,'affected','同时限不同数值。',citation=dict(doc_id='n',line=4)))
            with self.assertRaises(ValueError):
                s.approve('n',replaces=key)
            b=s.approve('n',replaces=key,statement=FIXED)
            self.assertTrue(s.card(b)['valid'])

    def test_wrong_place_cohort_and_nonaffirmative_rulings(self):
        for t in (FINAL.replace('北馆','南馆'),FINAL.replace('普通','特殊'),
                  FINAL.replace('裁定','考虑'),FINAL.replace('裁定','建议'),
                  FINAL.replace('以十六点为准','不按十六点收件'),
                  FINAL.replace('裁定','未决定是否'),FINAL.replace('裁定','讨论是否裁定')):
            with self.subTest(text=t),sandbox() as s:
                k=conflict(s)
                s.put('ruling',t)
                s.sync()
                with self.assertRaises(ValueError):
                    s.approve('ruling',statement=FIXED,replaces=k,settlement=SETTLE)

    def test_unrelated_or_compound_fallback_rejected(self):
        for text in ['松湾展览社的厨房在节庆期间供应晚饭。', NOTICE.replace('北馆','南馆'),
                     '松湾展览社的北馆普通展板收件截止为十六点。',NOTICE+'\n'+FALLBACK+'\n北馆日后只收特邀展板。']:
            with self.subTest(text=text),sandbox() as s:
                key=s.start()
                a=temporary(s,key,text+'\n'+FALLBACK)
                with self.assertRaises(ValueError):
                    s.sign(a)

    def test_missing_named_notice_not_masked_by_unrelated_notice(self):
        with sandbox() as s:
            k=s.start()
            s.put('one','松湾展览社厨房重新粉刷墙面。')
            s.put('two','松湾展览社普通展板入馆需要预约。')
            s.sync()
            a=s.action(k,'irrelevant','厨房无关',citation=dict(doc_id='one',line=4))
            with self.assertRaises(ValueError):
                s.sign(a)
            self.assertFalse(s.card(k)['valid'])

    def test_draft_paths_not_disclosed_in_old_preview(self):
        with sandbox() as s:
            k=s.start()
            s.put('drafttitle','松湾展览社内部讨论。',status='draft')
            s.sync()
            self.assertNotIn('drafttitle.md',canonical(s.call('recheck',target=k)))
            self.assertNotIn('drafttitle.md',canonical(s.call('preview',s.draft(replaces=k))))
