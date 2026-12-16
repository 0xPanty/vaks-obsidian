"""Fictional counterexamples. These are developer checks, not acceptance inputs."""
from unittest import TestCase
from unittest.mock import patch
from copy import deepcopy

from lab.scenario42 import sandbox, as_day, ROOT, SUBJECT, CLAIM, REVIEWER
from vaks.common import canonical

NOTICE='松湾展览社的北馆普通展板节庆期间延长收件到十七点半。'
FALLBACK='节后仍按原办法执行。'
END='2027-01-02'
ALT='松湾展览社通知，北馆普通展板收件截止改为十六点。'
FINAL='松湾展览社管理处裁定，北馆普通展板收件以十六点为准。'


def temporary(s, key, text=NOTICE+'\n'+FALLBACK, end=END):
    s.put('temp',text,valid_to=end)
    s.sync()
    return s.action(key,'temporary','已核对适用批次和恢复原办法的明文。',
                    citation=dict(doc_id='temp',line=5), fallback=dict(doc_id='temp',line=6), until=end)


def conflict(s):
    k=s.start()
    s.put('new',ALT)
    s.sync()
    a=s.action(k,'conflict','同一批次两种时限，缺正式裁定。',citation=dict(doc_id='new',line=4))
    s.sign(a)
    return k


class Expiry(TestCase):
    def test_end_exclusive_requires_fresh_signature(self):
        with sandbox() as s:
            k=s.start()
            action=temporary(s,k)
            preview=s.call('resolve',actions=[action])
            self.assertEqual(preview['fallbacks'][k]['text'],FALLBACK)
            s.sign(action)
            self.assertFalse(s.card(k)['valid'])
            with as_day('2027-01-01'):
                self.assertEqual(s.item(k)['temporary_state'],'active')
                with self.assertRaises(ValueError):
                    s.sign(s.action(k,'resume','提前恢复'))
            with as_day(END):
                self.assertFalse(s.card(k)['valid'])
                self.assertNotIn('statement',s.ask()['knowledge'])
                self.assertEqual(s.item(k)['temporary_state'],'expired_review_required')
                with self.assertRaises(ValueError):
                    s.call('recheck',target=k)
                s.sign(s.action(k,'resume','已核实原件未变，期满恢复普通时限。'))
                self.assertTrue(s.card(k)['valid'])
                self.assertEqual(s.ask()['knowledge'].get('statement'),CLAIM)
                self.assertEqual(s.call('history')['history'][-1]['verdict'],'resume')
                with self.assertRaises(ValueError):
                    s.sign(s.action(k,'resume','不能重复'))

    def test_no_effect_from_waiting_or_sync(self):
        with sandbox() as s:
            k=s.start()
            s.sign(temporary(s,k))
            with as_day('2027-04-01'):
                for _ in range(2):
                    self.assertFalse(s.sync()['cards'][0]['valid'])
                self.assertNotIn('statement',s.ask()['knowledge'])
                self.assertIn('resume',s.item(k)['next_actions'])

    def test_file_deletion_and_restore_of_identical_bytes_never_clear(self):
        with sandbox() as s:
            key=s.start()
            s.sign(temporary(s,key))
            s.remove('temp')
            s.sync()
            self.assertFalse(s.card(key)['valid'])
            s.put('temp',NOTICE+'\n'+FALLBACK,valid_to=END)
            s.sync()
            with as_day(END):
                self.assertEqual(s.item(key)['temporary_state'],'changed')
                with self.assertRaises(ValueError):
                    s.sign(s.action(key,'resume','重新加入的文件不能带回旧判断'))
                self.assertFalse(s.card(key)['valid'])

    def test_new_notice_while_waiting(self):
        with sandbox() as s:
            k=s.start()
            s.sign(temporary(s,k))
            s.put('new',ALT)
            s.sync()
            with as_day(END):
                self.assertNotIn('resume',s.item(k)['next_actions'])
                self.assertFalse(s.card(k)['valid'])

    def test_old_basis_expired_before_exception_ends(self):
        with sandbox() as s:
            k=s.start(until='2027-01-01')
            s.sign(temporary(s,k))
            with as_day(END):
                self.assertNotIn('resume',s.item(k)['next_actions'])
                self.assertEqual(s.item(k)['unavailable'],'expired')

    def test_ambiguous_or_permanent_changes_not_temporary(self):
        for tail in ['原办法另行公布。','原时限永久废止。节后仍按原办法。','节后不恢复原安排。',
                     '节后仍按原办法。后续以补充件为准。','本批改送南馆。节后仍按原办法。',
                     '新通知取代原办法。','暂定，具体情况待定。','原办法另行公布。节后仍按原办法。']:
            with self.subTest(tail), sandbox() as s:
                key=s.start()
                a=temporary(s,key,NOTICE+'\n'+tail)
                with self.assertRaises(ValueError):
                    s.sign(a)
                self.assertFalse(s.card(key)['valid'])

    def test_explicit_return_and_correct_bound_required(self):
        with sandbox() as s:
            k=s.start()
            a=temporary(s,k)
            for change in [dict(until='2027-01-01'),dict(fallback=dict(doc_id='base',line=4)),
                           dict(fallback=dict(doc_id='temp',line=5)),dict(citation=dict(doc_id='temp',line=2))]:
                with self.subTest(change), self.assertRaises(ValueError):
                    s.sign(a|change)
            a.pop('fallback')
            with self.assertRaises(ValueError):
                s.sign(a)

    def test_mixed_notices_require_explicit_resolution(self):
        with sandbox() as s:
            k=s.start()
            s.put('urgent',ALT)
            a=temporary(s,k)
            with self.assertRaises(ValueError):
                s.sign(a)

    def test_clock_changes_without_new_sync(self):
        with sandbox() as s:
            s.put('next',ALT,valid_from='2027-01-01')
            k=s.start()
            self.assertTrue(s.card(k)['valid'])
            with as_day('2027-01-01'):
                self.assertFalse(s.card(k)['valid'])
                self.assertEqual(s.item(k)['state'],'calendar_boundary')
                self.assertNotIn('statement',s.ask()['knowledge'])
                self.assertEqual(s.call('triage')['changes'][0]['op'],'date')

    def test_expiry_and_recheck_preview_cross_midnight(self):
        with sandbox() as s:
            k=s.start()
            a=temporary(s,k)
            preview=s.call('resolve',actions=[a])
            with as_day('2026-12-30'):
                with self.assertRaises(ValueError):
                    s.call('resolve',actions=[a],token=preview['token'],reviewer=REVIEWER)
                self.assertFalse(s.card(k)['valid'])

    def test_rewind_before_signed_day_fails(self):
        with sandbox() as s:
            k=s.start()
            s.sign(temporary(s,k))
            with as_day(END):
                s.sign(s.action(k,'resume','到期后重新核实常规时限和原件。'))
            with self.assertRaises(ValueError):
                s.card(k)


