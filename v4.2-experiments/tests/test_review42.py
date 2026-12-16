"""Fictional counterexamples derived from the external logic review."""
import threading
from contextlib import ExitStack
from unittest import TestCase
from unittest.mock import patch

from lab.scenario42 import as_day,sandbox,REVIEWER,CLAIM,ROOT
from tests.test_resolution42 import conflict,temporary,END,ALT,NOTICE,FALLBACK,FINAL
from tests.test_revision42 import SETTLE,FIXED
from vaks.common import canonical
from vaks.indexing import index
from vaks.notebook import Book


class ReviewPaths(TestCase):
    def test_A_plus_decoy_never_resolves_affected_B(self):
        with sandbox() as s:
            k=s.start()
            s.put('B',ALT)
            s.sync()
            s.sign(s.action(k,'affected','时限不同。',citation=dict(doc_id='B',line=4)))
            s.put('extra','松湾展览社的工作人员培训改在礼堂。')
            s.sync()
            with self.assertRaises(ValueError):
                s.approve('base','extra',replaces=k)
            self.assertFalse(s.card(k)['valid'])

    def test_withdraw_cannot_launder_resolved_or_temporary_hold(self):
        for verdict in ('conflict','temporary','affected'):
            with self.subTest(verdict=verdict),sandbox() as s:
                k=s.start()
                if verdict=='temporary':
                    s.sign(temporary(s,k))
                else:
                    s.put('new',ALT)
                    s.sync()
                    s.sign(s.action(k,verdict,'需复核',citation=dict(doc_id='new',line=4)))
                s.call('withdraw',target=k,revision=s.call('status')['revision'],reason='撤回此判断')
                if verdict!='temporary':
                    with self.assertRaises(ValueError):
                        s.approve('new',replaces=k,statement=FIXED)
                with as_day(END):
                    self.assertFalse(s.card(k)['valid'])
                    self.assertNotIn('resume',s.item(k)['next_actions'])
                    with self.assertRaises(ValueError):
                        s.approve('base',replaces=k)

    def test_old_unquoted_ruling_is_not_new_by_edit_or_copy(self):
        for participant in ('base','other','third','copy'):
            with self.subTest(participant=participant),sandbox() as s:
                s.put('base',ROOT+'\n'+FINAL)
                s.put('third','登记页。\n'+FINAL)
                s.sync()
                k=s.approve()
                s.put('other',ALT+'\n'+FINAL)
                s.sync()
                s.sign(s.action(k,'conflict','缺新裁定。',citation=dict(doc_id='other',line=4)))
                s.put(participant,'改动文档脚注。\n'+FINAL.replace('，','，  ')+'\n补序。')
                s.sync()
                with self.assertRaises(ValueError):
                    s.approve(s.ref(participant,2),replaces=k,statement=FIXED,settlement=SETTLE)
                self.assertFalse(s.card(k)['valid'])

    def test_new_ruling_in_old_document_can_resolve(self):
        with sandbox() as s:
            k=conflict(s)
            s.put('new',ALT+'\n'+FINAL)
            s.sync()
            k2=s.approve(s.ref('new',2),replaces=k,statement=FIXED,settlement=SETTLE)
            self.assertTrue(s.card(k2)['valid'])

    def test_later_correction_cannot_be_covered_by_a_decoy_in_that_file(self):
        for cosmetic in (False,True):
            with self.subTest(cosmetic=cosmetic),sandbox() as s:
                k=conflict(s)
                s.put('rule',FINAL)
                s.sync()
                s.put('later','松湾展览社管理处更正，北馆普通展板收件截止改为十五点。\n松湾展览社新成立绘画小组。')
                s.sync()
                if cosmetic:
                    s.put('rule',FINAL+'\n调整排版。')
                    s.sync()
                with self.assertRaises(ValueError):
                    s.approve('rule',s.ref('later',2),statement=FIXED,settlement=SETTLE,replaces=k)
                self.assertFalse(s.card(k)['valid'])
                s.put('final','松湾展览社管理处复核后裁定，北馆普通展板收件仍以十六点为准。')
                s.sync()
                pv=s.call('preview',s.draft('final',replaces=k,statement=FIXED,settlement=SETTLE))
                notes={key:'已逐项核实本次最终裁定覆盖该时限争议。'
                       for key in pv['resolution']['additional_explanations_for']}
                current=s.approve('final',statement=FIXED,settlement=SETTLE,replaces=k,change_notes=notes)
                self.assertTrue(s.card(current)['valid'])

    def test_neighbor_exclusion_prevents_full_reinstatement(self):
        for extra in ('夜班另行通知。','夜班除外。','夜班暂按其他办法。','夜班仍按延时安排。'):
            with self.subTest(extra=extra),sandbox() as s:
                k=s.start()
                a=temporary(s,k,NOTICE+'\n'+FALLBACK+'\n'+extra)
                with self.assertRaises(ValueError):
                    s.sign(a)
                with as_day(END):
                    self.assertNotIn('resume',s.item(k)['next_actions'])

    def test_universal_notice_must_survive_each_legacy_entry(self):
        for path in ('recheck','resolve','approve'):
            with self.subTest(path=path),sandbox() as s:
                s.put('base','甲店排班依照旧办法。')
                s.sync()
                fields=dict(subject='甲店',topic='排班',scope='甲店',statement='甲店排班依照旧办法。',aliases=[])
                k=s.approve(**fields)
                s.put('all','全体门店排班改按新办法。')
                s.sync()
                change=s.item(k)['changes'][0]['key']
                with self.assertRaises(ValueError):
                    if path=='recheck':
                        view=s.call('recheck',target=k)
                        s.call('recheck',target=k,token=view['token'],reviewer=REVIEWER,reason='未写甲店')
                    elif path=='resolve':
                        s.sign(s.action(k,'irrelevant','没提甲店'))
                    else:
                        s.approve('base',replaces=k,**fields)
                self.assertFalse(s.card(k)['valid'])
                self.assertIn(change,[r['key'] for r in s.item(k)['changes']])

    def test_amendment_receipt_binds_all_intermediate_edits(self):
        with sandbox() as s:
            k=s.start()
            for note in ('松湾展览社的场务日程待核。','松湾展览社场务人员到岗。'):
                s.put('staff',note)
                s.sync()
            s.put('notice',ALT)
            s.sync()
            pv=s.call('preview',s.draft('notice',statement=FIXED,replaces=k))
            expected=[r['key'] for r in s.item(k)['changes'] if not r['screened_out']]
            self.assertEqual(pv['decision'].get('reviewed_changes'),expected)
            self.assertEqual(pv['resolution']['additional_explanations_for'],expected[:2])
            with self.assertRaises(ValueError):
                s.call('approve',decision=pv['decision'],token=pv['token'],reviewer=REVIEWER)
            extra={expected[0]:'先前只在核场务日程。',expected[1]:'到岗信息不涉及收件时限。'}
            pv=s.call('preview',pv['decision']|dict(change_notes=extra))
            self.assertFalse(pv['resolution']['required'])
            for replacement in ([],expected[1:],list(reversed(expected))):
                with self.assertRaises(ValueError):
                    s.call('approve',decision=pv['decision']|dict(reviewed_changes=replacement),
                           token=pv['token'],reviewer=REVIEWER)
            amended=s.call('approve',decision=pv['decision'],token=pv['token'],reviewer=REVIEWER)['card']['id']
            history=s.call('trace',target=amended)['items'][0]['historical']['reviews']
            self.assertEqual(history[0]['checked'],expected)

    def test_legacy_signoff_retains_the_reviewed_ids(self):
        with sandbox() as s:
            k=s.start()
            s.put('art','花圃组的金盏菊安排展出。')
            s.sync()
            expected=[r['key'] for r in s.item(k)['changes'] if not r['screened_out']]
            v=s.call('recheck',target=k)
            s.call('recheck',target=k,token=v['token'],reviewer=REVIEWER,reason='检查了花圃活动，范围无交集。')
            detail=s.call('trace',target=k)['items'][0]['historical']
            self.assertTrue(expected)
            self.assertEqual(detail['reviews'][-1]['checked'],expected)


