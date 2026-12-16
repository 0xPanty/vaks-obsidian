"""Same-time originals may be evidence. Other drafts, withdrawn and old text may not."""
from unittest import TestCase

from lab.scenario42 import ROOT, sandbox
from tests.test_initiative42 import combine
from tests.test_reader42 import turn
from tests.test_reader_boundaries42 import revoke
from vaks.initiative42 import Inquiry, PROFILE
from vaks.notebook import Book
from vaks.workspace import Workspace

PLAN = '星河社计划周六参观陶艺馆。'
RULE = '陶艺馆周末只接待有效预约的社团。'
A = '星河社在陶艺馆本周六下午的参观预约已成功。'
B = '陶艺馆因设备检修，本周六全部参观预约取消，包含星河社此前成功的预约。'


def setup(s, extra=0):
    s.put('plan', PLAN)
    s.put('rule', RULE)
    for i in range(extra):
        s.put(f'old{i}', f'图书角的第{i}组今天归还了图书。')
    s.sync()


def start(s, event, doc='a'):
    args = dict(doc_id=doc, revision=event['revision'])
    return args, s.call('inquire', args)


class Originals(TestCase):
    def test_reverse_orders_and_single_batch(self):
        for order in [('ab',), ('ba',), ('a', 'b'), ('b', 'a')]:
            with self.subTest(order=order), sandbox() as s:
                setup(s)
                for names in order:
                    for name in names:
                        s.put(name, A if name == 'a' else B)
                    event = s.sync()
                before = s.call('status')
                for doc in order[-1]:
                    args, v = start(s, event, doc)
                    rows = v['request']['materials']
                    self.assertEqual({r['text'] for r in rows.values()}, {A, B, RULE, PLAN})
                    peer = next(k for k,r in rows.items() if r['text'] == (B if doc=='a' else A))
                    self.assertEqual(peer[0], 'P' if len(order)==1 else 'N')
                    d = s.call('inquire', **args, turns=[turn(v, combine(peer))])
                    self.assertEqual(d['status'], 'needs_reconciliation' if len(order)==1 else 'pending_review')
                    self.assertFalse(d['usable_now'] or d['fact_authority'])
                    with self.assertRaises(ValueError):
                        s.call('inquire', **args, turns=[turn(v, combine('draft1'))])
                self.assertEqual(s.call('status'), before)

    def test_follow_up_finds_ninth_peer_outside_first_four(self):
        with sandbox() as s:
            setup(s, 8)
            s.put('a', '活动需要新印一张联络卡。')
            for i in range(7):
                s.put(f'x{i}', f'活动联络卡印刷第{i}组用红纸。')
            s.put('z', B)
            event = s.sync()
            self.assertEqual(event['changed'][-1], 'z')
            args, v = start(s, event)
            self.assertNotIn(B, str(v['request']))
            t = turn(v, dict(action='search', query='陶艺馆本周六哪些预约因设备检修取消？'))
            nxt = s.call('inquire', **args, turns=[t])
            rows = nxt['request']['materials']
            self.assertTrue(any(k.startswith('P') and r['text']==B for k,r in rows.items()))
            self.assertLessEqual(len(rows), 7)
            with self.assertRaises(ValueError):
                s.call('inquire', **args, turns=[t, t])
            with Workspace.open(s.run, semantic='off') as ws:
                original = Inquiry(Book(ws,s.domain),'a',batch=False,**PROFILE)
                original.step(t['action'])
                self.assertNotIn(B, str(original.packet()))

    def test_same_batch_edit_uses_changed_span_even_in_compact_mode(self):
        for extra in (0, 9):
            with self.subTest(extra=extra), sandbox() as s:
                setup(s,extra)
                s.put('b', PLAN+'\n此前暂定开放。\n活动照常登记。')
                s.sync()
                s.put('a',A)
                s.put('b',PLAN+'\n'+B+'\n活动照常登记。')
                _, v = start(s, s.sync())
                peer = next(r for k,r in v['request']['materials'].items() if k.startswith('P'))
                self.assertEqual(peer['text'], B)
                self.assertIn('编辑', peer['reading_limit'])
                self.assertNotIn('此前暂定', str(v))
                self.assertNotIn('活动照常登记', str(v))

    def test_exclusions_stay_in_force_for_peers(self):
        for extra in (0, 8):
            with self.subTest(extra=extra), sandbox() as s:
                setup(s,extra)
                s.put('last','不变前文。\n删除的后文。')
                s.sync()
                s.put('a',A)
                s.put('b',B)
                s.put('copy',B)
                s.put('last','不变前文。')
                s.put('private','联系 test@example.org 查询。')
                s.put('expired','陶艺馆往年手册。',valid_to='2020-09-01')
                s.put('draft','陶艺馆预案不可用。',status='draft')
                s.put('else','陶艺馆外部通知。',domain='别处')
                _, v = start(s, s.sync())
                packet=v['request']
                for token in ('不变前文','删除的后文','test@example','往年手册','预案不可用','外部通知','relative_path','doc_id'):
                    self.assertNotIn(token, str(packet))
                self.assertEqual(sum(r['text']==B for r in packet['materials'].values()),1)

    def test_revoked_quote_in_peer_title_and_body(self):
        with sandbox() as s:
            revoke(s,s.start())
            s.put('a',A)
            s.put('b',B,title=ROOT)
            s.put('c','活动补充。'+ROOT)
            _, v = start(s,s.sync())
            self.assertEqual(set(v['request']['materials']), {'C'})