class Conflict(TestCase):
    def test_later_is_not_automatically_better(self):
        with sandbox() as s:
            key=conflict(s)
            for i in range(2):
                s.put('repeat'+str(i),ALT)
                s.sync()
            self.assertEqual(s.card(key)['reason'],'conflict')
            self.assertFalse(s.card(key)['valid'])
            with self.assertRaises(ValueError):
                s.call('recheck',target=key)
            with self.assertRaises(ValueError):
                s.sign(s.action(key,'irrelevant','按最新版本决定'))
            with self.assertRaises(ValueError):
                s.approve('repeat1',replaces=key,settlement={'evidence':1,'grounds':'以转载数量为准。'})
            self.assertNotIn('statement',s.ask()['knowledge'])

    def test_blank_clarification_not_enough(self):
        with sandbox() as s:
            key=conflict(s)
            s.put('extra','松湾展览社澄清旧事。')
            s.sync()
            with self.assertRaises(ValueError):
                s.approve('extra',replaces=key,settlement=dict(evidence=1,grounds='有新说明'))
            self.assertFalse(s.card(key)['valid'])

    def test_resolution_requires_new_anchor_and_each_branch(self):
        with sandbox() as s:
            key=conflict(s)
            s.put('rule',FINAL)
            s.sync()
            fields=dict(statement='松湾展览社北馆普通展板收件截止为十六点。',replaces=key,
                        reason='同一批展板已获管理处正式裁定。')
            settlement=dict(evidence=1,grounds='核对发布方职责和批次，裁定明确覆盖本项。')
            with self.assertRaises(ValueError):
                s.approve('rule',**fields)
            with self.assertRaises(ValueError):
                s.approve('rule','base',**fields,settlement=settlement,branches=[['S1'],['S2']])
            k2=s.approve('rule',**fields,settlement=settlement)
            self.assertTrue(s.card(k2)['valid'])
            self.assertEqual(s.card(key)['reason'],'replaced')
            s.remove('rule')
            s.sync()
            self.assertFalse(s.card(key)['valid'] or s.card(k2)['valid'])

    def test_delete_disputed_file_does_not_end_conflict(self):
        with sandbox() as s:
            k=conflict(s)
            s.remove('new')
            s.sync()
            self.assertEqual(s.card(k)['reason'],'conflict')
            with self.assertRaises(ValueError):
                s.approve(replaces=k)

    def test_withdrawn_new_does_not_revive_old(self):
        with sandbox() as s:
            k=s.start()
            s.put('new',ALT)
            s.sync()
            amended=s.approve('new',statement='松湾展览社北馆普通展板收件截止改为十六点。',replaces=k)
            s.call('withdraw',target=amended,revision=s.call('status')['revision'],reason='撤销临时安排')
            self.assertEqual(s.card(k)['reason'],'replaced')
            self.assertEqual(s.card(amended)['reason'],'withdrawn')
            self.assertNotIn('statement',s.ask()['knowledge'])
            with self.assertRaises(ValueError):
                s.call('recheck',target=k)

    def test_recheck_must_not_skip_a_named_reversal(self):
        with sandbox() as s:
            k=s.start()
            s.put('new',ALT)
            s.sync()
            for _ in range(2):
                packet=s.call('recheck',target=k)
                self.assertTrue(packet['review']['blockers'])
                with self.assertRaises(ValueError):
                    s.call('recheck',target=k,token=packet['token'],reviewer=REVIEWER,reason='不看了')
                self.assertFalse(s.card(k)['valid'])
                s.remove('new') if (s.notes/'new.md').exists() else None
                s.sync()

    def test_unresolved_never_clears_itself(self):
        with sandbox() as s:
            k=s.start()
            s.put('memo','展板公告待核。')
            s.sync()
            s.sign(s.action(k,'uncertain','缺少正式原件。'))
            s.sync()
            self.assertEqual(s.card(k)['reason'],'uncertain')
            self.assertEqual(s.item(k)['recorded_reason'],'缺少正式原件。')
            self.assertFalse(s.card(k)['valid'])


