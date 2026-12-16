"""Exposure, input cost and drift controls for the public synthetic readings."""
from unittest import TestCase

from lab.batch_selection42 import cases, populate
from lab.scenario42 import sandbox
from lab.verify_batch42 import verify_readers
from vaks.initiative42 import Inquiry, PROFILE
from vaks.notebook import Book
from vaks.workspace import Workspace


class Selection(TestCase):
    def test_replay_original_readers_with_identical_inputs(self):
        out=verify_readers()
        self.assertEqual(len(out['cases']),9)
        self.assertEqual([(v['cited'],v['calls'],v['input_bytes']) for v in out['totals'].values()],
                         [(2,15,22923),(6,9,15621),(6,15,26745)])

    def test_crowded_candidates_do_not_expand_display_budget(self):
        with sandbox() as s:
            event=populate(s,cases[0],'相似')
            with Workspace.open(s.run,semantic='off') as ws:
                book=Book(ws,s.domain)
                t=Inquiry(book,'a',revision=event['revision'],**dict(PROFILE,initial=6,rounds=0))
                self.assertLessEqual(len(t.packet()['materials']),7)
                self.assertLessEqual(t.read,640)
                self.assertLessEqual(t.metrics['search_calls'],2)
                self.assertTrue({'rule','plan','z'}<={r['doc_id'] for r in t.refs.values()})
                with self.assertRaises(ValueError):
                    Inquiry(book,'a',diversify='False')

    def test_variants_respect_current_visibility_and_ignore_sibling_copies(self):
        with sandbox() as s:
            s.put('old','剧场每组需要到场。')
            s.sync()
            for i in range(14):
                s.put(f'p{i:02d}',f'周末歌剧院的演出，第{i}组的演员需要提前十分钟从后台签到。')
            s.put('x','周末歌剧院的演出，第4组的演员需要提前十分钟从后台签到。')
            s.put('y','周末歌剧院的演出，第4组的演员需要提前四十分钟从后台签到。',status='draft')
            s.put('z','周末歌剧院的演出，第4组的演员需要提前九十分钟从后台签到。',domain='其他')
            s.put('seed','周末歌剧院的演出，演员需要提前多久签到？')
            e=s.sync()
            with Workspace.open(s.run,semantic='off') as ws:
                t=Inquiry(Book(ws,s.domain),'seed',revision=e['revision'],**PROFILE)
                text=[v['text'] for v in t.packet()['materials'].values()]
                self.assertGreaterEqual(t.metrics['search_calls'],1)
                self.assertEqual(len(text),len(set(text)))
                self.assertNotIn('四十分钟',str(text))
                self.assertNotIn('九十分钟',str(text))
