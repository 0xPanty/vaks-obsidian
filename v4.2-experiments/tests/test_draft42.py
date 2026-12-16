"""No pending idea can impersonate a reviewed conclusion, even after an edit."""
from copy import deepcopy
from unittest import TestCase

from lab.scenario42 import sandbox
from tests.test_initiative42 import A,B,C,combine
from vaks.draft42 import inspect_update, judge_update
from vaks.initiative42 import Inquiry
from vaks.learning import hash_text
from vaks.notebook import Book
from vaks.workspace import Workspace

E='重看错题才知道，原来题目的例外条件识别全对，真正失误是加法。'
Z='上课的教室搬到了三楼，原来那张桌子也搬上去了。'


def create(s):
    s.put('a',A)
    s.put('b',B)
    s.sync()
    s.put('c',C)
    s.sync(defer=False)
    with Workspace.open(s.run,semantic='off') as ws:
        b=Book(ws,s.domain)
        task=Inquiry(b,'c',compact=True)
        return task.step(combine('N1','N2'))


def reply(**overrides):
    return dict(verdict='hold',reason='错因需要重查。',quote='真正失误是加法',affected=['N2'])|overrides


class After(TestCase):
    def test_pause_or_remain_a_draft_with_exact_new_source(self):
        for text,decision,expected in [(E,reply(),'paused'),
                (Z,reply(verdict='keep',reason='仅换了教室。',quote='教室搬到了三楼',affected=[]),'pending_review'),
                (E,reply(verdict='unknown',reason='无法核对原题。',affected=[]),'paused')]:
            with self.subTest(text=text),sandbox() as s:
                draft=create(s)
                s.put('e',text)
                s.sync(defer=False)
                history=s.call('history')
                with Workspace.open(s.run,semantic='off') as ws:
                    b=Book(ws,s.domain)
                    view=inspect_update(b,draft)
                    self.assertEqual(view['packet']['premises']['N2']['text'],B)
                    self.assertEqual(view['packet']['E']['text'],text)
                    out=judge_update(b,draft,view['ticket'],decision)
                    self.assertEqual(out['status'],expected)
                    self.assertFalse(out['fact_authority'] or out['usable_now'] or out['semantic_support_checked'])
                    self.assertEqual(ws.snapshot.verify(out['citation']).doc_id,'e')
                    self.assertEqual(text[out['quote_offset']:][:len(out['quote'])],out['quote'])
                self.assertEqual(s.call('history'),history)
                self.assertEqual(s.call('status')['cards'],[])

    def test_reject_unsupported_positions_new_permissions_and_stale_quotes(self):
        with sandbox() as s:
            draft=create(s)
            s.put('e',E)
            s.sync()
            with Workspace.open(s.run,semantic='off') as ws:
                b=Book(ws,s.domain)
                token=inspect_update(b,draft)['ticket']
                for wrong in (reply(quote='不存在的新结论'),reply(affected=['Q9']),reply(verdict='keep'),
                              reply(affected=['N1','N1']),reply(affected=[]),reply(usable_now=True)):
                    with self.assertRaises(ValueError):
                        judge_update(b,draft,token,wrong)
                altered=deepcopy(draft)
                altered['idea']='篡改判断'
                self.assertIsNone(inspect_update(b,altered)['packet'])
                altered=deepcopy(draft)
                altered['evidence']['C']['text']='伪造原话'
                altered['checksum']=hash_text({k:v for k,v in altered.items() if k!='checksum'})
                self.assertIsNone(inspect_update(b,altered)['packet'])
                s.put('e',Z)
                with self.assertRaises(ValueError):
                    judge_update(b,draft,token,reply())
            s.sync()
            with Workspace.open(s.run,semantic='off') as ws:
                self.assertIsNone(inspect_update(Book(ws,s.domain),draft)['packet'])

    def test_deleted_changed_hidden_or_multiple_changes_fail_closed(self):
        for mode in ('remove','edit','double','private','hidden','foreign','draft','expired','withdrawn'):
            with self.subTest(mode=mode),sandbox() as s:
                d=create(s)
                if mode=='remove':
                    s.remove('b')
                elif mode=='edit':
                    s.put('b',E)
                elif mode=='double':
                    s.put('e',E)
                    s.put('z',Z)
                elif mode=='private':
                    s.put('e',E,title='某人联系 x@example.net')
                elif mode=='hidden':
                    s.put('e',E+'\n<!--隐藏变动-->')
                elif mode=='foreign':
                    s.put('e',E,domain='其他分区')
                elif mode=='expired':
                    s.put('e',E,valid_to='2025-01-01')
                else:
                    s.put('e',E,status=mode)
                s.sync()
                with Workspace.open(s.run,semantic='off') as ws:
                    v=inspect_update(Book(ws,s.domain),d)
                    self.assertEqual(v['status'],'paused')
                    self.assertIsNone(v['packet'])
                    self.assertNotIn(E,str(v))

    def test_draft_roles_and_disjoint_evidence_checked_even_after_rehash(self):
        with sandbox() as s:
            d=create(s)
            s.put('e',E,valid_from='2026-12-01',valid_to='2027-02-01')
            s.sync()
            with Workspace.open(s.run,semantic='off') as ws:
                book=Book(ws,s.domain)
                packet=inspect_update(book,d)['packet']
                self.assertEqual(packet['E']['valid_to'],'2027-02-01')
                for action in ('same','swap','repeat'):
                    bad=deepcopy(d)
                    sources=bad['evidence']
                    if action=='same':
                        sources['N1']=sources['C']
                    elif action=='swap':
                        sources['N1'],sources['C']=sources['C'],sources['N1']
                    else:
                        sources['N2']=sources['N1']
                    bad['checksum']=hash_text({k:v for k,v in bad.items() if k!='checksum'})
                    self.assertIsNone(inspect_update(book,bad)['packet'])

    def test_metadata_cannot_silently_choose_a_start_date_or_unknown_status(self):
        for meta in (dict(effective='2027-04-01',valid_from='2026-12-01'),
                     dict(status='未生效'),dict(status='archive'),dict(domain='[展务, 额外]')):
            with self.subTest(meta=meta),sandbox() as s:
                d=create(s)
                s.put('e',E,**meta)
                s.sync()
                with Workspace.open(s.run,semantic='off') as ws:
                    self.assertIsNone(inspect_update(Book(ws,s.domain),d)['packet'])

    def test_draft_from_another_vault_cannot_transfer(self):
        with sandbox() as first,sandbox() as second:
            d=create(first)
            create(second)
            second.put('e',Z)
            second.sync()
            with Workspace.open(second.run,semantic='off') as ws:
                self.assertIsNone(inspect_update(Book(ws,second.domain),d)['packet'])