class ReviewQueue(TestCase):
    def test_common_notice_one_view_independent_actions(self):
        with sandbox() as s:
            a=s.start()
            b=s.approve(topic='第二项')
            s.put('note','灯光社团场刊修改配色。')
            s.sync()
            queue=s.call('triage')
            self.assertEqual((queue['total'],queue['comparisons'],queue['distinct_changes']),(2,2,1))
            tick=queue['items'][0]['first_held_at']
            s.sign(s.action(a,'irrelevant','只变动了场刊配色。'),s.action(b,'uncertain','仍需核对第二项的适用关系。'))
            self.assertTrue(s.card(a)['valid'])
            self.assertFalse(s.card(b)['valid'])
            self.assertEqual(s.item(b)['first_held_at'],tick)

    def test_duplicate_stale_partial_or_changed_opinion_cannot_sign(self):
        with sandbox() as s:
            a=s.start()
            b=s.approve(topic='第二项')
            s.put('note','场刊配色安排。')
            s.sync()
            x=s.action(a,'irrelevant','仅为场刊校对')
            y=s.action(b,'irrelevant','仅为场刊校对')
            for bad in [[x,x],[x,y|dict(checked=[])] , [x|dict(reason='')]]:
                with self.subTest(bad),self.assertRaises(ValueError):
                    s.call('resolve',actions=bad)
            v=s.call('resolve',actions=[x,y])
            for changed in [[y,x],[x],[x,y|dict(reason='另一条意见')]]:
                with self.subTest(changed), self.assertRaises(ValueError):
                    s.call('resolve',actions=changed,reviewer=REVIEWER,token=v['token'])
            s.put('note','场刊配色安排改为深色。')
            s.sync()
            with self.assertRaises(ValueError):
                s.call('resolve',actions=[x,y],reviewer=REVIEWER,token=v['token'])
            self.assertFalse(s.card(a)['valid'] or s.card(b)['valid'])

    def test_atomic_rollback_on_runtime_failure(self):
        from vaks.notebook import Book
        with sandbox() as s:
            a=s.start()
            b=s.approve(topic='第二项')
            s.put('note','园艺课安排。')
            s.sync()
            acts=[s.action(x,'irrelevant','另一个社团的课程。') for x in (a,b)]
            v=s.call('resolve',actions=acts)
            original=Book._append
            def broken(book, op, **kw):
                if kw.get('id')==b:
                    raise RuntimeError('模拟第二笔签署中断')
                return original(book,op,**kw)
            with patch.object(Book,'_append',broken), self.assertRaises(RuntimeError):
                s.call('resolve',actions=acts,reviewer=REVIEWER,token=v['token'])
            self.assertFalse(s.card(a)['valid'] or s.card(b)['valid'])
            self.assertEqual(s.call('status')['revision'],v['revision'])

    def test_middle_changes_kept_even_if_final_text_matches(self):
        with sandbox() as s:
            k=s.start()
            time=None
            for day, text in [('2026-12-29','北馆展板，红色背景。'),('2026-12-30','北馆展板，必须预约。'),
                              ('2026-12-31','北馆展板，红色背景。')]:
                with as_day(day):
                    s.put('note',text)
                    s.sync()
                    first=s.item(k)['first_held_at']
                    if time is None:
                        time=first
                    self.assertEqual(first,time)
            with as_day('2026-12-31'):
                view=s.call('triage')
                self.assertEqual(view['distinct_changes'],3)
                diff=view['changes'][1]['changes'][0]
                self.assertEqual(diff['before'][0]['text'],'红色背景。')
                self.assertEqual(diff['after'][0]['text'],'必须预约。')
                self.assertEqual(diff['after'][0]['line'],4)
                self.assertEqual(diff['after'][0]['signal'],'rule_hint')
                self.assertEqual([r['is_latest'] for r in view['changes']],[False,False,True])
                self.assertFalse(s.card(k)['valid'])

    def test_undisplayed_draft_not_exposed(self):
        with sandbox() as s:
            s.start()
            s.put('draft','%%未公开事项%%\n松湾展览社必须预约。')
            s.sync()
            q=s.call('triage')
            self.assertNotIn('未公开事项',canonical(q))
            self.assertFalse(q['changes'][0]['complete'])

    def test_three_levels_must_recheck_parents_first(self):
        with sandbox() as s:
            a=s.start()
            b=s.approve(topic='第二项',branches=[[a,'S1']])
            c=s.approve(topic='第三项',branches=[[b,'S1']])
            s.put('note','花艺社茶会。')
            s.sync()
            self.assertFalse(any(s.card(k)['valid'] for k in (a,b,c)))
            with self.assertRaises(ValueError):
                s.sign(s.action(c,'irrelevant','先恢复末项'))
            for key in (a,b,c):
                s.sign(s.action(key,'irrelevant','另一个社团的茶会。'))
                self.assertTrue(s.card(key)['valid'])

    def test_pagination(self):
        with sandbox() as s:
            s.start()
            s.approve(topic='第二项')
            s.put('note','场务后续安排。')
            s.sync()
            a=s.call('triage',limit=1)
            b=s.call('triage',offset=1)
            self.assertEqual(a['remaining'],1)
            self.assertNotEqual(a['items'][0]['target'],b['items'][0]['target'])
            with self.assertRaises(ValueError):
                s.call('triage',offset=True)

    def test_gap_in_sync_cannot_be_hidden_by_deletion(self):
        with sandbox() as s:
            key=s.start()
            s.put('new',ALT)
            with patch('vaks.association.discover',side_effect=RuntimeError('中断')), self.assertRaises(RuntimeError):
                s.sync(defer=False)
            s.remove('new')
            s.sync()
            self.assertEqual(s.card(key)['reason'],'interrupted_sync')
            self.assertFalse(s.card(key)['valid'])
            self.assertEqual(s.call('triage')['changes'][0]['op'],'gap')
