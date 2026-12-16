"""No services or sleeps. Interleave actual sync, approval and trial writes."""
from contextlib import contextmanager
from unittest import TestCase
import json

from lab import ai4_plan as F
from lab.ai4_review import inspect
from lab.ai4_safety import Meter, opened, prepare, propose, write
from lab.scenario42 import sandbox, as_day, QUESTION, ROOT
from tests.test_ai4_guard42 import typed
from vaks.ai3 import run
from vaks.ideas42 import Experiment
from vaks.initiative42 import NO_AUTHORITY
from vaks.trail42 import remember
from vaks.discovery42 import discover


@contextmanager
def experiment(s):
    with opened(s,write=True) as b:
        yield Experiment(b,enabled=True)


def start(s,case='reason'):
    report=prepare(s,case,'normal')[0]['report']
    with experiment(s) as xp:
        first=xp.prepare(inspect,project=F.TOPIC,report=report)
        assert first['status']=='prepared'
        return xp.commit(first['ticket']),report


def advance(s,saved):
    with experiment(s) as xp:
        prepared=xp.prepare(inspect,chain=saved['chain'],parent=saved['version'])
        return xp.commit(prepared['ticket']) if prepared.get('ticket') else prepared


class Views(TestCase):
    def test_three_versions_reasons_then_outcome_with_live_anchors(self):
        with sandbox() as s:
            one,report=start(s)
            self.assertEqual(one['status'],'saved')
            with opened(s) as b:
                with self.assertRaises(ValueError):
                    Experiment(b)
                xp=Experiment(b,enabled=True)
                repeat=xp.prepare(self.fail,project=F.TOPIC,report=report)
                self.assertEqual(repeat['status'],'unchanged')
                self.assertEqual(repeat['cost']['calls'],0)
            write(s,'open',F.BACK)
            s.sync()
            with experiment(s) as xp:
                self.assertTrue(xp.history(one['chain'])['needs_review'])
            two=advance(s,one)
            write(s,'proof',F.YES,supersedes='list')
            s.sync()
            three=advance(s,two)
            self.assertTrue(two['changed'] and three['changed'])
            with experiment(s) as xp:
                h=xp.history(one['chain'])
                self.assertEqual(json.loads(xp.export(one['chain'])),h)
                self.assertFalse(h['needs_review'])
                items=h['items']
                self.assertEqual([v['result'] for v in items],['pending','pending','allow'])
                self.assertEqual([v['parent'] for v in items],[None,one['version'],two['version']])
                self.assertEqual([v['gaps'] for v in items],[['凭证','开放'],['凭证'],[]])
                self.assertIn('闭门',str(items[0]['proof']))
                self.assertNotIn('闭门',str(items[1]['proof']))
                self.assertIn('恢复开放',str(items[1]['proof']))
                self.assertTrue(all(items[1]['delta'][field] for field in ('added','kept','retired')))
                self.assertIn('risk',items[0]['proposal'])
                self.assertTrue(all(not i[k] for i in items for k in NO_AUTHORITY))
                for v in items:
                    for r in v['proof'].values():
                        doc=s.notes/(r['anchor']['relative_path'])
                        self.assertIn(r['quote'],doc.read_text())
            self.assertFalse(s.call('status')['cards'])
            self.assertNotIn('活动计划与票务附页',str(s.call('history')))
            with opened(s) as b:
                meter=Meter(inspect)
                x=run(b,dict(operation='ask',question=F.ASK,scope=dict(project=F.TOPIC),inspect=True),meter)
                self.assertEqual(x['inspection']['result'],'allow')
                self.assertNotIn('活动计划与票务附页',str(meter.ins))

    def test_identical_pins_opposite_interpretations_remain_distinct(self):
        with sandbox() as s:
            one,report=start(s)
            with experiment(s) as xp:
                b=xp.book
                second=discover(b,report['revision'],lambda p:dict(propose(p),idea='二者都不适用于票务判定。'))
                self.assertEqual(remember(b,report),remember(b,second))
                p=xp.prepare(inspect,report=second,project=F.TOPIC)
                self.assertEqual(p['status'],'prepared')
                two=xp.commit(p['ticket'])
                self.assertNotEqual(one['chain'],two['chain'])
                self.assertIn('都不适用',xp.export(two['chain']))
                self.assertNotIn('都不适用',xp.export(one['chain']))

    def test_exposure_is_larger_than_proof_and_acl_beats_history(self):
        with sandbox() as s:
            one,report=start(s,'restore')
            with experiment(s) as xp:
                v=xp.history(one['chain'])['items'][0]
                self.assertGreater(v['inputs_read'],len(v['proof']))
                self.assertNotIn('desk',str(v['proof']))
            # Unrelated arithmetic edit, though the source was exposed during discovery.
            write(s,'desk',F.OTHER+'副本有三张。',project=F.CONTROL)
            s.sync()
            self.assertEqual(advance(s,one)['status'],'unchanged')
            with experiment(s) as xp:
                self.assertEqual(len(xp.history(one['chain'])['items']),1)
            # Access withdrawal hides even the paraphrase with no cited desk anchor.
            write(s,'desk',F.OTHER,project=F.CONTROL,status='withdrawn')
            s.sync()
            for restore in (False,True):
                if restore:
                    write(s,'desk',F.OTHER,project=F.CONTROL)
                    s.sync()
                with experiment(s) as xp:
                    self.assertEqual(xp.history(one['chain'])['items'],[])
                    self.assertNotIn('票务附页',xp.export(one['chain']))
                    self.assertEqual(xp.prepare(self.fail,chain=one['chain'],
                                                parent=one['version'])['status'],'unavailable')
                self.assertEqual(typed(s)['inspection']['result'],'allow')

    def test_direct_access_revoke_before_return_and_delete_restore(self):
        with sandbox() as s:
            one,_=start(s,'access')
            with experiment(s) as xp:
                self.assertIn(F.TOKEN,xp.export(one['chain']))
                s.remove('list')
                s.sync()
                self.assertNotIn(F.TOKEN,xp.export(one['chain']))
            for restore in (False,True):
                if restore:
                    write(s,'list',F.YES+F.TOKEN+'。',title=F.TITLE)
                    s.sync()
                with experiment(s) as xp:
                    self.assertEqual(xp.history(one['chain'])['items'],[])
                    self.assertNotIn(F.TOKEN,xp.export(one['chain']))
                now=typed(s)
                self.assertEqual(now['inspection']['result'],'allow' if restore else 'pending')
                if not restore:
                    self.assertNotIn(F.TOKEN,str(now))

    def test_commit_compares_parent_and_generation_under_writer_lock(self):
        with sandbox() as s:
            report=prepare(s,'restore','normal')[0]['report']
            with experiment(s) as a,experiment(s) as b:
                first=a.prepare(inspect,report=report,project=F.TOPIC)
                stale=b.prepare(inspect,report=report,project=F.TOPIC)
                saved=a.commit(first['ticket'])
                self.assertEqual(b.commit(stale['ticket'])['status'],'unavailable')
                self.assertEqual(a.commit(first['ticket'])['status'],'unavailable')
                self.assertEqual(len(b.history(saved['chain'])['items']),1)
            write(s,'extra',F.LIMIT)
            s.sync()
            with experiment(s) as xp:
                p=xp.prepare(inspect,chain=saved['chain'],parent=saved['version'])
                self.assertEqual(p['status'],'prepared')
                s.remove('list')
                s.sync()
                write(s,'list',F.YES)
                s.sync()
                self.assertEqual(xp.commit(p['ticket'])['status'],'unavailable')
            with experiment(s) as xp:
                h=xp.history(saved['chain'])
                self.assertEqual(h['omitted'],1)
                self.assertFalse(h['items'])

    def test_old_read_transaction_cannot_sign_its_own_freshness(self):
        with sandbox() as s:
            target=s.start()
            with opened(s) as book:
                with self.assertRaises(ValueError):
                    with book._access():
                        before=book.seq
                        s.call('withdraw',target=target,revision=before,reason='停止复用。')
                        # The same connection still sees the old snapshot.
                        seen=book.db.execute('SELECT MAX(seq) FROM events').fetchone()[0]
                        self.assertEqual(seen,before)

    def test_book_withdrawal_covers_workspace_receipt_cache_flow_and_history(self):
        with sandbox() as s:
            target=s.start()
            with opened(s,write=True) as b:
                ws=b.ws
                result=ws.invoke('search',dict(question=QUESTION,domain=s.domain,method='fast'))
                receipt=result['packet_id']
                self.assertIn(ROOT,str(ws.desk.get(receipt)))
                with b._access():
                    source=next(iter(b.leaves))
                    rev=b.seq
                s.call('withdraw',target=source,revision=rev,reason='撤回依据。')
                for command in ('expand','card','check'):
                    with self.subTest(command=command), self.assertRaises(ValueError):
                        ws.invoke(command,dict(packet_id=receipt,ref='S1'))
                with self.assertRaises(ValueError):
                    ws.desk.get(receipt)
                visible=ws.invoke('search',dict(question=QUESTION,domain=s.domain,method='fast'))
                self.assertNotIn(ROOT,str(visible))
                self.assertNotIn(ROOT,str(run(b,dict(operation='find',question=QUESTION),self.fail)))
            self.assertNotIn(ROOT,str(s.ask()))
            self.assertNotIn(ROOT,str(s.call('history')))
            self.assertNotIn(ROOT,str(s.call('trace',target=target)))

    def test_expiry_is_not_permission_revocation(self):
        with sandbox() as s:
            write(s,'timed',F.OPEN,valid_to='2026-12-30')
            write(s,'rule',F.RULE)
            write(s,'list',F.YES)
            s.sync()
            self.assertEqual(typed(s)['inspection']['result'],'allow')
            with as_day('2026-12-30'):
                self.assertEqual(typed(s)['inspection']['result'],'pending')
                old=typed(s,effective_on='2026-12-29',known_on='2026-12-29')
                self.assertEqual(old['inspection']['result'],'allow')
