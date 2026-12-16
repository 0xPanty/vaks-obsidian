"""A reader can choose what to look for but cannot manufacture evidence."""
from tempfile import TemporaryDirectory
from unittest import TestCase

from lab.scenario42 import Sandbox, ROOT, sandbox
from vaks.common import IntegrityError
from vaks.initiative42 import Inquiry, follow_sync
from vaks.notebook import Book
from vaks.workspace import Workspace


A='我会完整背出定义，可题目换个说法我就不会判断。'
B='最近错的题大多漏看了例外条件。'
C='两段情境并排，只换一处前提，结论反过来。'
Q='错题漏看哪些例外条件？'


def combine(*tags):
    return dict(action='propose',idea='尝试用只改变一项条件的对照题检验判断。',
                scope='只限当前练习。',risk='换题错误可能与例外无关。',check='下周换陌生题再试。',
                basis={'C':'提供可变前提',**{tag:'观察到的学习困难' for tag in tags}})


class Reader(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s=s=Sandbox(tmp.name)
        for k,t in [('p',A),('q',B),('t','喜欢旅行，准备周末爬山。'),('r','每周背十个单词，刷一遍例题。')]:
            s.put(k,t)
        s.sync()

    def book(self,**kw):
        ws=Workspace.open(self.s.run,semantic='off')
        self.addCleanup(ws.close)
        return Book(ws,self.s.domain,**kw)

    def seed(self,**opts):
        self.s.put('c',C)
        event=self.s.sync(defer=False)
        self.assertFalse(event['proposals'])
        return Inquiry(self.book(),'c',revision=event['revision'],**opts)

    def test_zero_old_proposals_real_second_search_and_no_side_effects(self):
        task=self.seed()
        before=self.s.call('status')
        self.assertNotIn(B,str(task.packet()))
        self.assertIsNone(task.step(dict(action='search',query=Q)))
        self.assertIn(B,str(task.packet()))
        selected=[k for k,v in task.rows.items() if v['text'] in (A,B)]
        self.assertEqual(len(selected),2)
        out=task.step(combine(*selected))
        self.assertEqual({r['text'] for r in out['evidence'].values()},{A,B,C})
        self.assertFalse(out['usable_now'] or out['fact_authority'] or out['semantic_support_checked'])
        self.assertEqual(out['metrics']['search_calls'],2)
        self.assertEqual(out['status'],'pending_review')
        for r in out['evidence'].values():
            self.assertEqual(task.book.snap.verify(r).path,r['relative_path'])
        self.assertEqual(before,self.s.call('status'))
        with self.assertRaises(IntegrityError):
            task.packet()

    def test_zero_initial_hits_still_can_inquire(self):
        task=self.seed(initial=0)
        self.assertEqual(set(task.packet()['materials']),{'C'})
        self.assertNotIn('propose',task.packet()['actions'])
        task.step(dict(action='search',query='量子比特'))
        self.assertEqual(set(task.rows),{'C'})
        task.step(dict(action='search',query=Q))
        self.assertIn(B,str(task.packet()))
        self.assertNotIn('search',task.packet()['actions'])
        with self.assertRaises(IntegrityError):
            task.step(dict(action='search',query='再来一次'))

    def test_untrusted_reader_cannot_write_or_invent_a_source(self):
        task=self.seed()
        packet=task.packet()
        packet['materials']['C']['text']='伪造原文'
        self.assertEqual(task.packet()['materials']['C']['text'],C)
        for action in (dict(action='approve'),combine('Q9'),combine(),dict(combine('N1'),basis={'N1':'漏新依据'}),
                       dict(combine('N1'),token='auth'),dict(combine('N1'),idea=''),
                       dict(combine('N1'),evidence={'C':{'text':'换掉全文'}}),
                       dict(action='search',query='试试',domain='其他'),dict(action='skip',reason=' ')):
            with self.subTest(action=action),self.assertRaises(ValueError):
                task.step(action)
        self.assertEqual(task.log,[])
        self.assertEqual(task.run(lambda p:dict(action='skip',reason='无直接联系。'))['status'],'skipped')

    def test_header_hint_and_no_private_extra_fields(self):
        self.s.put('c',C,title='对照练习',author='甲方内部名册')
        self.s.sync()
        task=Inquiry(self.book(),'c')
        packet=task.packet()
        self.assertEqual(packet['materials']['C']['title_hint'],'对照练习')
        for bad in ('甲方内部名册','c.md','doc_id','relative_path',str(self.s.notes)):
            self.assertNotIn(bad,str(packet))

    def test_small_pool_mode_uses_one_read_or_falls_back_without_a_partial_pool(self):
        task=self.seed(compact=True)
        self.assertTrue(task.compact)
        self.assertEqual(len(task.refs),5)
        self.assertEqual(task.metrics['search_calls'],0)
        self.assertNotIn('search',task.packet()['actions'])
        small=Inquiry(self.book(),'c',chars=len(C)+len(A),initial=0,compact=True)
        self.assertFalse(small.compact)
        self.assertEqual(set(small.rows),{'C'})
        self.assertEqual(small.read,len(C))

    def test_invalid_triggers_are_never_sent(self):
        for meta in (dict(status='draft'),dict(valid_to='2019-02-18'),dict(title='示例 contact@example.net')):
            with self.subTest(meta=meta):
                self.s.put('c',C,**meta)
                self.s.sync()
                with self.assertRaises(IntegrityError):
                    Inquiry(self.book(),'c')

    def test_hidden_and_duplicate_sources_do_not_get_an_extra_vote(self):
        for k,t,meta in [('copy',B,{}),('other',B+'另一份资料。',dict(domain='异域')),
                         ('draft',B+'预案。',dict(status='draft')),
                         ('arch',B+'已过期。',dict(valid_to='2000-02-03')),
                         ('pii',B+'用户 contact@example.net。',{}),
                         ('invisible','<!--'+B+'不公开。-->',{})]:
            self.s.put(k,t,**meta)
        self.s.sync()
        task=self.seed(initial=0)
        task.step(dict(action='search',query=Q))
        self.assertEqual(sum(r['text']==B for r in task.rows.values()),1)
        self.assertFalse({'other','draft','arch','pii','invisible'} & {v['doc_id'] for v in task.refs.values()})

    def test_no_lock_during_read_and_freshness_on_return(self):
        task=self.seed()
        def model(packet):
            self.s.put('p','来源已变动。')
            self.s.sync()
            return combine('N1')
        with self.assertRaises(IntegrityError):
            task.run(model)
        with self.assertRaises(IntegrityError):
            Inquiry(self.book(),'c')

    def test_revoked_line_inside_a_longer_copy_or_known_reprint_cannot_return(self):
        for body,meta in [('旧消息附录。\n'+ROOT+'\n照片归档。',{}),
                          (ROOT+'\n旧照片于周五归档。',{'source_id':'base'}),
                          ('另一处转录的版本。',{'source_id':'base'})]:
            with self.subTest(body=body),sandbox() as s:
                key=s.start()
                leaf=s.card(key)['roots'][0]
                s.call('withdraw',target=leaf,revision=s.call('status')['revision'],reason='来源已撤回')
                s.put('b',body,**meta)
                s.sync()
                s.put('c',C)
                s.sync()
                with Workspace.open(s.run,semantic='off') as ws:
                    book=Book(ws,s.domain)
                    for compact in (True,False):
                        task=Inquiry(book,'c',compact=compact)
                        self.assertNotIn(ROOT,str(task.packet()['materials']))
                        if task.packet()['searches_left']:
                            task.step(dict(action='search',query='松湾展览社北馆普通展板的收件时间'))
                        self.assertNotIn(ROOT,str(task.packet()['materials']))
                        self.assertNotIn('另一处转录',str(task.packet()['materials']))

    def test_unsynced_edit_to_another_file_interrupts_pending_read(self):
        task=self.seed()
        self.s.put('t','新加一句话。')
        with self.assertRaises(IntegrityError):
            task.step(combine('N1'))

    def test_cumulative_caps_and_invalid_arguments(self):
        task=self.seed(chars=len(C))
        self.assertEqual(task.packet()['actions'].keys(),{'skip'})
        self.assertEqual(task.read,len(C))
        for kw in (dict(limit=True),dict(limit=12),dict(rounds=5),dict(chars=-1),dict(revision=0)):
            with self.assertRaises(IntegrityError):
                Inquiry(self.book(),'c',**kw)
        tiny=Inquiry(self.book(),'c',wire=256)
        with self.assertRaises(IntegrityError):
            tiny.packet()
        task=Inquiry(self.book(),'c',initial=0)
        task.step(dict(action='search',query=Q))
        with self.assertRaises(IntegrityError):
            task.step(dict(action='search',query=Q))

    def test_explicit_sync_trigger_bounded_batch_and_failed_model(self):
        self.s.put('c',C)
        self.s.put('d','另一条练习。')
        calls=[]
        def offline(packet):
            calls.append(packet)
            raise TimeoutError('不应透出私人文本')
        out=follow_sync(self.s.notes,self.s.run,self.s.domain,self.s.domain,offline,max_docs=1)
        self.assertEqual(list(out['reviews']),['c'])
        self.assertEqual(out['deferred'],['d'])
        self.assertEqual(out['reviews']['c']['status'],'not_completed')
        self.assertNotIn('私人文本',str(out))
        self.assertEqual(len(calls),1)
        # No re-trigger when there was no second edit.
        same=follow_sync(self.s.notes,self.s.run,self.s.domain,self.s.domain,offline)
        self.assertEqual(same['reviews'],{})
        self.assertEqual(len(calls),1)
