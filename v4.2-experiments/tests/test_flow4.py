"""Isolated end-to-end tests. Approval means navigation or an attributed inference."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from vaks.common import IntegrityError
from vaks.flow import sync, run_local
from vaks.notebook import Book
from vaks.workspace import Workspace


class Integration(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.notes = Path(folder.name)/'notes'
        self.notes.mkdir()
        self.run = Path(folder.name)/'private'
        self.a = self.add('a','海风协会获批小组可免交附件。')
        self.b = self.add('b','海风协会第四组在获批名单上。')
        self.c = self.add('c','海风协会单独核准第四组免交附件。')
        self.e = self.add('e','海风协会第四组报告已交。')
        self.task = dict(scope='本学期海风协会小组',subject='海风协会', topic='附件', question='海风协会第四组要交附件吗？')
        self.assertTrue(self.sync()['initial'])

    def add(self,name,body):
        p=self.notes/(name+'.md')
        p.write_text('---\nvaks_id: '+name+'\n---\n'+body)
        return p

    def sync(self, **kw):
        return sync(self.notes, self.run, '活动','活动', **kw)

    @contextmanager
    def open(self):
        with Workspace.open(self.run,semantic='off') as ws:
            yield Book(ws,'活动')

    def ask(self,**kw):
        with self.open() as b:
            return run_local(b.ws,'活动','pilot','ask',self.task|kw)

    def draft(self, paths='abc', branches=None,topic='附件', family=None, **kw):
        with self.open() as book:
            index={note.path:note for note in book.snap.notes.values()}
            refs=[]
            for i,p in enumerate(paths):
                n=index[p+'.md']
                item=dict(anchor=dict(n.anchor(4,4),relative_path=n.path))
                if family:
                    item['family']=family[i]
                refs.append(item)
        return dict(subject='海风协会',topic=topic,statement='第四组可免交本次附件。',
            scope='本学期海风协会小组',exceptions='仅限本次',
            reason='同一活动的名单和办法可互相核对。',sources=refs,
            branches=branches or [['S1','S2'],['S3']]) | kw

    def release(self,d):
        with self.open() as book:
            view=book.review(d)
        with self.open() as book:
            result=book.review(view['decision'],token=view['token'],reviewer='外部复核')
        return result['card'],view

    def test_arrival_precedes_question(self):
        self.add('arrival','海风协会本次第四组免交附件，另见 [[a]] 与 [[b]]。')
        r=self.sync()
        self.assertEqual(len(r['proposals']),1)
        p,=r['proposals']
        self.assertEqual(p['status'],'candidate')
        self.assertFalse(p['fact_authority'])
        self.assertEqual(p['primary_count'],2)
        self.assertEqual(self.sync()['proposals'],[])
        with self.open() as b:
            self.assertEqual(b.proposals(), [p])
            self.assertEqual(b.status()['cards'],[])
        self.assertEqual(self.ask()['knowledge']['status'],'unmatched')
        d=self.draft(sources=[{'anchor':v} for v in [p['trigger'],*p['related'][:2]]],
                     branches=[['S1','S2','S3']],proposal=p['id'])
        card,_=self.release(d)
        self.assertTrue(card['valid'])
        with self.open() as b:
            self.assertEqual(b.proposals(),[])
        r=self.ask()
        self.assertEqual(r['knowledge']['id'],card['id'])
        self.assertFalse(r['semantic_support_checked'])
        self.assertFalse(r['knowledge']['fact_authority'])
        self.assertEqual(len(r['knowledge']['citations']),3)
        for h in r['hits'][:3]:
            self.assertEqual(h['origin'],'reviewed_evidence')
        self.assertNotIn('statement',self.ask(budget=10)['knowledge'])
        self.assertNotIn('statement',self.ask(strategy='off')['knowledge'])
        self.assertNotIn('statement',self.ask(mode='history')['knowledge'])
        self.assertNotIn('statement',self.ask(question='别的协会第四组呢？')['knowledge'])
        self.assertNotIn('statement',self.ask(topic='成员')['knowledge'])
        with self.open() as b:
            self.assertNotIn('statement',run_local(b.ws,'活动','other','ask',self.task)['knowledge'])

    def test_token_bound_to_claim_branch_and_state(self):
        d=self.draft()
        with self.open() as b:
            token=b.review(d)['token']
            for altered in [dict(statement='一律免交'),dict(scope='全校'),dict(branches=[['S1','S2','S3']]),
                            dict(exceptions='无条件'),dict(until='2099-01-01')]:
                with self.assertRaises(ValueError):
                    b.review(d|altered, token=token,reviewer='乙窗')
            self.release(self.draft(topic='另一条件'))
            with self.assertRaises(ValueError):
                b.review(d,token=token,reviewer='乙窗')

    def test_unlinked_late_notice_and_recovery(self):
        card,_=self.release(self.draft(aliases=['HF']))
        alt=self.draft(replaces=card['id'])
        with self.open() as b:
            old=b.review(alt)
            self.add('n','HF 本次取消豁免。')
            with self.assertRaises(ValueError):
                b.review(alt,token=old['token'],reviewer='旧审核人')
        self.assertNotIn('statement',self.ask()['knowledge'])
        out=self.sync()
        self.assertIn(card['id'],out['affected'])
        with self.open() as b:
            with self.assertRaises(ValueError):
                b.review(alt,token=old['token'],reviewer='旧审核人')
        self.assertNotIn('statement',self.ask()['knowledge'])
        new=self.draft('an',[['S1','S2']],statement='第四组本次豁免已被取消。',replaces=card['id'])
        self.release(new)
        self.assertEqual(self.ask()['knowledge']['statement'],new['statement'])

    def test_remove_proof_keep_alternative_and_downstream_branch(self):
        first,review=self.release(self.draft())
        dep,_=self.release(self.draft('e',[[first['id'],'S1']],topic='提交齐全'))
        alt,_=self.release(self.draft('e',[[first['id']],['S1']],topic='其他结论'))
        with self.open() as b:
            res=b.withdraw(review['sources'][1]['id'],b.status()['revision'],'名单撤回')
            self.assertEqual(set(res['affected']),{first['id'],dep['id'],alt['id']})
            self.assertEqual([c['active_branches'] for c in res['cards']],[[1],[],[1]])
            with self.assertRaises(ValueError):
                b.withdraw(first['id'],res['revision']-1,'过时请求')
        r=self.ask()
        self.assertEqual(len(r['knowledge']['roots']),1)
        self.assertEqual(r['hits'][0]['relative_path'],'c.md')
        self.assertNotIn('statement',self.ask(topic='提交齐全')['knowledge'])

    def test_shared_family_withdrawal_and_no_auto_restore(self):
        _,review=self.release(self.draft(family=['A','B','B']))
        with self.open() as b:
            res=b.withdraw(review['sources'][1]['id'],b.status()['revision'],'原始来源错误')
            self.assertFalse(res['cards'][0]['valid'])
            with self.assertRaises(ValueError):
                b.review(self.draft(topic='换个事项'))
        self.assertNotIn('statement',self.ask()['knowledge'])

    def test_changed_document_allows_fresh_review_not_silent_revival(self):
        d=self.draft('a',[['S1']])
        card,_=self.release(d)
        self.a.write_text(self.a.read_text().replace('---\n海风','---\n\n海风'))
        self.assertFalse(self.sync()['cards'][0]['valid'])
        with self.open() as b:
            n=next(n for n in b.snap.notes.values() if n.path=='a.md')
            d['sources']=[dict(anchor=dict(n.anchor(5,5),relative_path=n.path))]
        current,_=self.release(d|dict(replaces=card['id']))
        self.assertEqual(self.ask()['knowledge']['id'],current['id'])

    def test_retracted_span_cannot_return_inside_a_wider_range(self):
        self.a.write_text(self.a.read_text()+'\n第二句话。')
        self.sync()
        d=self.draft('a',[['S1']])
        card,view=self.release(d)
        with self.open() as b:
            n=b.snap.notes[view['sources'][0]['doc_id']]
            wider=dict(anchor=dict(n.anchor(4,5),relative_path=n.path))
            self.release(dict(d,topic='其他',sources=[wider]))
            r=b.withdraw(view['sources'][0]['id'],b.status()['revision'],'明确撤回')
            self.assertFalse(any(x['valid'] for x in r['cards']))
            with self.assertRaises(ValueError):
                b.review(d|dict(topic='再次',sources=[wider]))

    def test_change_fail_and_retry(self):
        self.release(self.draft())
        self.add('new','海风协会附件更正。')
        with patch('vaks.association.discover',side_effect=RuntimeError('模拟中断')):
            with self.assertRaises(RuntimeError):
                self.sync()
        self.assertNotIn('statement',self.ask()['knowledge'])
        self.assertTrue(self.sync()['changed'])
        self.assertNotIn('statement',self.ask()['knowledge'])

    def test_unrelated_article_and_corruption(self):
        prior,_=self.release(self.draft())
        self.add('new','无关的园艺浇水条件。')
        self.sync()
        # Known trade-off: even an unrelated addition in-domain takes a check.
        self.assertNotIn('statement',self.ask()['knowledge'])
        self.release(self.draft(replaces=prior['id']))
        self.assertIn('statement',self.ask()['knowledge'])
        with self.open() as b:
            db=sqlite3.connect(b.path)
            db.execute("UPDATE events SET data='{}' WHERE seq=1")
            db.commit()
            db.close()
            with self.assertRaises(IntegrityError):
                b.status()
        self.assertNotIn('statement',self.ask()['knowledge'])

    def test_scope_quote_month_and_exclusions(self):
        self.release(self.draft())
        self.assertEqual(self.ask()['knowledge']['status'],'reviewed')
        with self.open() as b:
            a={k:v for k,v in self.task.items() if k!='scope'}
            r=run_local(b.ws,'活动','pilot','ask',a)
            self.assertEqual(r['knowledge']['status'],'scope_required')
        self.assertNotIn('statement',self.ask(scope='其他班')['knowledge'])
        for q in ('海风协会第四组五月要交附件吗？','海风协会第四组东校区要交附件吗？',
                  '海风协会第四组除外，其他组要交附件吗？','海风协会第四组的附件原话是什么？'):
            r=self.ask(question=q)
            self.assertNotIn('statement',r['knowledge'],q)
        self.assertEqual(r['mode'],'quote')

    def test_changed_family_inherited_and_still_revocable(self):
        card,view=self.release(self.draft('a',[['S1']],family=['source']))
        self.a.write_text(self.a.read_text()+'\n本次活动办。')
        self.sync()
        d=self.draft('a',[['S1']],replaces=card['id'])
        with self.open() as b:
            self.assertEqual(b.review(d)['sources'][0]['family'],'source')
        d['sources'][0]['family']='source'
        current,view=self.release(d)
        self.assertTrue(current['valid'])
        with self.open() as b:
            b.withdraw(view['sources'][0]['id'],b.status()['revision'],'核实无效')
        self.a.write_text(self.a.read_text().replace('免交','豁免'))
        self.sync()
        with self.open() as b:
            with self.assertRaises(ValueError):
                b.review(self.draft('a',[['S1']],replaces=current['id']))

    def test_period_conflict_cannot_be_cleared_by_yaml(self):
        self.a.write_text('---\nvaks_id: a\nvalid_from: 2025-01-01\nvalid_to: 2090-01-01\n---\n海风协会获批小组免交，限于2023年五月有效。')
        self.sync()
        with self.open() as b:
            n=next(n for n in b.snap.notes.values() if n.path=='a.md')
            d=self.draft('a',[['S1']],sources=[{'anchor':dict(n.anchor(6,6),relative_path=n.path)}])
            with self.assertRaises(ValueError):
                b.review(d)

    def test_new_group_rule_hold_and_stale_inbox(self):
        self.add('trigger','海风协会第四组获批，参阅 [[a]]、[[b]]。')
        out=self.sync(max_chars=240)
        p=out['proposals'][0]
        self.assertLessEqual(sum(len(h['text']) for h in [p['trigger'],*p['related']]),240)
        self.assertEqual(out['metrics']['fast_context']['query_count'],1)
        self.assertTrue('fast_context' in p['signals'])
        card,_=self.release(self.draft())
        self.add('notice','获批小组必须逐项提交全套文件。')
        self.sync()
        with self.open() as b:
            self.assertIn(p['id'],b.queue()['needs_refresh'])
            self.assertFalse(b.status()['cards'][0]['valid'])
            self.assertIn('notice.md',b.review(self.draft(replaces=card['id']))['other_files_to_check'])
        self.assertNotIn('statement',self.ask()['knowledge'])

    def test_topic_selection_is_navigation_only(self):
        card,_=self.release(self.draft())
        a=dict(self.task,topic='附件材料')
        a.pop('scope')
        with self.open() as b:
            def lookup(t):
                return run_local(b.ws,'活动','pilot','ask',t)['knowledge']
            k=lookup(a)
            self.assertNotIn('statement',k)
            self.assertEqual(k['status'],'choose_topic')
            self.assertFalse(k['fact_authority'])
            self.assertNotIn('options',lookup(a|dict(question='别的社团要提交吗？')))
            self.assertNotIn('options',lookup(a|dict(scope='其他范围')))
            self.assertNotIn('options',lookup(a|dict(strategy='off')))
            self.assertEqual(lookup(a|k['options'][0])['id'],card['id'])
            b.withdraw(card['id'],b.status()['revision'],'发现问题')
            self.assertNotIn('options',lookup(a))
            self.assertNotIn('statement',lookup(a|k['options'][0]))

    def test_subclass_hook_and_quote_at_book_boundary(self):
        self.release(self.draft(exceptions='经费清单与收据附件不在此次免交范围。'))
        with self.open() as book:
            for q in ('海风协会第四组的经费清单要交吗？','海风协会第四组收据附件怎么交？',
                      '海风协会第四组免交附件的原文是什么？'):
                req=self.task|dict(question=q)
                self.assertNotIn('statement',book.find(req)[0])
                self.assertNotIn('statement',self.ask(question=q)['knowledge'])
            self.assertFalse(book.find(self.task)[0]['applicability_checked'])

    def test_withdraw_covers_old_routes_outside_original_topic(self):
        _,view=self.release(self.draft())
        with self.open() as book:
            removed=view['sources'][0]
            book.withdraw(removed['id'],book.status()['revision'],'原文错误')
        with self.open() as book:
            book.find(self.task|dict(topic='其他事项'))
            self.assertFalse(book.permits_navigation([removed]))
            self.assertTrue(book.permits_navigation([view['sources'][1]]))
