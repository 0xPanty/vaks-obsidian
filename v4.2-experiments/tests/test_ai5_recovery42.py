"""Unscored regressions discovered while replaying the development record."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from lab.ai4_safety import opened,sandbox
from lab.ai5_run import FORMAT,CHECK
from lab.scenario42 import as_day
from tests.test_ai5_work42 import G,P,put,proof,Reader,response,explore,status,control
from tests.test_ai5_folio42 import collect
from vaks import session42 as ledger
from vaks.common import open_db,canonical,digest
from vaks.learning import hash_text


class InterruptedAdapter(Reader):
    """Stand-in receipts exercise the recovery contract, never the live meter."""
    signature = 'offline-test'
    contract = dict(client='fixture-reader',model='local-test',effort='fixture',tier='fixture')
    def route(self,label):
        return hash_text(['test',label,self.contract])

    def __call__(self,label,data):
        result = super().__call__(label,data)
        if label!='select1' or len(self.log)>1:
            return result
        sent,answer = canonical(data),canonical(result)
        w = dict(status='complete',submitted=True,terminal_status='completed',truncation='no_signal',
                 project='test',slot=label,contract=self.contract,input=sent,
                 input_sha=digest(sent),echo_sha=digest(sent),input_bytes=len(sent.encode()),
                 output=answer,output_sha=digest(answer),output_bytes=len(answer.encode()),
                 elapsed_ms=1,tools_used=[],previous_turns=0,roots=[],instructions=[],environments=[],
                 provider='offline-test',verified_model='local-test',verified_effort='fixture',
                 verified_tier='fixture',sandbox=dict(type='readOnly',networkAccess=False),
                 thread_sha=hash_text(['thread',label]),turn_sha=hash_text(['turn',label]),
                 usage=dict(totalTokens=9,inputTokens=7,outputTokens=2))
        self.receipt = ledger.Reply(result,'replay',hash_text(w),w['output_bytes'],usage=w['usage'],wire=w)
        raise RuntimeError('模拟调用取得回执后、本地记录前中断')


class RecoveryChecks(TestCase):
    def test_recovery_rechecks_the_effective_channel_and_prior_turns(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            reader = InterruptedAdapter()
            with self.assertRaises(RuntimeError):
                explore(s,reader)
            reply = reader.receipt
            attested = reply.wire
            ticket = dict(route=reader.route('select1'),request=attested['input_sha'],
                          input_bytes=attested['input_bytes'])
            for delta in (dict(verified_model='other'),dict(verified_effort='other'),
                          dict(verified_tier='other'),dict(sandbox={'type':'readOnly','networkAccess':True}),
                          dict(roots=['x']),dict(instructions=['x']),dict(environments=['x']),
                          dict(turn_sha=''),dict(thread_sha='')):
                wire = dict(attested,**delta)
                with self.subTest(delta=delta),self.assertRaises(ValueError):
                    ledger._attest(replace(reply,wire=wire,receipt=hash_text(wire)),ticket,[])
            for k in ('thread_sha','turn_sha'):
                prior = dict(op='return',receipt='other',**{k:attested[k]})
                with self.subTest(prior=k),self.assertRaises(ValueError):
                    ledger._attest(reply,ticket,[prior])

    def test_supplemented_receipt_preserves_source_usage_without_new_calls(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            reader = InterruptedAdapter()
            with self.assertRaises(RuntimeError):
                explore(s,reader)
            with opened(s,write=True) as b:
                ledger.reconcile(b,G,reader.receipt,experimental=True)
            money = status(s)['project']
            self.assertEqual(money['settled_from_receipt'],1)
            self.assertEqual(money['settled_usage']['totalTokens'],9)
            self.assertIsNone(money['settled_usage']['cachedInputTokens'])
            self.assertIsNone(money['fresh_usage']['totalTokens'])
            self.assertIsNone(money['amount'])
            self.assertEqual((money['fresh'],money['replay'],money['calls']),(0,1,1))

    def test_empty_or_scheduled_range_is_not_declared_already_read(self):
        with sandbox() as s:
            put(s,'a','周四开放。',project='其他')
            s.sync()
            self.assertEqual(explore(s)['status'],'empty')
            put(s,'b','周五开放。',valid_from='2026-12-30')
            s.sync()
            trial = explore(s)
            self.assertEqual((trial['status'],trial['cost']['calls']),('scheduled',0))
            with as_day('2026-12-30'):
                self.assertEqual(explore(s)['status'],'no_yield')
                self.assertEqual(explore(s)['status'],'covered')

    def test_unverified_transport_cannot_supply_a_paid_result(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            with self.assertRaisesRegex(ValueError,'回执'):
                explore(s,lambda *_:ledger.Reply({},'fresh','trust-me',2))
            self.assertEqual(status(s)['project']['unresolved'],1)
            self.assertEqual(status(s)['project']['fresh'],0)
            self.assertIsNone(status(s)['project']['fresh_usage']['totalTokens'])

    def test_only_a_matching_terminal_receipt_can_resolve_the_commit_gap(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            r = InterruptedAdapter()
            with self.assertRaises(RuntimeError):
                explore(s,r)
            self.assertEqual(explore(s,r)['status'],'unconfirmed')
            for change in (dict(status='sent'),dict(slot='other'),dict(echo_sha='unknown'),
                           dict(previous_turns=1),dict(output_bytes=1),dict(tools_used=['x'])):
                w = dict(r.receipt.wire,**change)
                altered = replace(r.receipt,wire=w,receipt=hash_text(w))
                with self.subTest(change=change),opened(s,write=True) as b,self.assertRaises(ValueError):
                    ledger.reconcile(b,G,altered,experimental=True)
            with opened(s,write=True) as b,self.assertRaises(ValueError):
                ledger.reconcile(b,replace(G,purpose='method'),r.receipt,experimental=True)
            with opened(s,write=True) as b:
                result = ledger.reconcile(b,G,r.receipt,experimental=True)
                self.assertEqual((result['status'],result['fresh_calls']),('restored',0))
                with self.assertRaises(ValueError):
                    ledger.reconcile(b,G,r.receipt,experimental=True)
            step = explore(s,r)
            self.assertEqual([entry[0] for entry in r.log],['select1','propose'])
            self.assertEqual((step['project']['calls'],step['project']['recovered']),(2,1))
            self.assertEqual(step['project']['replay'],1)

    def test_recovery_after_permission_change_accounts_without_restoring_cache(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            r = InterruptedAdapter()
            with self.assertRaises(RuntimeError):
                explore(s,r)
            put(s,'a','周四开放。',status='withdrawn')
            s.sync()
            with opened(s,write=True) as b:
                result = ledger.reconcile(b,G,r.receipt,experimental=True)
                self.assertEqual(result['status'],'accounted_only')
                with b._access():
                    self.assertIsNone(b.db.execute(
                        "SELECT 1 FROM sqlite_master WHERE name='ai5_replies'").fetchone())
            self.assertEqual(explore(s,r)['cost']['calls'],0)
            self.assertFalse(status(s)['views'])
            self.assertEqual((status(s)['project']['calls'],len(r.log)),(1,1))

    def test_transient_replacement_between_manual_reads_never_revives_old_edition(self):
        for prior in (False,True):
            with self.subTest(index=prior),sandbox() as s:
                put(s,'a','山门周四开放。')
                s.sync()
                if prior:
                    collect(s,G,persist=True)
                put(s,'b','新办法另定。',supersedes='a')
                s.sync()
                self.assertEqual([r.page.text for r in collect(s,G).sheets],['新办法另定。'])
                s.remove('b')
                s.sync()
                self.assertEqual(collect(s,G,persist=True).sheets,())
                self.assertEqual(collect(s,G).sheets,())
                self.assertFalse(explore(s)['cost']['calls'])

    def test_removed_future_draft_and_unauthorized_replacements_do_not_grant_veto(self):
        for meta in [dict(valid_from='2026-12-30'),dict(status='draft'),dict(type='script'),
                     dict(project='外地'),dict(kind='summary')]:
            with self.subTest(meta=meta),sandbox() as s:
                put(s,'a','山门周四开放。')
                put(s,'b','此项暂不能决定。',supersedes='a',**meta)
                s.sync()
                s.remove('b')
                s.sync()
                with as_day('2027-01-03'):
                    self.assertEqual([r.page.text for r in collect(s,G).sheets],['山门周四开放。'])

    def test_new_direction_not_consumed_by_reading_unrelated_material(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            put(s,'b','纸盒一件。')
            s.sync()
            q = dict(issue='周四核实',check='核查开门时段。',basis=[proof()])
            explore(s,Reader(response(leads=[q])))
            self.assertEqual(status(s)['directions'],1)
            r = explore(s,Reader(choose=lambda d:['r2'] if not d['originals'] else []))
            self.assertEqual((r['status'],r['pursued']),('incomplete',0))
            self.assertEqual(status(s)['directions'],1)
            self.assertEqual(explore(s)['cost']['calls'],0)

    def test_cancel_closes_unfinished_ticket_and_preserves_paid_costs(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            with patch('vaks.ai5._commit',side_effect=RuntimeError),self.assertRaises(RuntimeError):
                explore(s)
            self.assertEqual(status(s)['unfinished'],1)
            self.assertEqual(control(s,'cancel')['jobs'],1)
            self.assertEqual(status(s)['unfinished'],0)
            self.assertEqual(control(s,'cancel')['jobs'],0)
            control(s,'resume')
            self.assertEqual(explore(s)['status'],'cancelled')
            self.assertEqual(status(s)['project']['calls'],2)

    def test_project_limit_includes_last_host_instructions(self):
        class Adapter(Reader):
            def prepare(self,label,data):
                return dict(data,field_check=FORMAT+CHECK)
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            r = Adapter()
            with self.assertRaisesRegex(ValueError,'总预算'):
                explore(s,r,policy=replace(P,input_bytes=1100))
            self.assertFalse(r.log)

    def test_retired_reply_cache_is_dropped_even_when_no_documents_remain(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            with patch('vaks.ai5._commit',side_effect=RuntimeError), self.assertRaises(RuntimeError):
                explore(s)
            put(s,'a','周四开放。',status='withdrawn')
            s.sync()
            self.assertFalse(explore(s)['cost']['calls'])
            with opened(s) as b,b._access():
                self.assertEqual(b.db.execute('SELECT COUNT(*) FROM ai5_replies').fetchone()[0],0)
            self.assertEqual(status(s)['project']['calls'],2)

    def test_missing_recovery_cache_does_not_make_a_new_submission(self):
        with sandbox() as s:
            put(s,'a','周四开放。')
            s.sync()
            with patch('vaks.ai5._commit',side_effect=RuntimeError),self.assertRaises(RuntimeError):
                explore(s)
            with opened(s) as b:
                path = b.path
            db = open_db(path)
            try:
                db.execute('DELETE FROM ai5_replies')
                db.commit()
            finally:
                db.close()
            r = Reader()
            with self.assertRaisesRegex(ValueError,'缺失'):
                explore(s,r)
            self.assertFalse(r.log)
            self.assertEqual(status(s)['project']['calls'],2)
