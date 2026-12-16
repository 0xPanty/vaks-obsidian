"""Current answers and deliberately separate, permission-checked navigation."""
from unittest import TestCase

from lab.scenario42 import sandbox, CLAIM, SUBJECT, TOPIC, QUESTION
from vaks.common import canonical


class PointerTest(TestCase):
    def test_only_a_pointer_and_deliberate_second_read(self):
        with sandbox() as s:
            k=s.start()
            for p in (s.ask('上次聊到的松展社啥时候收稿？'),
                      s.ask('以前有何规定？',mode='history'),
                      s.call('ask',subject=SUBJECT,topic=TOPIC,question=QUESTION)):
                nav=p['history_lookup']
                self.assertNotIn('statement',p['knowledge'])
                self.assertFalse(any(r['origin']=='reviewed_evidence' for r in p['hits']))
                self.assertFalse(nav['fact_authority'] or nav['applicability_checked'] or nav['usable_now'])
                self.assertNotIn(CLAIM,canonical(nav))
                self.assertNotIn('evidence',canonical(nav))
                item=nav['items'][0]
                self.assertEqual(item['id'],k)
                opened=s.call(item['command'],item['request'])
                self.assertEqual(opened['items'][0]['historical']['statement'],CLAIM)
                self.assertFalse(opened['usable_now'])

    def test_no_shortcut_to_an_unavailable_or_unrequested_record(self):
        with sandbox() as s:
            k=s.start()
            for args in ({'mode':'quote'},{'strategy':'off'},{'budget':1},
                         {'topic':'另一个事项'},{'subject':'新'+SUBJECT},{'scope':'未知范围'}):
                self.assertNotIn('history_lookup',s.ask(**args))
            s.call('withdraw',target=k,reason='撤回查阅',revision=s.call('status')['revision'])
            for q in ('之前如何判断的？',QUESTION):
                self.assertNotIn('history_lookup',s.ask(q))
                self.assertNotIn(k,canonical(s.ask(q)))

    def test_pointer_is_not_a_cached_access_grant(self):
        with sandbox() as s:
            k=s.start()
            s.put('keep','园艺活动另核。')
            s.sync()
            nav=s.ask()['history_lookup']['items'][0]
            self.assertEqual(nav['id'],k)
            self.assertEqual(nav['status'],'suspended')
            s.remove('base')
            s.sync()
            self.assertNotIn('history_lookup',s.ask())
            self.assertEqual(s.call('trace',nav['request'])['items'],[])

    def test_no_silent_promotion_of_time_or_borrower(self):
        with sandbox() as s:
            who='山园书屋'
            statement=who+'的普通读者可以借阅纸质图书十天。'
            s.put('base',statement)
            s.sync()
            k=s.approve('base',subject=who,topic='图书借阅期限',scope='普通读者',statement=statement,aliases=[])
            def query(q):
                return s.ask(who+q,subject=who,topic='图书借阅期限',scope='普通读者')
            self.assertEqual(query('普通读者的纸质图书能借几天？')['knowledge'].get('id'),k)
            for q in ('普通读者能续借几天？','普通读者能代借几天？','普通读者能借几周？',
                      '普通读者能借十天后归还吗？','特邀读者的纸质图书能借几天？'):
                with self.subTest(q=q):
                    self.assertNotIn('statement',query(q)['knowledge'])