class ReviewTransactions(TestCase):
    def setup_batch(self,s):
        k=s.start()
        b=s.approve(topic='本馆时限下游',statement='北馆这次的常规时限。')
        s.put('misc','无关的花圃活动安排。')
        s.sync()
        acts=[s.action(key,'irrelevant','核实为另一社团的活动。') for key in (k,b)]
        p=s.call('resolve',actions=acts)
        return k,b,p['revision'],dict(actions=acts,reviewer=REVIEWER,token=p['token'])

    def test_withdraw_before_apply_rejects_the_whole_batch(self):
        with sandbox() as s:
            k,b,seq,payload=self.setup_batch(s)
            root=s.call('trace',target=k)['items'][0]['historical']['evidence'][0]['leaf']
            s.call('withdraw',target=root,revision=seq,reason='重新核实后撤回依据。')
            with self.assertRaises(ValueError):
                s.call('resolve',payload)
            self.assertFalse(s.card(k)['valid'] or s.card(b)['valid'])
            self.assertEqual(s.call('status')['revision'],seq+1)

    def test_concurrent_withdraw_must_be_serialized(self):
        with sandbox() as s:
            k,b,seq,payload=self.setup_batch(s)
            original=Book._append
            started=threading.Event()
            outcome=[]
            def withdraw():
                started.set()
                try:
                    s.call('withdraw',target=k,revision=seq,reason='同时提出撤回。')
                except ValueError:
                    outcome.append('stale')
                else:
                    outcome.append('withdrawn')
            worker=threading.Thread(target=withdraw,daemon=True)
            def pause(book,op,**fields):
                event=original(book,op,**fields)
                if op=='recheck' and fields['id']==k:
                    worker.start()
                    self.assertTrue(started.wait(5))
                return event
            with patch.object(Book,'_append',pause):
                s.call('resolve',payload)
                worker.join(25)
            self.assertEqual(outcome,['stale'])
            self.assertTrue(s.card(k)['valid'] and s.card(b)['valid'])
            s.call('withdraw',target=k,revision=seq+2,reason='以当前版本重新申请撤回。')
            self.assertFalse(s.card(k)['valid'])

    def test_commit_against_changed_catalogue_or_day_rolls_back(self):
        for why in ('catalogue','midnight'):
            with self.subTest(reason=why),sandbox() as s:
                k,b,seq,payload=self.setup_batch(s)
                original=Book._append
                with ExitStack() as stack:
                    def intercept(book,op,**fields):
                        event=original(book,op,**fields)
                        if op=='recheck' and fields['id']==k:
                            if why=='midnight':
                                stack.enter_context(as_day('2026-12-30'))
                            else:
                                s.put('new',ALT)
                                index(s.notes,s.run,space=s.domain)
                        return event
                    with patch.object(Book,'_append',intercept),self.assertRaises(ValueError):
                        s.call('resolve',payload)
                if why=='catalogue':
                    s.sync()
                history=s.call('history')['history']
                self.assertFalse(any(r['op']=='recheck' for r in history[seq:]))
                self.assertFalse(s.card(k)['valid'] or s.card(b)['valid'])
