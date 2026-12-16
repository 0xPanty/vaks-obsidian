"""Only public, fictional developer inputs. Never inspect a production catalogue."""
import sqlite3
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from lab import arrival42 as arrival, attribution42 as attribution, onset42 as onset
from lab.scenario42 import sandbox, ROOT, SUBJECT, REVIEWER
from tests.test_resolution42 import ALT
from tests.test_revision42 import FIXED
from vaks.common import IntegrityError
from vaks import edition_history as archive
from vaks.neutrality import _unname, _album_title

REINSTATE='松湾展览社管理处确认恢复北馆普通展板十七点停止收件的原规定。'


class BeforeTheFirstReview(TestCase):
    def test_prior_catalogue_and_earlier_values_not_reissued(self):
        # All eighty interventions share one synthetic service. Counts are
        # regression targets, not estimates for a population of documents.
        scores=arrival.run()['scores']
        self.assertEqual((scores['valid']['n'],scores['valid']['cited']),(24,24))
        self.assertEqual((scores['cost']['n'],scores['cost']['cited']),(8,6))
        for label,n in (('stale',16),('prior',32)):
            self.assertEqual((scores[label]['n'],scores[label]['signed']),(n,0))

    def test_early_registration_late_review_and_change_since_onset(self):
        scores=onset.run()['scores']
        self.assertEqual(scores['valid'],dict(n=8,signed=8,cited=8))
        self.assertEqual(scores['risk'],dict(n=19,signed=0,cited=0))

    def test_a_scheduled_receipt_cannot_confirm_missing_history(self):
        row=onset.trial('prior_missing')
        self.assertIn('历史原件',row['error'])
        self.assertFalse(row['signed'])

    def test_signing_rereads_even_an_unchanged_archive_after_preview(self):
        for statement in (
            "DELETE FROM journal WHERE generation=1 AND doc_id='other'",
            "UPDATE snapshots SET created_at='bad' WHERE generation=1",
            "UPDATE snapshots SET fingerprint='other' WHERE generation=1",
            "UPDATE revision SET data=x'01' WHERE content_hash IN "
            "(SELECT content_hash FROM journal WHERE doc_id='other' AND generation=1)",
        ):
            with self.subTest(sql=statement),sandbox() as s:
                s.put('other','南路树木新增两棵。')
                s.sync()
                s.put('other','南路树木新增三棵。')
                key=s.start()
                s.put('news',ALT)
                s.sync()
                request=s.draft('news',replaces=key,statement=FIXED)
                view=s.call('preview',request)
                self.assertTrue(view['approval_check']['ready_for_signature'])
                before=s.call('status')['revision']
                # A single synthetic database inside this test's temporary partition.
                with closing(sqlite3.connect(s.run/'catalog.sqlite')) as db, db:
                    self.assertEqual(db.execute(statement).rowcount,1)
                with self.assertRaisesRegex(IntegrityError,'历史原件'):
                    s.call('approve',decision=view['decision'],token=view['token'],reviewer=REVIEWER)
                self.assertEqual(s.call('status')['revision'],before)
                self.assertFalse(s.card(key)['valid'])

    def test_corrupted_current_edition_also_fails_before_signing(self):
        for replacement in ("data=x'01'", "data=CAST(data || x'01' AS BLOB)", "bytes=bytes+1"):
            with self.subTest(change=replacement),sandbox() as s:
                key=s.start()
                s.put('news',ALT)
                s.sync()
                view=s.call('preview',s.draft('news',statement=FIXED,replaces=key))
                self.assertTrue(view['approval_check']['ready_for_signature'])
                with closing(sqlite3.connect(s.run/'catalog.sqlite')) as db, db:
                    cur=db.execute("UPDATE revision SET "+replacement+" WHERE content_hash IN "
                                   "(SELECT content_hash FROM journal WHERE doc_id='news')")
                    self.assertEqual(cur.rowcount,1)
                with self.assertRaisesRegex(IntegrityError,'当前原件'):
                    s.call('approve',decision=view['decision'],token=view['token'],reviewer=REVIEWER)

    def test_budgets_apply_to_amendments_not_search_and_sync(self):
        with sandbox() as s, patch.object(archive,'_inventory',wraps=archive._inventory) as scan:
            key=s.start()
            self.assertEqual(s.ask()['knowledge']['statement'],ROOT)
            s.put('news',ALT)
            s.sync()
            self.assertFalse(s.card(key)['valid'])
            self.assertEqual(scan.call_count,0)
            request=s.draft('news',replaces=key,statement=FIXED)
            for field in ('MAX_GENERATIONS','MAX_EDITS','MAX_BYTES'):
                with self.subTest(field=field),patch.object(archive,field,1):
                    with self.assertRaisesRegex(IntegrityError,'历史原件'):
                        s.call('preview',request)
            scan.reset_mock()
            view=s.call('preview',request)
            self.assertEqual(scan.call_count,1)
            s.call('approve',decision=view['decision'],token=view['token'],reviewer=REVIEWER)
            self.assertEqual(scan.call_count,2)
            self.assertEqual(s.ask()['knowledge']['statement'],FIXED)
            self.assertEqual(scan.call_count,2)

    def test_only_fresh_explicit_restoration_of_a_signed_ancestor(self):
        for earlier,body,ok in (
            ('',REINSTATE,True),
            ('',REINSTATE.replace('确认恢复','确认').replace('的原规定',''),False),
            (REINSTATE,REINSTATE,False),
            (REINSTATE.replace('十七点','17:00'),REINSTATE,False),
        ):
            with self.subTest(earlier=earlier,body=body),sandbox() as s:
                if earlier:
                    s.put('earlier',earlier)
                old=s.start()
                s.put('news',ALT)
                s.sync()
                part=s.approve('news',replaces=old,statement=FIXED)
                s.call('withdraw',target=part,reason='撤销此安排',revision=s.call('status')['revision'])
                s.put('reinstate',body)
                s.sync()
                if ok:
                    k=s.approve('base','reinstate',replaces=part,branches=[['S1','S2']])
                    self.assertEqual(s.ask()['knowledge']['id'],k)
                else:
                    with self.assertRaises(IntegrityError):
                        s.approve('base','reinstate',replaces=part,branches=[['S1','S2']])
                    self.assertFalse(s.ask()['knowledge'].get('statement'))
                self.assertFalse(s.card(old)['valid'])

    def test_unapproved_old_number_is_not_a_superseded_decision(self):
        with sandbox() as s:
            s.put('earlier',ROOT)
            s.put('base',FIXED)
            s.sync()
            old=s.approve('base',statement=FIXED)
            s.put('reinstate',REINSTATE)
            s.sync()
            with self.assertRaises(IntegrityError):
                s.approve('reinstate',replaces=old)


class IdentityAndActivities(TestCase):
    def test_no_filed_alias_can_erase_a_directive_or_control_the_grammar(self):
        result=attribution.run()
        m=result['scores']
        self.assertEqual((m['keep']['cited'],m['control']['cited']),(6,6))
        self.assertEqual((m['alias']['cited'],m['alias']['n']),(1,6))
        self.assertEqual(m['after']['cited'],1)
        self.assertEqual(m['post_exposed'],0)
        for tag in ('stop','unknown','guard'):
            self.assertEqual((m[tag]['automatic'],m[tag]['signed'],m[tag]['exposed']),(0,0,0))
        self.assertEqual(len(result['lookup']),10)

    def test_ambiguous_acronym_cannot_select_the_album_route(self):
        for owner,alias in [('关山艺馆','关馆'),('湖城关山馆','湖关馆'),
                            ('封城市西馆','封市馆'),('City Library Of Science Education Department','closed'),
                            ('北林艺术社','暂停发放'),('栖木影城','栖木影城停业')]:
            with self.subTest(owner=owner,alias=alias):
                scope=owner+'的会员'
                d=dict(subject=owner,aliases=[alias],scope=scope,statement=scope+'每次可以寄存三件物品。')
                text=alias+' 春游照片'
                self.assertEqual(_unname(text,d),text)
                self.assertFalse(_album_title(alias+'春游照片',d,d['statement']))

    def test_filing_title_short_label_does_not_extend_to_prose(self):
        for owner,short in [('白云艺术团','白艺团'),(SUBJECT,'松展社'),('青山文学社','青文社')]:
            with self.subTest(owner=owner):
                scope=owner+'的会员'
                d=dict(subject=owner,scope=scope,statement=scope+'每次可借两册。',aliases=[short])
                body=short+'的合影已装框。'
                self.assertEqual(_unname(body,d),body)
                self.assertTrue(_album_title(short+'年度摄影集',d,d['statement']))
                self.assertFalse(_album_title(short+'年度摄影集',d,'其他组织登记'))
                self.assertFalse(_album_title(short+'年度摄影集',dict(d,aliases=[]),d['statement']))
                self.assertFalse(_album_title(short+'只收两件年度摄影集',d,d['statement']))
